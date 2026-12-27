
"""Flask API routes for LayerCare's staged disease assessment workflow."""

import mimetypes
from functools import wraps
from pathlib import Path
from uuid import uuid4

from flask import (
    Blueprint,
    current_app,
    jsonify,
    request,
    session,
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from config import UPLOAD_DIR
from database import get_db_connection

from services.assessment_workflow_service import (
    AssessmentWorkflowError,
    get_assessment_questions,
    save_assessment_stage_answers,
    get_assessment_progress,
    get_assessment_disease_priorities,
    validate_preliminary_completion,
)

from services.disease_evaluation_service import (
    DiseaseEvaluationError,
    evaluate_assessment,
    get_assessment_evaluation,
    finalize_follow_up_assessment,
)


assessment_workflow_bp = Blueprint(
    "assessment_workflow",
    __name__,
    url_prefix="/api/assess/workflow",
)


# ============================================================
# CONFIGURATION
# ============================================================

MAX_DROPPINGS_IMAGE_SIZE = 5 * 1024 * 1024

ALLOWED_IMAGE_EXTENSIONS = {
    "jpg",
    "jpeg",
    "png",
    "webp",
}


# ============================================================
# AUTHENTICATION AND COMMON HELPERS
# ============================================================

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({
                "status": "error",
                "message": "Authentication required. Please log in.",
            }), 401

        return f(*args, **kwargs)

    return decorated


def _error_response(exc, status_code=400):
    return jsonify({
        "status": "error",
        "message": str(exc),
    }), status_code


def _exception_status(exc):
    """Choose an HTTP status for known workflow errors."""

    message = str(exc).lower()

    if "not found" in message:
        return 404

    if (
        "already been finalized" in message
        or "already finalized" in message
        or "cannot be modified" in message
    ):
        return 409

    return 400


def _get_owned_assessment(assessment_id, user_id):
    """Confirm that an assessment belongs to the logged-in user."""

    with get_db_connection() as connection:
        row = connection.execute(
            """
            SELECT id, assessment_status
            FROM disease_assessments
            WHERE id = ? AND user_id = ?
            """,
            (assessment_id, user_id),
        ).fetchone()

    if row is None:
        raise AssessmentWorkflowError(
            "Assessment was not found for this user."
        )

    return row


def _ensure_assessment_editable(assessment_id, user_id):
    """Prevent modifications after an assessment has been finalized."""

    assessment = _get_owned_assessment(assessment_id, user_id)

    if str(assessment["assessment_status"] or "").lower() == "completed":
        raise AssessmentWorkflowError(
            "This assessment has already been finalized and cannot be modified."
        )

    return assessment


def _candidate_codes_for_assessment(assessment_id, user_id):
    """
    Retrieve diseases identified as preliminary candidates.

    Only possible and suspected preliminary results are eligible
    for the follow-up stage.
    """

    _get_owned_assessment(assessment_id, user_id)

    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT DISTINCT d.disease_code
            FROM assessment_results ar
            JOIN diseases d ON d.id = ar.disease_id
            WHERE ar.assessment_id = ?
              AND ar.result_status IN ('possible', 'suspected')
            ORDER BY d.display_order
            """,
            (assessment_id,),
        ).fetchall()

    return [row["disease_code"] for row in rows]


def _get_follow_up_context(assessment_id, user_id):
    """
    Return the exact candidate diseases and priority mapping used
    to retrieve and validate follow-up questions.
    """

    candidates = _candidate_codes_for_assessment(
        assessment_id,
        user_id,
    )

    if not candidates:
        raise AssessmentWorkflowError(
            "No preliminary disease candidates were found. "
            "Evaluate the preliminary assessment first."
        )

    priorities = get_assessment_disease_priorities(
        assessment_id,
        user_id,
    )

    if not isinstance(priorities, dict):
        raise AssessmentWorkflowError(
            "Disease priorities could not be determined. "
            "Please evaluate the preliminary assessment again."
        )

    missing_priorities = [
        code for code in candidates
        if code not in priorities
    ]

    if missing_priorities:
        raise AssessmentWorkflowError(
            "One or more preliminary candidates have no assigned "
            "follow-up priority. Please evaluate the preliminary "
            "assessment again."
        )

    return candidates, priorities


def _get_latest_droppings_image(assessment_id):
    """Retrieve the latest droppings image for an assessment."""

    with get_db_connection() as connection:
        row = connection.execute(
            """
            SELECT file_path
            FROM assessment_images
            WHERE assessment_id = ?
              AND image_type = 'droppings'
            ORDER BY id DESC
            LIMIT 1
            """,
            (assessment_id,),
        ).fetchone()

    if row is None:
        return None

    return Path(UPLOAD_DIR) / row["file_path"]


def _validate_image(image_file):
    """Validate the uploaded image's filename and extension."""

    if not image_file or not image_file.filename:
        raise ValueError("Select a droppings image.")

    original_name = secure_filename(image_file.filename)

    if not original_name:
        raise ValueError("The selected image filename is invalid.")

    extension = Path(original_name).suffix.lower().lstrip(".")

    configured_extensions = current_app.config.get(
        "ALLOWED_IMAGE_EXTENSIONS",
        ALLOWED_IMAGE_EXTENSIONS,
    )

    allowed_extensions = {
        str(item).lower().lstrip(".")
        for item in configured_extensions
    }

    if extension not in allowed_extensions:
        raise ValueError(
            "Unsupported image format. Use JPG, JPEG, PNG, or WEBP."
        )

    return original_name, extension


def _get_uploaded_file_size(image_file):
    """Determine upload size before writing the file to disk."""

    stream = image_file.stream

    try:
        current_position = stream.tell()
        stream.seek(0, 2)
        file_size = stream.tell()
        stream.seek(current_position)
    except (AttributeError, OSError):
        raise ValueError(
            "Unable to validate the uploaded image size."
        )

    if file_size <= 0:
        raise ValueError("The selected image is empty.")

    if file_size > MAX_DROPPINGS_IMAGE_SIZE:
        raise ValueError(
            "The droppings image must not exceed 5 MB."
        )

    return file_size


def _parse_require_all_required(payload):
    """Accept a real JSON boolean rather than coercing strings."""

    value = payload.get("require_all_required", False)

    if not isinstance(value, bool):
        raise AssessmentWorkflowError(
            "require_all_required must be true or false."
        )

    return value


# ============================================================
# CREATE ASSESSMENT
# ============================================================

@assessment_workflow_bp.post("")
@login_required
def create_workflow_assessment():
    """
    Create the master assessment record.

    The same assessment_id connects:
    - disease_assessments
    - assessment_answers
    - assessment_predictions
    - assessment_results
    - assessment_images
    """

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return _error_response(
            AssessmentWorkflowError(
                "A JSON request body is required."
            )
        )

    user_id = int(session["user_id"])

    flock_id = payload.get("flock_id")
    total_birds = payload.get("total_birds")
    affected_birds = payload.get("affected_birds", 0)
    deaths = payload.get("deaths", 0)
    assessment_notes = payload.get("assessment_notes")

    try:
        total_birds = int(total_birds)
        affected_birds = int(affected_birds)
        deaths = int(deaths)

        if total_birds < 1:
            raise ValueError

        if affected_birds < 0 or deaths < 0:
            raise ValueError

        if affected_birds > total_birds or deaths > total_birds:
            raise ValueError

        if affected_birds + deaths > total_birds:
            raise ValueError

        if flock_id not in (None, ""):
            flock_id = int(flock_id)

            if flock_id < 1:
                raise ValueError
        else:
            flock_id = None

    except (TypeError, ValueError):
        return _error_response(
            AssessmentWorkflowError(
                "Provide valid bird counts. Total birds must be "
                "at least 1. Affected birds and deaths must be "
                "non-negative whole numbers, and their combined "
                "number cannot exceed total birds."
            )
        )

    if (
        assessment_notes is not None
        and not isinstance(assessment_notes, str)
    ):
        return _error_response(
            AssessmentWorkflowError(
                "assessment_notes must be a string."
            )
        )

    try:
        with get_db_connection() as connection:

            if flock_id is not None:
                flock = connection.execute(
                    """
                    SELECT id
                    FROM flocks
                    WHERE id = ?
                      AND user_id = ?
                      AND LOWER(TRIM(status)) = 'active'
                    """,
                    (flock_id, user_id),
                ).fetchone()

                if flock is None:
                    raise AssessmentWorkflowError(
                        "The selected flock is unavailable. "
                        "Please select an active flock."
                    )
            cursor = connection.execute(
                """
                INSERT INTO disease_assessments (
                    user_id,
                    flock_id,
                    total_birds,
                    affected_birds,
                    deaths,
                    assessment_notes,
                    assessment_status,
                    overall_conclusion,
                    urgent_attention,
                    updated_at
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?,
                    'in_progress',
                    'Assessment in progress',
                    0,
                    CURRENT_TIMESTAMP
                )
                """,
                (
                    user_id,
                    flock_id,
                    total_birds,
                    affected_birds,
                    deaths,
                    assessment_notes,
                ),
            )

            assessment_id = cursor.lastrowid

            connection.execute(
                """
                INSERT INTO assessment_answers (assessment_id)
                VALUES (?)
                """,
                (assessment_id,),
            )

        questions = get_assessment_questions(
            assessment_id,
            user_id,
            stage="preliminary",
        )

        return jsonify({
            "status": "success",
            "message": (
                "Assessment created. Complete the preliminary "
                "questions to continue."
            ),
            "assessment_id": assessment_id,
            "assessment_status": "in_progress",
            "preliminary_questions": questions,
        }), 201

    except AssessmentWorkflowError as exc:
        return _error_response(exc, _exception_status(exc))

    except Exception:
        current_app.logger.exception(
            "Failed to create workflow assessment."
        )

        return _error_response(
            AssessmentWorkflowError(
                "Unable to create the assessment. Please try again."
            ),
            500,
        )


# ============================================================
# GET QUESTIONS
# ============================================================

@assessment_workflow_bp.get("/<int:assessment_id>/questions")
@login_required
def get_questions(assessment_id):
    """Return preliminary or eligible follow-up questions."""

    user_id = int(session["user_id"])
    stage = request.args.get("stage", "preliminary")

    try:
        _get_owned_assessment(assessment_id, user_id)

        priorities = None

        if stage == "preliminary":

            questions = get_assessment_questions(
                assessment_id,
                user_id,
                stage="preliminary",
            )

        elif stage == "follow_up":

            candidates, priorities = _get_follow_up_context(
                assessment_id,
                user_id,
            )

            questions = get_assessment_questions(
                assessment_id,
                user_id,
                stage="follow_up",
                candidate_disease_codes=candidates,
                priority_by_disease=priorities,
            )

        else:
            raise AssessmentWorkflowError(
                "stage must be 'preliminary' or 'follow_up'."
            )

        return jsonify({
            "status": "success",
            "assessment_id": assessment_id,
            "stage": stage,
            "count": len(questions),
            "disease_priorities": priorities,
            "data": questions,
        }), 200

    except AssessmentWorkflowError as exc:
        return _error_response(exc, _exception_status(exc))


# ============================================================
# SAVE ANSWERS
# ============================================================

@assessment_workflow_bp.post("/<int:assessment_id>/answers")
@login_required
def save_answers(assessment_id):
    """Save preliminary or follow-up answers incrementally."""

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return _error_response(
            AssessmentWorkflowError(
                "A JSON request body is required."
            )
        )

    user_id = int(session["user_id"])

    stage = payload.get("stage", "preliminary")
    answers = payload.get("answers")

    try:
        _ensure_assessment_editable(assessment_id, user_id)

        if not isinstance(answers, dict):
            raise AssessmentWorkflowError(
                "answers must be a JSON object."
            )

        require_all_required = _parse_require_all_required(payload)

        candidates = None
        priorities = None

        if stage == "follow_up":

            candidates, priorities = _get_follow_up_context(
                assessment_id,
                user_id,
            )

        elif stage != "preliminary":
            raise AssessmentWorkflowError(
                "stage must be 'preliminary' or 'follow_up'."
            )

        saved = save_assessment_stage_answers(
            assessment_id,
            user_id,
            answers,
            stage=stage,
            candidate_disease_codes=candidates,
            priority_by_disease=priorities,
            require_all_required=require_all_required,
        )

        progress = get_assessment_progress(
            assessment_id,
            user_id,
        )

        return jsonify({
            "status": "success",
            "message": "Assessment answers saved.",
            "assessment_id": assessment_id,
            "stage": stage,
            "saved_count": saved,
            "progress": progress,
        }), 200

    except AssessmentWorkflowError as exc:
        return _error_response(exc, _exception_status(exc))


# ============================================================
# UPLOAD DROPPINGS IMAGE
# ============================================================

@assessment_workflow_bp.post("/<int:assessment_id>/images")
@login_required
def upload_assessment_images(assessment_id):
    """
    Upload the preliminary droppings image.

    Feather image uploads are intentionally not supported.
    """

    user_id = int(session["user_id"])
    destination = None

    try:
        _ensure_assessment_editable(assessment_id, user_id)

        image_file = request.files.get("droppings_image")

        original_name, extension = _validate_image(image_file)
        file_size = _get_uploaded_file_size(image_file)

        assessment_dir = (
            Path(UPLOAD_DIR) / f"assessment_{assessment_id}"
        )
        assessment_dir.mkdir(parents=True, exist_ok=True)

        unique_name = f"droppings_{uuid4().hex}.{extension}"
        destination = assessment_dir / unique_name

        image_file.save(destination)

        # Confirm that the saved file matches the size checked
        # before writing it.
        saved_size = destination.stat().st_size

        if saved_size != file_size:
            raise ValueError(
                "The uploaded image could not be saved correctly."
            )

        relative_path = str(
            destination.relative_to(Path(UPLOAD_DIR))
        )

        mime_type = (
            mimetypes.guess_type(original_name)[0]
            or image_file.mimetype
            or "application/octet-stream"
        )

        with get_db_connection() as connection:
            connection.execute(
                """
                INSERT INTO assessment_images (
                    assessment_id,
                    image_type,
                    file_path,
                    original_filename,
                    mime_type,
                    size_bytes
                )
                VALUES (?, 'droppings', ?, ?, ?, ?)
                """,
                (
                    assessment_id,
                    relative_path,
                    original_name,
                    mime_type,
                    saved_size,
                ),
            )

        return jsonify({
            "status": "success",
            "message": "Droppings image uploaded successfully.",
            "assessment_id": assessment_id,
            "uploaded": {
                "image_type": "droppings",
                "filename": original_name,
                "size_bytes": saved_size,
            },
        }), 201

    except ValueError as exc:
        if destination is not None:
            destination.unlink(missing_ok=True)

        return _error_response(exc, 400)

    except AssessmentWorkflowError as exc:
        if destination is not None:
            destination.unlink(missing_ok=True)

        return _error_response(exc, _exception_status(exc))

    except Exception:
        if destination is not None:
            destination.unlink(missing_ok=True)

        current_app.logger.exception(
            "Droppings image upload failed."
        )

        return _error_response(
            DiseaseEvaluationError(
                "Image upload failed. Please try again."
            ),
            500,
        )


# ============================================================
# PRELIMINARY EVALUATION
# ============================================================

@assessment_workflow_bp.post("/<int:assessment_id>/evaluate")
@login_required
def evaluate_preliminary_assessment(assessment_id):
    """
    Evaluate preliminary information and droppings CNN evidence.

    This generates preliminary disease candidates, not the final
    suspected disease.
    """

    user_id = int(session["user_id"])

    try:
        _ensure_assessment_editable(assessment_id, user_id)

        # Do not evaluate based on a partially completed
        # preliminary questionnaire.
        validate_preliminary_completion(
            assessment_id,
            user_id,
        )

        droppings_prediction = None

        image_path = _get_latest_droppings_image(
            assessment_id
        )

        if image_path is not None:

            if not image_path.is_file():
                raise DiseaseEvaluationError(
                    "The uploaded droppings image could not be found."
                )

            from services.model_service import predict_droppings

            raw = predict_droppings(str(image_path))

            if not isinstance(raw, dict):
                raise DiseaseEvaluationError(
                    "The droppings model returned an invalid prediction."
                )

            required_prediction_fields = {
                "predicted_class",
                "confidence",
                "all_probabilities",
            }

            if not required_prediction_fields.issubset(raw):
                raise DiseaseEvaluationError(
                    "The droppings model returned incomplete prediction data."
                )

            droppings_prediction = {
                "predicted_class": raw["predicted_class"],
                "confidence": raw["confidence"],
                "all_probabilities": raw["all_probabilities"],
            }

        result = evaluate_assessment(
            assessment_id,
            user_id,
            droppings_prediction=droppings_prediction,
        )

        return jsonify({
            "status": "success",
            "message": (
                "Preliminary assessment evaluated successfully."
            ),
            "data": result,
        }), 200

    except (
        AssessmentWorkflowError,
        DiseaseEvaluationError,
    ) as exc:
        return _error_response(exc, _exception_status(exc))

    except Exception:
        current_app.logger.exception(
            "Assessment preliminary evaluation failed."
        )

        return _error_response(
            DiseaseEvaluationError(
                "Preliminary evaluation failed. Check the model "
                "files and server logs, then try again."
            ),
            500,
        )


# ============================================================
# FINALIZE FOLLOW-UP ASSESSMENT
# ============================================================

@assessment_workflow_bp.post("/<int:assessment_id>/finalize")
@login_required
def finalize_follow_up(assessment_id):
    """Finalize an assessment after its follow-up stage."""

    try:
        user_id = int(session["user_id"])

        _ensure_assessment_editable(
            assessment_id,
            user_id,
        )

        result = finalize_follow_up_assessment(
            assessment_id,
            user_id,
        )

        return jsonify({
            "status": "success",
            "message": "Assessment finalized successfully.",
            "data": result,
        }), 200

    except (
        AssessmentWorkflowError,
        DiseaseEvaluationError,
    ) as exc:
        return _error_response(exc, _exception_status(exc))

    except Exception:
        current_app.logger.exception(
            "Follow-up assessment finalization failed."
        )

        return _error_response(
            DiseaseEvaluationError(
                "Unable to finalize this assessment."
            ),
            500,
        )


# ============================================================
# ASSESSMENT PROGRESS
# ============================================================

@assessment_workflow_bp.get("/<int:assessment_id>/progress")
@login_required
def assessment_progress(assessment_id):
    """Return preliminary and follow-up completion progress."""

    try:
        progress = get_assessment_progress(
            assessment_id,
            int(session["user_id"]),
        )

        return jsonify({
            "status": "success",
            "assessment_id": assessment_id,
            "data": progress,
        }), 200

    except AssessmentWorkflowError as exc:
        return _error_response(exc, _exception_status(exc))


# ============================================================
# ASSESSMENT RESULTS
# ============================================================

@assessment_workflow_bp.get("/<int:assessment_id>/results")
@login_required
def assessment_results(assessment_id):
    """Return the current preliminary or finalized evaluation."""

    try:
        result = get_assessment_evaluation(
            assessment_id,
            int(session["user_id"]),
        )

        return jsonify({
            "status": "success",
            "data": result,
        }), 200

    except DiseaseEvaluationError as exc:
        return _error_response(exc, _exception_status(exc))


# ============================================================
# REQUEST SIZE ERROR
# ============================================================

@assessment_workflow_bp.errorhandler(RequestEntityTooLarge)
def handle_request_too_large(exc):
    return _error_response(
        ValueError(
            "The uploaded request is too large. "
            "The droppings image must not exceed 5 MB."
        ),
        413,
    )
