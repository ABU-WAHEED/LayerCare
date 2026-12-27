
import uuid
from functools import wraps

from flask import Blueprint, jsonify, request, session
from werkzeug.utils import secure_filename

from services.model_service import predict_droppings
from services.disease_service import score_assessment

from database import get_db_connection
from config import UPLOAD_DIR, Config


# ============================================================
# AUTHENTICATION
# ============================================================

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({
                "status": "error",
                "message": "Authentication required. Please log in."
            }), 401

        return f(*args, **kwargs)

    return decorated


# ============================================================
# BLUEPRINT CONFIGURATION
# ============================================================

disease_bp = Blueprint(
    "disease",
    __name__,
    url_prefix="/api/assess"
)

ALLOWED_EXTENSIONS = Config.ALLOWED_IMAGE_EXTENSIONS


# ============================================================
# IMAGE HELPERS
# ============================================================

def allowed_file(filename):
    """Return True if the file has an allowed image extension."""

    return (
        bool(filename)
        and "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def save_uploaded_image(file_storage, subfolder):
    """
    Save an uploaded image safely.

    Returns the relative path stored in the database.
    Returns None when no image is provided.
    """

    if not file_storage or not file_storage.filename:
        return None

    if not allowed_file(file_storage.filename):
        raise ValueError(
            "Only JPG, JPEG, PNG or WEBP images are allowed."
        )

    original = secure_filename(file_storage.filename)

    if "." not in original:
        raise ValueError("Invalid image filename.")

    extension = original.rsplit(".", 1)[1].lower()

    target_dir = UPLOAD_DIR / subfolder
    target_dir.mkdir(parents=True, exist_ok=True)

    unique_name = f"{uuid.uuid4().hex}.{extension}"
    full_path = target_dir / unique_name

    file_storage.save(full_path)

    return f"{subfolder}/{unique_name}"


def delete_uploaded_file(relative_path):
    """Remove an uploaded file if it exists."""

    if not relative_path:
        return

    try:
        full_path = UPLOAD_DIR / relative_path
        if full_path.exists() and full_path.is_file():
            full_path.unlink()
    except OSError as exc:
        print(f"Uploaded file cleanup warning: {exc}")


# ============================================================
# CREATE ASSESSMENT
# ============================================================

@disease_bp.post("")
@login_required
def create_assessment():
    """
    Create a legacy disease assessment.

    Supports droppings image uploads only.
    The newer multi-stage assessment is handled by
    assessment_workflow_routes.py.
    """

    data = request.form

    # --------------------------------------------------------
    # 1. Collect fields
    # --------------------------------------------------------

    bird_age = (
        data.get("bird_age_weeks")
        or data.get("birdAge")
    )

    total_birds = (
        data.get("total_birds")
        or data.get("totalBirds")
    )

    affected_birds = (
        data.get("affected_birds")
        or data.get("affectedBirds")
    )

    deaths = (
        data.get("deaths")
        if data.get("deaths") is not None
        else data.get("deadBirds")
    )

    symptoms = data.get("symptoms")

    newcastle = (
        data.get("newcastle_vaccinated")
        or data.get("newcastleVaccine")
    )

    gumboro = (
        data.get("gumboro_vaccinated")
        or data.get("gumboroVaccine")
    )

    notes = (
        data.get("assessment_notes")
        or data.get("otherSymptoms")
        or ""
    )

    flock_id = data.get("flock_id")

    # --------------------------------------------------------
    # 2. Validate required fields
    # --------------------------------------------------------

    if not bird_age:
        return jsonify({
            "status": "error",
            "message": "Bird age is required."
        }), 400

    if not total_birds:
        return jsonify({
            "status": "error",
            "message": "Total birds is required."
        }), 400

    if affected_birds is None or affected_birds == "":
        return jsonify({
            "status": "error",
            "message": "Number of affected birds is required."
        }), 400

    if deaths is None or deaths == "":
        return jsonify({
            "status": "error",
            "message": "Number of deaths is required."
        }), 400

    if not symptoms:
        return jsonify({
            "status": "error",
            "message": "Please select at least one symptom."
        }), 400

    if not newcastle:
        return jsonify({
            "status": "error",
            "message": "Newcastle vaccination status is required."
        }), 400

    if not gumboro:
        return jsonify({
            "status": "error",
            "message": "Gumboro vaccination status is required."
        }), 400

    try:
        total_birds = int(total_birds)
        affected_birds = int(affected_birds)
        deaths = int(deaths)

    except (TypeError, ValueError):
        return jsonify({
            "status": "error",
            "message": (
                "Total birds, affected birds and deaths "
                "must be whole numbers."
            )
        }), 400

    if total_birds < 1:
        return jsonify({
            "status": "error",
            "message": "Total birds must be at least 1."
        }), 400

    if affected_birds < 0 or deaths < 0:
        return jsonify({
            "status": "error",
            "message": "Affected birds and deaths cannot be negative."
        }), 400

    if affected_birds > total_birds or deaths > total_birds:
        return jsonify({
            "status": "error",
            "message": (
                "Affected birds and deaths cannot exceed "
                "the total flock population."
            )
        }), 400

    # --------------------------------------------------------
    # 3. Normalize vaccination values
    # --------------------------------------------------------

    newcastle_val = 1 if newcastle == "vaccinated" else 0
    gumboro_val = 1 if gumboro == "vaccinated" else 0

    # --------------------------------------------------------
    # 4. Validate optional flock ID
    # --------------------------------------------------------

    if flock_id:
        try:
            flock_id = int(flock_id)

            if flock_id <= 0:
                raise ValueError

        except (TypeError, ValueError):
            return jsonify({
                "status": "error",
                "message": "Invalid flock ID."
            }), 400

    else:
        flock_id = None

    user_id = session["user_id"]

    # --------------------------------------------------------
    # 5. Save droppings image only
    # --------------------------------------------------------

    droppings_path = None

    try:
        if "droppings_image" in request.files:
            droppings_path = save_uploaded_image(
                request.files["droppings_image"],
                "droppings"
            )

    except ValueError as exc:
        return jsonify({
            "status": "error",
            "message": str(exc)
        }), 400

    except Exception as exc:
        return jsonify({
            "status": "error",
            "message": f"Could not save uploaded image: {exc}"
        }), 500

    # --------------------------------------------------------
    # 6. Save assessment
    # --------------------------------------------------------

    assessment_id = None

    try:
        with get_db_connection() as connection:

            # Verify flock ownership and ensure it is active.
            if flock_id is not None:
                flock = connection.execute(
                    """
                    SELECT id
                    FROM flocks
                    WHERE id = ?
                      AND user_id = ?
                      AND LOWER(TRIM(status)) = 'active'
                    """,
                    (flock_id, user_id)
                ).fetchone()

                if flock is None:
                    delete_uploaded_file(droppings_path)

                    return jsonify({
                        "status": "error",
                        "message": (
                            "The selected flock is unavailable. "
                            "Please select an active flock."
                        )
                    }), 400
            cursor = connection.execute(
                """
                INSERT INTO disease_assessments (
                    user_id,
                    flock_id,
                    bird_age_weeks,
                    total_birds,
                    affected_birds,
                    deaths,
                    symptoms,
                    newcastle_vaccinated,
                    gumboro_vaccinated,
                    droppings_image_path,
                    assessment_notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    flock_id,
                    bird_age,
                    total_birds,
                    affected_birds,
                    deaths,
                    symptoms,
                    newcastle_val,
                    gumboro_val,
                    droppings_path,
                    notes
                )
            )

            assessment_id = cursor.lastrowid

        # ----------------------------------------------------
        # 7. Run droppings CNN
        # ----------------------------------------------------

        ncd_droppings_confidence = 0.0
        other_confidence = 0.0
        droppings_prediction = None

        if droppings_path:
            try:
                full_droppings_path = UPLOAD_DIR / droppings_path

                droppings_prediction = predict_droppings(
                    str(full_droppings_path)
                )

                ncd_droppings_confidence = (
                    droppings_prediction.get(
                        "newcastle_confidence", 0
                    )
                )

                other_confidence = (
                    droppings_prediction.get(
                        "coccidiosis_confidence", 0
                    )
                    + droppings_prediction.get(
                        "salmonella_confidence", 0
                    )
                )

            except Exception as model_err:
                # Assessment remains saved even if CNN inference fails.
                print(
                    f"Droppings model prediction warning: {model_err}"
                )

        # ----------------------------------------------------
        # 8. Prepare legacy rule-engine inputs
        # ----------------------------------------------------

        scoring_answers = {
            "age": bird_age,
            "spread": data.get("spread", "unknown"),
            "droppings_whitish": data.get(
                "droppings_whitish", "unknown"
            ),
            "first_symptom": data.get(
                "first_symptom", "unknown"
            ),
            "signs": (
                data.get("signs", "").split(",")
                if data.get("signs")
                else []
            ),
            "mortality": data.get("mortality", "unknown"),
            "vaccination": data.get("vaccination", "unknown"),
            "resp_progress": data.get(
                "resp_progress", "unknown"
            ),
            "neuro_progress": data.get(
                "neuro_progress", "unknown"
            ),
            "exposure": data.get("exposure", "unknown"),
            "ncd_droppings_confidence": (
                ncd_droppings_confidence
            ),
            "other_confidence": other_confidence,
        }

        scoring_answers["signs"] = [
            sign.strip()
            for sign in scoring_answers["signs"]
            if sign.strip()
        ]

        # ----------------------------------------------------
        # 9. Run legacy rule-engine scoring
        # ----------------------------------------------------

        score_result = score_assessment(scoring_answers)

        # ----------------------------------------------------
        # 10. Save legacy conclusion
        # ----------------------------------------------------

        with get_db_connection() as connection:
            connection.execute(
                """
                UPDATE disease_assessments
                SET model_prediction = ?,
                    model_confidence = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    score_result["conclusion"],
                    score_result["confidence"],
                    assessment_id,
                    user_id
                )
            )

        # ----------------------------------------------------
        # 11. Prepare response
        # ----------------------------------------------------

        response_data = {
            "id": assessment_id,
            "ncd_score": score_result["ncd_score"],
            "gumboro_score": score_result["gumboro_score"],
            "ncd_percent": score_result.get("ncd_percent"),
            "gumboro_percent": score_result.get("gumboro_percent"),
            "confidence": score_result["confidence"],
            "conclusion": score_result["conclusion"],
            "disclaimer": score_result["disclaimer"],
            "droppings_image_path": droppings_path,
        }

        if droppings_prediction:
            response_data["droppings_model"] = droppings_prediction

        return jsonify({
            "status": "success",
            "message": "Assessment saved and scored successfully.",
            "data": response_data
        }), 201

    except Exception as exc:
        if assessment_id is None:
            delete_uploaded_file(droppings_path)

        return jsonify({
            "status": "error",
            "message": f"Assessment could not be completed: {exc}"
        }), 500


# ============================================================
# LIST ASSESSMENTS
# ============================================================

@disease_bp.get("")
@login_required
def list_assessments():
    """Return all saved assessments belonging to the logged-in user."""

    user_id = session["user_id"]

    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM disease_assessments
            WHERE user_id = ?
            ORDER BY assessment_date DESC, id DESC
            """,
            (user_id,)
        ).fetchall()

    data = []

    for row in rows:
        data.append({
            "id": row["id"],
            "assessment_date": row["assessment_date"],
            "bird_age_weeks": row["bird_age_weeks"],
            "total_birds": row["total_birds"],
            "affected_birds": row["affected_birds"],
            "deaths": row["deaths"],
            "symptoms": row["symptoms"],
            "newcastle_vaccinated": bool(
                row["newcastle_vaccinated"]
            ),
            "gumboro_vaccinated": bool(
                row["gumboro_vaccinated"]
            ),
            "droppings_image_path": row["droppings_image_path"],
            "assessment_notes": row["assessment_notes"],
            "model_prediction": row["model_prediction"],
            "model_confidence": row["model_confidence"],
        })

    return jsonify({
        "status": "success",
        "count": len(data),
        "data": data
    }), 200
