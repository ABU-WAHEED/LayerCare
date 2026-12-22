"""
LayerCare assessment workflow orchestration.

Coordinates assessment ownership, question retrieval, answer validation,
persistence, disease priority calculation and progress tracking.

This module does not independently establish clinical diagnoses.
"""

import json
import math
from typing import Any, Dict, Iterable, Optional

from database import get_db_connection

from services.question_service import (
    get_preliminary_questions,
    get_follow_up_questions,
    get_assessment_answers,
    save_assessment_answers,
    _normalize_follow_up_code,
)


# ============================================================
# ERRORS
# ============================================================

class AssessmentWorkflowError(ValueError):
    """Raised when an assessment workflow request is invalid."""

# ============================================================
# DISEASE AGE SUITABILITY
# ============================================================

AGE_GROUPS = {
    "1_to_2_weeks",
    "3_to_6_weeks",
    "7_to_8_weeks",
    "9_to_14_weeks",
    "15_to_20_weeks",
    "above_20_weeks",
}

AGE_SUITABILITY = {
    "newcastle_disease": {
        "1_to_2_weeks",
        "3_to_6_weeks",
        "7_to_8_weeks",
    },
    "gumboro": {
        "1_to_2_weeks",
        "3_to_6_weeks",
    },
    "salmonellosis": {
        "1_to_2_weeks",
        "3_to_6_weeks",
        "7_to_8_weeks",
        "above_20_weeks",
    },
    "fowl_cholera": {
        "9_to_14_weeks",
        "15_to_20_weeks",
        "above_20_weeks",
    },
    "coccidiosis": {
        "1_to_2_weeks",
        "3_to_6_weeks",
        "7_to_8_weeks",
        "9_to_14_weeks",
        "15_to_20_weeks",
    },
}

MODEL_CLASS_TO_CODE = {
    "coccidiosis": "coccidiosis",
    "newcastle": "newcastle_disease",
    "newcastle disease": "newcastle_disease",
    "newcastle_disease": "newcastle_disease",
    "salmonella": "salmonellosis",
    "salmonellosis": "salmonellosis",
}


# ============================================================
# COMMON HELPERS
# ============================================================

def _load_json_object(value):
    """Safely load a JSON object or return an empty dictionary."""

    if not value:
        return {}

    try:
        result = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {}

    if isinstance(result, dict):
        return result

    if isinstance(result, list):
        converted = {}

        for item in result:
            if not isinstance(item, dict):
                continue

            code = item.get("question_code") or item.get("code")
            answer = item.get("answer")

            if code:
                converted[str(code)] = answer

        return converted

    return {}


def _has_answer(value):
    """Return whether a preliminary answer contains a usable value."""

    if value is None:
        return False

    if isinstance(value, str):
        return bool(value.strip())

    if isinstance(value, list):
        return len(value) > 0

    return True


def _normalise_answer(value):
    """Normalize answer values for consistent comparison."""

    if isinstance(value, str):
        normalized = value.strip().lower()

        mapping = {
            "yes": "Yes",
            "no": "No",
            "not sure": "Not sure",
            "not_sure": "Not sure",
        }

        return mapping.get(normalized, value.strip())

    if value is True:
        return "Yes"

    if value is False:
        return "No"

    return value


def _get_assessment_record(assessment_id, user_id, db_path=None):
    """Retrieve an assessment belonging to the requesting user."""

    with get_db_connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT
                id,
                user_id,
                assessment_status,
                bird_age_group,
                preliminary_answers_json
            FROM disease_assessments
            WHERE id = ?
              AND user_id = ?
            """,
            (assessment_id, user_id),
        ).fetchone()

    if row is None:
        raise AssessmentWorkflowError(
            "Assessment was not found for this user."
        )

    return row


def _verify_assessment_owner(
    assessment_id: int,
    user_id: int,
    db_path=None,
):
    """Verify that an assessment belongs to the requesting user."""

    if (
        isinstance(assessment_id, bool)
        or not isinstance(assessment_id, int)
        or assessment_id < 1
    ):
        raise AssessmentWorkflowError(
            "assessment_id must be a positive integer."
        )

    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or user_id < 1
    ):
        raise AssessmentWorkflowError(
            "user_id must be a positive integer."
        )

    _get_assessment_record(
        assessment_id,
        user_id,
        db_path=db_path,
    )


def _ensure_assessment_editable(
    assessment_id,
    user_id,
    db_path=None,
):
    """Reject modifications after finalization."""

    row = _get_assessment_record(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    if str(row["assessment_status"] or "").lower() == "completed":
        raise AssessmentWorkflowError(
            "This assessment has already been finalized and cannot be modified."
        )

    return row


# ============================================================
# SAVED ANSWER RETRIEVAL
# ============================================================

def _get_preliminary_answers(assessment_id: int, db_path=None):
    """Retrieve preliminary answers from disease_assessments."""

    with get_db_connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT preliminary_answers_json
            FROM disease_assessments
            WHERE id = ?
            """,
            (assessment_id,),
        ).fetchone()

    if row is None:
        return {}

    return _load_json_object(
        row["preliminary_answers_json"]
    )


def _get_follow_up_answer_map(assessment_id, db_path=None):
    """Return saved follow-up answers indexed by normalized symptom code."""

    saved_answers = get_assessment_answers(
        assessment_id,
        db_path=db_path,
    )

    answer_map = {}

    for item in saved_answers:
        code = item.get("question_code")

        if not code:
            continue

        base_code = _normalize_follow_up_code(str(code))

        answer_map[base_code] = _normalise_answer(
            item.get("answer")
        )

    return answer_map


def _answered_codes(assessment_id, db_path=None):
    """
    Return normalized codes that already have saved answers.

    Priority suffixes are removed so a symptom cannot be asked again
    simply because it is linked to another disease or priority.
    """

    answered = set()

    preliminary = _get_preliminary_answers(
        assessment_id,
        db_path=db_path,
    )

    for code, value in preliminary.items():
        if code and _has_answer(value):
            answered.add(str(code))

    follow_up = _get_follow_up_answer_map(
        assessment_id,
        db_path=db_path,
    )

    answered.update(follow_up.keys())

    return answered


# ============================================================
# PRELIMINARY AGE RETRIEVAL
# ============================================================

def _get_assessment_age_group(assessment_id: int, db_path=None):
    """Read bird age from the dedicated column or legacy JSON."""

    with get_db_connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT
                bird_age_group,
                preliminary_answers_json
            FROM disease_assessments
            WHERE id = ?
            """,
            (assessment_id,),
        ).fetchone()

    if row is None:
        return None

    age = row["bird_age_group"]

    if age:
        return age

    preliminary = _load_json_object(
        row["preliminary_answers_json"]
    )

    return preliminary.get("bird_age_group")


# ============================================================
# CNN PREDICTION RETRIEVAL
# ============================================================

def _get_droppings_prediction(assessment_id: int, db_path=None):
    """Retrieve the latest completed droppings CNN prediction."""

    with get_db_connection(db_path) as connection:
        prediction = connection.execute(
            """
            SELECT predicted_class
            FROM assessment_predictions
            WHERE assessment_id = ?
              AND model_type = 'droppings'
              AND prediction_status = 'completed'
            ORDER BY id DESC
            LIMIT 1
            """,
            (assessment_id,),
        ).fetchone()

    if prediction is None or not prediction["predicted_class"]:
        return None

    predicted_class = str(
        prediction["predicted_class"]
    ).strip().lower()

    return MODEL_CLASS_TO_CODE.get(predicted_class)


# ============================================================
# DISEASE PRIORITY CALCULATION
# ============================================================

def get_assessment_disease_priorities(
    assessment_id: int,
    user_id: int,
    db_path=None,
):
    """
    Derive Highest, High and Low follow-up tiers.

    Highest:
        CNN predicts the disease and bird age is suitable.

    High:
        CNN predicts the disease but age is outside the configured
        range, OR the CNN does not predict it but age is suitable.

    Low:
        Neither CNN prediction nor age suitability supports it.

    Unknown age is treated as uncertain and assigned High.

    Gumboro and Fowl Cholera cannot receive Highest through the
    droppings CNN because they are not CNN output classes.
    """

    _verify_assessment_owner(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    age = _get_assessment_age_group(
        assessment_id,
        db_path=db_path,
    )

    predicted_disease = _get_droppings_prediction(
        assessment_id,
        db_path=db_path,
    )

    priorities = {}

    for disease_code, suitable_ages in AGE_SUITABILITY.items():

        if age not in AGE_GROUPS:
            priorities[disease_code] = "high"
            continue

        within_age_range = age in suitable_ages
        predicted_by_model = disease_code == predicted_disease

        if predicted_by_model and within_age_range:
            tier = "highest"

        elif predicted_by_model or within_age_range:
            tier = "high"

        else:
            tier = "low"

        priorities[disease_code] = tier

    return priorities


# ============================================================
# QUESTION RETRIEVAL
# ============================================================

def get_assessment_questions(
    assessment_id: int,
    user_id: int,
    *,
    stage: str = "preliminary",
    candidate_disease_codes: Optional[Iterable[str]] = None,
    limit: Optional[int] = None,
    priority_by_disease: Optional[Dict[str, str]] = None,
    include_answered: bool = False,
    db_path=None,
):
    """
    Retrieve questions for an assessment.

    include_answered=False:
        Normal display mode. Previously answered questions are hidden.

    include_answered=True:
        Validation/editing mode. Previously answered questions remain
        available so a farmer can update an earlier answer.
    """

    _verify_assessment_owner(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    if limit is not None:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 1
        ):
            raise AssessmentWorkflowError(
                "limit must be a positive integer."
            )

    answered = _answered_codes(
        assessment_id,
        db_path=db_path,
    )

    # --------------------------------------------------------
    # PRELIMINARY QUESTIONS
    # --------------------------------------------------------

    if stage == "preliminary":

        questions = get_preliminary_questions(
            db_path=db_path,
        )

        if not include_answered:
            questions = [
                question
                for question in questions
                if question["question_code"] not in answered
            ]

        if limit is not None:
            questions = questions[:limit]

        return questions

    # --------------------------------------------------------
    # FOLLOW-UP QUESTIONS
    # --------------------------------------------------------

    if stage == "follow_up":

        if candidate_disease_codes is None:
            raise AssessmentWorkflowError(
                "candidate_disease_codes are required for follow-up questions."
            )

        questions = get_follow_up_questions(
            candidate_disease_codes,
            answered_question_codes=None,
            limit=None,
            priority_by_disease=priority_by_disease,
            db_path=db_path,
        )

        selected = []
        seen_codes = set()

        for question in questions:

            base_code = _normalize_follow_up_code(
                question["question_code"]
            )

            if not include_answered and base_code in answered:
                continue

            # Prevent duplicate symptoms from being returned under
            # multiple priority-specific question-bank records.
            if base_code in seen_codes:
                continue

            seen_codes.add(base_code)
            selected.append(question)

        if limit is not None:
            selected = selected[:limit]

        return selected

    raise AssessmentWorkflowError(
        "stage must be 'preliminary' or 'follow_up'."
    )


# ============================================================
# REQUIRED QUESTION COMPLETION
# ============================================================


def get_preliminary_completion(
    assessment_id,
    user_id,
    db_path=None,
):
    """
    Calculate preliminary completion using all active preliminary
    questions, not just the questions still waiting to be answered.
    """

    _verify_assessment_owner(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    questions = get_preliminary_questions(
        db_path=db_path,
    )

    answers = _get_preliminary_answers(
        assessment_id,
        db_path=db_path,
    )

    required_questions = [
        question
        for question in questions
        if bool(question.get("is_required"))
    ]

    answered_required = [
        question
        for question in required_questions
        if (
            question["question_code"] in answers
            and _has_answer(
                answers[question["question_code"]]
            )
        )
    ]

    total_required = len(required_questions)
    completed_required = len(answered_required)
    remaining = total_required - completed_required

    return {
        "answered": sum(
            1
            for question in questions
            if (
                question["question_code"] in answers
                and _has_answer(
                    answers[question["question_code"]]
                )
            )
        ),
        "required": total_required,
        "completed_required": completed_required,
        "remaining_required": remaining,
        "complete": remaining == 0,
    }


def validate_preliminary_completion(
    assessment_id,
    user_id,
    db_path=None,
):
    """Raise an error if required preliminary questions remain."""

    completion = get_preliminary_completion(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    if not completion["complete"]:
        raise AssessmentWorkflowError(
            "Complete all required preliminary questions before "
            "evaluating the assessment. "
            f"{completion['remaining_required']} required question(s) remain."
        )

    return completion

def get_follow_up_completion(
    assessment_id,
    user_id,
    *,
    candidate_disease_codes=None,
    priority_by_disease=None,
    db_path=None,
):
    """
    Calculate follow-up completion against the current candidate
    diseases and their priority-specific question requirements.
    """

    _verify_assessment_owner(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    if candidate_disease_codes is None:
        with get_db_connection(db_path) as connection:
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

        candidate_disease_codes = [
            row["disease_code"]
            for row in rows
        ]

    candidates = list(candidate_disease_codes)

    if not candidates:
        return {
            "answered": 0,
            "required": 0,
            "completed_required": 0,
            "remaining_required": 0,
            "complete": False,
        }

    if priority_by_disease is None:
        priority_by_disease = get_assessment_disease_priorities(
            assessment_id,
            user_id,
            db_path=db_path,
        )

    questions = get_assessment_questions(
        assessment_id,
        user_id,
        stage="follow_up",
        candidate_disease_codes=candidates,
        priority_by_disease=priority_by_disease,
        include_answered=True,
        db_path=db_path,
    )

    required_codes = {
        _normalize_follow_up_code(question["question_code"])
        for question in questions
        if bool(question.get("is_required"))
    }

    saved_answers = _get_follow_up_answer_map(
        assessment_id,
        db_path=db_path,
    )

    answered_required = required_codes.intersection(
        saved_answers.keys()
    )

    total_required = len(required_codes)
    completed_required = len(answered_required)
    remaining = total_required - completed_required

    return {
        "answered": len(saved_answers),
        "required": total_required,
        "completed_required": completed_required,
        "remaining_required": remaining,
        "complete": remaining == 0,
    }


def validate_follow_up_completion(
    assessment_id,
    user_id,
    *,
    candidate_disease_codes=None,
    priority_by_disease=None,
    db_path=None,
):
    """Raise an error if required follow-up answers remain."""

    completion = get_follow_up_completion(
        assessment_id,
        user_id,
        candidate_disease_codes=candidate_disease_codes,
        priority_by_disease=priority_by_disease,
        db_path=db_path,
    )

    if not completion["complete"]:
        raise AssessmentWorkflowError(
            "Complete all required follow-up questions before finalizing. "
            f"{completion['remaining_required']} required question(s) remain."
        )

    return completion


# ============================================================
# ANSWER VALIDATION
# ============================================================

def _validate_answer(
    question: Dict[str, Any],
    answer: Any,
):
    """Validate a response against the active question definition."""

    code = question["question_code"]
    answer_type = question["answer_type"]
    required = bool(question["is_required"])

    if answer is None or answer == "":
        if required:
            raise AssessmentWorkflowError(
                f"An answer is required for '{code}'."
            )
        return

    allowed = {
        option["value"]
        for option in question.get("options", [])
    }

    if answer_type == "single_choice":

        if not isinstance(answer, str) or answer not in allowed:
            raise AssessmentWorkflowError(
                f"Select a valid option for '{code}'."
            )

    elif answer_type == "multiple_choice":

        if not isinstance(answer, list):
            raise AssessmentWorkflowError(
                f"Select valid options for '{code}'."
            )

        if any(
            not isinstance(value, str) or value not in allowed
            for value in answer
        ):
            raise AssessmentWorkflowError(
                f"Select valid options for '{code}'."
            )

        if len(answer) != len(set(answer)):
            raise AssessmentWorkflowError(
                f"Duplicate options are not allowed for '{code}'."
            )

        if required and not answer:
            raise AssessmentWorkflowError(
                f"At least one option is required for '{code}'."
            )

    elif answer_type == "yes_no":

        normalized = (
            answer.strip().lower()
            if isinstance(answer, str)
            else answer
        )

        if normalized not in (
            True,
            False,
            "yes",
            "no",
            "not_sure",
            "not sure",
        ):
            raise AssessmentWorkflowError(
                f"Answer '{code}' with Yes, No or Not sure."
            )

    elif answer_type == "number":

        if isinstance(answer, bool) or not isinstance(
            answer,
            (int, float),
        ):
            raise AssessmentWorkflowError(
                f"A numeric answer is required for '{code}'."
            )

        if not math.isfinite(float(answer)):
            raise AssessmentWorkflowError(
                f"Enter a finite number for '{code}'."
            )

    elif answer_type == "text":

        if not isinstance(answer, str):
            raise AssessmentWorkflowError(
                f"A text answer is required for '{code}'."
            )

        if required and not answer.strip():
            raise AssessmentWorkflowError(
                f"An answer is required for '{code}'."
            )


# ============================================================
# SAVE ASSESSMENT STAGE ANSWERS
# ============================================================

def save_assessment_stage_answers(
    assessment_id: int,
    user_id: int,
    answers: Dict[str, Any],
    *,
    stage: str = "preliminary",
    candidate_disease_codes: Optional[Iterable[str]] = None,
    require_all_required: bool = False,
    priority_by_disease: Optional[Dict[str, str]] = None,
    db_path=None,
):
    """
    Validate and save preliminary or follow-up answers.

    Incremental saving is the default.

    Previously answered questions remain valid submission targets,
    allowing users to edit their saved answers.
    """

    _ensure_assessment_editable(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    if not isinstance(answers, dict):
        raise AssessmentWorkflowError(
            "answers must be a dictionary."
        )

    if not answers:
        raise AssessmentWorkflowError(
            "Provide at least one answer to save."
        )

    if stage not in {"preliminary", "follow_up"}:
        raise AssessmentWorkflowError(
            "stage must be 'preliminary' or 'follow_up'."
        )

    # Retrieve all currently valid questions, including answered ones.
    available = get_assessment_questions(
        assessment_id,
        user_id,
        stage=stage,
        candidate_disease_codes=candidate_disease_codes,
        priority_by_disease=priority_by_disease,
        include_answered=True,
        db_path=db_path,
    )

    by_code = {
        question["question_code"]: question
        for question in available
    }

    submitted_codes = set(answers)
    unknown_codes = submitted_codes - set(by_code)

    if unknown_codes:
        raise AssessmentWorkflowError(
            "These questions are not currently available: "
            + ", ".join(
                sorted(str(code) for code in unknown_codes)
            )
        )

    for code, answer in answers.items():
        _validate_answer(
            by_code[code],
            answer,
        )

    # When explicitly requested, check completeness using the
    # combined existing answers and this submission.
    if require_all_required:

        if stage == "preliminary":
            existing = _get_preliminary_answers(
                assessment_id,
                db_path=db_path,
            )

            combined = dict(existing)
            combined.update(answers)

            required_questions = [
                question
                for question in get_preliminary_questions(
                    db_path=db_path,
                )
                if bool(question.get("is_required"))
            ]

            missing = [
                question["question_code"]
                for question in required_questions
                if (
                    question["question_code"] not in combined
                    or not _has_answer(
                        combined[question["question_code"]]
                    )
                )
            ]

        else:
            existing = _get_follow_up_answer_map(
                assessment_id,
                db_path=db_path,
            )

            combined = dict(existing)

            for code, answer in answers.items():
                combined[
                    _normalize_follow_up_code(str(code))
                ] = _normalise_answer(answer)

            required_codes = {
                _normalize_follow_up_code(
                    question["question_code"]
                )
                for question in available
                if bool(question.get("is_required"))
            }

            missing = sorted(
                required_codes - set(combined.keys())
            )

        if missing:
            raise AssessmentWorkflowError(
                "Please answer the required questions: "
                + ", ".join(missing)
            )

    try:
        return save_assessment_answers(
            assessment_id,
            answers,
            db_path=db_path,
        )

    except ValueError as error:
        raise AssessmentWorkflowError(str(error)) from error


# ============================================================
# ASSESSMENT PROGRESS
# ============================================================


def get_assessment_progress(
    assessment_id: int,
    user_id: int,
    db_path=None,
):
    """
    Return preliminary and follow-up progress.

    Preserve follow-up completion details after finalization so
    completed assessments continue to report accurate progress.
    """

    _verify_assessment_owner(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    preliminary_answers = _get_preliminary_answers(
        assessment_id,
        db_path=db_path,
    )

    preliminary_count = sum(
        1
        for value in preliminary_answers.values()
        if _has_answer(value)
    )

    preliminary_completion = get_preliminary_completion(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    follow_up_answers = get_assessment_answers(
        assessment_id,
        db_path=db_path,
    )

    follow_up_count = len(follow_up_answers)

    with get_db_connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT
                aa.final_disease,
                da.assessment_status
            FROM disease_assessments da
            LEFT JOIN assessment_answers aa
                ON aa.assessment_id = da.id
            WHERE da.id = ?
              AND da.user_id = ?
            """,
            (assessment_id, user_id),
        ).fetchone()

    final_disease_saved = bool(
        row and row["final_disease"]
    )

    is_completed = bool(
        row
        and str(row["assessment_status"] or "").lower() == "completed"
    )

    follow_up_completion = {
        "answered": follow_up_count,
        "required": 0,
        "completed_required": 0,
        "remaining_required": 0,
        "complete": False,
    }

    if preliminary_completion["complete"]:

        with get_db_connection(db_path) as connection:
            candidate_rows = connection.execute(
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

        candidates = [
            item["disease_code"]
            for item in candidate_rows
        ]

        if candidates:
            priorities = get_assessment_disease_priorities(
                assessment_id,
                user_id,
                db_path=db_path,
            )

            follow_up_completion = get_follow_up_completion(
                assessment_id,
                user_id,
                candidate_disease_codes=candidates,
                priority_by_disease=priorities,
                db_path=db_path,
            )

            # A finalized assessment has already passed the
            # follow-up validation. Preserve that completed state.
            if is_completed:
                follow_up_completion["complete"] = True

    return {
        # Existing keys retained.
        "preliminary": preliminary_count,
        "follow_up": follow_up_count,
        "historical": 0,
        "finalized": final_disease_saved,

        # Additional progress details.
        "assessment_status": (
            row["assessment_status"] if row else None
        ),

        "preliminary_required": preliminary_completion["required"],
        "preliminary_completed_required": (
            preliminary_completion["completed_required"]
        ),
        "preliminary_remaining_required": (
            preliminary_completion["remaining_required"]
        ),
        "preliminary_complete": preliminary_completion["complete"],

        "follow_up_required": follow_up_completion["required"],
        "follow_up_completed_required": (
            follow_up_completion["completed_required"]
        ),
        "follow_up_remaining_required": (
            follow_up_completion["remaining_required"]
        ),
        "follow_up_complete": follow_up_completion["complete"],
    }
