
"""
LayerCare Disease Evaluation Service

Responsibilities:
1. Store droppings CNN evidence.
2. Retrieve preliminary assessment information.
3. Validate priority-specific follow-up answers.
4. Evaluate characteristic and supporting symptoms.
5. Compare competing disease candidates.
6. Save one final outcome for each assessment.

The droppings CNN provides class evidence for:
- Coccidiosis
- Newcastle
- Salmonella
- Healthy

It does not directly evaluate:
- Gumboro
- Fowl Cholera

A model prediction is supporting evidence only, not a confirmed diagnosis.
"""

import json
import math
from typing import Any, Dict, Iterable, Optional

from database import get_db_connection, SYMPTOM_COLUMNS


class DiseaseEvaluationError(ValueError):
    """Raised when disease-evaluation input is invalid."""


# ============================================================
# CONFIGURATION
# ============================================================

DROPPINGS_CLASS_TO_DISEASE = {
    "Coccidiosis": "coccidiosis",
    "NewCastle": "newcastle_disease",
    "Salmonella": "salmonellosis",
}

VALID_MODEL_CLASSES = {
    "Coccidiosis",
    "Healthy",
    "NewCastle",
    "Salmonella",
}

DISEASE_PREFIXES = {
    "newcastle_disease": "ncd",
    "salmonellosis": "salmonella",
    "gumboro": "gumboro",
    "fowl_cholera": "cholera",
    "coccidiosis": "cocci",
}

CNN_SUPPORTED_DISEASES = {
    "newcastle_disease",
    "salmonellosis",
    "coccidiosis",
}

NON_CNN_DISEASES = {
    "gumboro",
    "fowl_cholera",
}

VALID_PRIORITIES = {
    "highest",
    "high",
    "low",
}

VALID_ANSWERS = {
    "yes",
    "no",
    "not sure",
    "not asked",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def _json_safe(value: Any):
    """Convert supported values into JSON-compatible primitives."""

    if isinstance(value, dict):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]

    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, float) and not math.isfinite(value):
            raise DiseaseEvaluationError(
                "Prediction values must be finite numbers."
            )
        return value

    if hasattr(value, "item"):
        return _json_safe(value.item())

    raise DiseaseEvaluationError(
        "Prediction contains an unsupported value."
    )


def _normalise_probability(value: Any, label: str) -> float:
    """Validate a probability or confidence expressed as a percentage."""

    try:
        number = float(value)
    except (TypeError, ValueError):
        raise DiseaseEvaluationError(
            f"{label} must be numeric."
        )

    if not math.isfinite(number) or not 0 <= number <= 100:
        raise DiseaseEvaluationError(
            f"{label} must be between 0 and 100."
        )

    return number


def _decode_json(value, default=None):
    if value is None:
        return default

    try:
        return json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def _normalise_code(code: str) -> str:
    """Remove priority suffixes from question codes."""

    if not isinstance(code, str):
        return code

    for suffix in ("_highest", "_high", "_low"):
        if code.endswith(suffix):
            return code[:-len(suffix)]

    return code


def _normalise_answer(value):
    """Normalise supported answer values to database display values."""

    if value is None:
        return "Not asked"

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if not isinstance(value, str):
        return "Not asked"

    cleaned = value.strip().lower()

    if cleaned == "yes":
        return "Yes"

    if cleaned == "no":
        return "No"

    if cleaned in ("not sure", "not_sure"):
        return "Not sure"

    if cleaned == "not asked":
        return "Not asked"

    return "Not asked"


def _is_yes(value):
    return _normalise_answer(value) == "Yes"


def _is_answered(value):
    return _normalise_answer(value) != "Not asked"


def _ensure_answer_row(connection, assessment_id: int):
    """Ensure the one-row-per-assessment answer record exists."""

    connection.execute(
        """
        INSERT OR IGNORE INTO assessment_answers (assessment_id)
        VALUES (?)
        """,
        (assessment_id,),
    )


def _verify_owner(
    connection,
    assessment_id: int,
    user_id: int,
):
    """Verify assessment ownership and return its current status."""

    if (
        isinstance(assessment_id, bool)
        or not isinstance(assessment_id, int)
        or assessment_id < 1
    ):
        raise DiseaseEvaluationError(
            "assessment_id must be a positive integer."
        )

    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or user_id < 1
    ):
        raise DiseaseEvaluationError(
            "user_id must be a positive integer."
        )

    row = connection.execute(
        """
        SELECT id, assessment_status
        FROM disease_assessments
        WHERE id = ? AND user_id = ?
        """,
        (assessment_id, user_id),
    ).fetchone()

    if row is None:
        raise DiseaseEvaluationError(
            "Assessment was not found for this user."
        )

    return row


def _ensure_not_completed(assessment_row):
    """Prevent evaluation or finalization from changing a completed assessment."""

    if str(
        assessment_row["assessment_status"] or ""
    ).lower() == "completed":
        raise DiseaseEvaluationError(
            "This assessment has already been finalized and cannot be changed."
        )


def _begin_immediate(connection):
    """
    Acquire SQLite's write reservation before a multi-step operation.

    This prevents another writer from changing the assessment while
    its evaluation or finalization transaction is in progress.
    """

    connection.execute("BEGIN IMMEDIATE")


# ============================================================
# CNN PREDICTION NORMALISATION
# ============================================================

def _extract_droppings_prediction(
    prediction: Optional[Dict[str, Any]],
):
    """
    Normalise model_service.predict_droppings() output.

    Supported probability keys:
        all_probabilities
        probabilities

    Supported convenience confidence fields:
        coccidiosis_confidence
        healthy_confidence
        newcastle_confidence
        salmonella_confidence
    """

    if prediction is None:
        return None

    if not isinstance(prediction, dict):
        raise DiseaseEvaluationError(
            "droppings_prediction must be a dictionary."
        )

    predicted_class = (
        prediction.get("predicted_class")
        or prediction.get("class")
    )

    probabilities = (
        prediction.get("all_probabilities")
        or prediction.get("probabilities")
        or {}
    )

    if not isinstance(probabilities, dict):
        raise DiseaseEvaluationError(
            "Droppings probabilities must be a dictionary."
        )

    cleaned = {}

    for class_name, value in probabilities.items():
        class_name = str(class_name).strip()

        if class_name not in VALID_MODEL_CLASSES:
            raise DiseaseEvaluationError(
                f"Unsupported droppings model class: {class_name}"
            )

        cleaned[class_name] = _normalise_probability(
            value,
            f"Droppings probability for {class_name}",
        )

    confidence = prediction.get("confidence")

    if confidence is not None:
        confidence = _normalise_probability(
            confidence,
            "Droppings confidence",
        )

    convenience_fields = {
        "Coccidiosis": "coccidiosis_confidence",
        "Healthy": "healthy_confidence",
        "NewCastle": "newcastle_confidence",
        "Salmonella": "salmonella_confidence",
    }

    for class_name, field_name in convenience_fields.items():
        if (
            class_name not in cleaned
            and prediction.get(field_name) is not None
        ):
            cleaned[class_name] = _normalise_probability(
                prediction[field_name],
                field_name,
            )

    if predicted_class is not None:
        predicted_class = str(predicted_class).strip()

        if predicted_class not in VALID_MODEL_CLASSES:
            raise DiseaseEvaluationError(
                f"Unsupported droppings model class: {predicted_class}"
            )

    if predicted_class is None and cleaned:
        predicted_class = max(cleaned, key=cleaned.get)

    if confidence is None and predicted_class in cleaned:
        confidence = cleaned[predicted_class]

    if predicted_class is not None and confidence is None:
        raise DiseaseEvaluationError(
            "The droppings model prediction is missing its confidence."
        )

    if predicted_class is None and not cleaned:
        raise DiseaseEvaluationError(
            "The droppings model returned no prediction or probabilities."
        )

    return {
        "model_type": "droppings",
        "predicted_class": predicted_class,
        "confidence": confidence,
        "probabilities": cleaned,
        "model_version": prediction.get("model_version"),
        "prediction_status": "completed",
    }


# ============================================================
# PRELIMINARY CNN EVALUATION
# ============================================================

def evaluate_assessment(
    assessment_id: int,
    user_id: int,
    *,
    droppings_prediction: Optional[Dict[str, Any]] = None,
    candidate_disease_codes: Optional[Iterable[str]] = None,
    feather_prediction=None,
    db_path=None,
) -> Dict[str, Any]:
    """
    Store preliminary droppings-model evidence and create disease
    candidates.

    Existing droppings predictions are preserved when no new
    prediction is supplied. Feather predictions are intentionally
    ignored because the feather model is no longer part of the
    preliminary assessment.
    """

    # Validate the model response before opening the transaction.
    droppings = _extract_droppings_prediction(
        droppings_prediction
    )

    with get_db_connection(db_path) as connection:
        _begin_immediate(connection)

        assessment_row = _verify_owner(
            connection,
            assessment_id,
            user_id,
        )
        _ensure_not_completed(assessment_row)

        disease_rows = connection.execute(
            """
            SELECT id, disease_code, disease_name
            FROM diseases
            WHERE is_active = 1
            ORDER BY display_order, id
            """
        ).fetchall()

        catalogue = {
            row["disease_code"]: dict(row)
            for row in disease_rows
        }

        if candidate_disease_codes is None:
            selected_codes = list(catalogue.keys())
        else:
            if isinstance(candidate_disease_codes, (str, bytes)):
                raise DiseaseEvaluationError(
                    "candidate_disease_codes must be an iterable of codes."
                )

            selected_codes = list(
                dict.fromkeys(candidate_disease_codes)
            )

            if not all(
                isinstance(code, str) and code in catalogue
                for code in selected_codes
            ):
                unknown = [
                    str(code)
                    for code in selected_codes
                    if not isinstance(code, str) or code not in catalogue
                ]

                raise DiseaseEvaluationError(
                    "Unknown or inactive disease codes: "
                    + ", ".join(unknown)
                )

        if not selected_codes:
            raise DiseaseEvaluationError(
                "At least one disease candidate must be evaluated."
            )

        # Replace the previous droppings prediction only when
        # a new prediction has actually been supplied.
        if droppings is not None:
            connection.execute(
                """
                DELETE FROM assessment_predictions
                WHERE assessment_id = ?
                  AND model_type = 'droppings'
                """,
                (assessment_id,),
            )

            connection.execute(
                """
                INSERT INTO assessment_predictions (
                    assessment_id,
                    model_type,
                    predicted_class,
                    confidence,
                    probabilities_json,
                    model_version,
                    prediction_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assessment_id,
                    droppings["model_type"],
                    droppings["predicted_class"],
                    droppings["confidence"],
                    json.dumps(
                        droppings["probabilities"],
                        ensure_ascii=False,
                        allow_nan=False,
                    ),
                    droppings["model_version"],
                    droppings["prediction_status"],
                ),
            )

        else:
            previous = connection.execute(
                """
                SELECT
                    predicted_class,
                    confidence,
                    probabilities_json,
                    model_version,
                    prediction_status
                FROM assessment_predictions
                WHERE assessment_id = ?
                  AND model_type = 'droppings'
                ORDER BY id DESC
                LIMIT 1
                """,
                (assessment_id,),
            ).fetchone()

            if previous:
                droppings = {
                    "model_type": "droppings",
                    "predicted_class": previous["predicted_class"],
                    "confidence": previous["confidence"],
                    "probabilities": _decode_json(
                        previous["probabilities_json"],
                        {},
                    ),
                    "model_version": previous["model_version"],
                    "prediction_status": previous["prediction_status"],
                }

        evidence_by_code = {
            code: []
            for code in selected_codes
        }

        if droppings:
            predicted_class = droppings["predicted_class"]

            for class_name, disease_code in (
                DROPPINGS_CLASS_TO_DISEASE.items()
            ):
                if disease_code not in evidence_by_code:
                    continue

                probability = droppings["probabilities"].get(
                    class_name
                )

                # Include evidence when the class has a probability
                # or is the model's predicted class.
                if (
                    probability is not None
                    or predicted_class == class_name
                ):
                    evidence_by_code[disease_code].append({
                        "source": "droppings_cnn",
                        "class": class_name,
                        "probability_percent": probability,
                        "is_predicted_class": (
                            predicted_class == class_name
                        ),
                        "interpretation": (
                            "Image-model evidence only; not a diagnosis."
                        ),
                    })

            if predicted_class == "Healthy":
                for code in selected_codes:
                    evidence_by_code[code].append({
                        "source": "droppings_cnn",
                        "class": "Healthy",
                        "probability_percent": (
                            droppings["probabilities"].get("Healthy")
                        ),
                        "interpretation": (
                            "The image resembles the model's Healthy class. "
                            "This does not rule out any disease."
                        ),
                    })

        # Replace preliminary disease candidates for this assessment.
        connection.execute(
            """
            DELETE FROM assessment_results
            WHERE assessment_id = ?
            """,
            (assessment_id,),
        )

        results = []

        for rank, code in enumerate(selected_codes, start=1):
            disease = catalogue[code]
            evidence = evidence_by_code[code]

            explanation = (
                "Retained as a candidate for follow-up assessment. "
                "The image model provides supporting evidence only "
                "and does not confirm or exclude this disease."
            )

            connection.execute(
                """
                INSERT INTO assessment_results (
                    assessment_id,
                    disease_id,
                    result_status,
                    score,
                    evidence_json,
                    explanation,
                    display_rank
                )
                VALUES (?, ?, 'possible', NULL, ?, ?, ?)
                """,
                (
                    assessment_id,
                    disease["id"],
                    json.dumps(
                        evidence,
                        ensure_ascii=False,
                        allow_nan=False,
                    ),
                    explanation,
                    rank,
                ),
            )

            results.append({
                "disease_code": code,
                "disease_name": disease["disease_name"],
                "status": "possible",
                "score": None,
                "evidence": evidence,
                "explanation": explanation,
            })

        connection.execute(
            """
            UPDATE disease_assessments
            SET assessment_status = 'in_progress',
                overall_conclusion = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                "Preliminary assessment recorded. Follow-up questions "
                "are required before reaching a final outcome.",
                assessment_id,
            ),
        )

    return {
        "assessment_id": assessment_id,
        "candidate_disease_codes": selected_codes,
        "results": results,
        "predictions_saved": (
            ["droppings"] if droppings else []
        ),
        "conclusion": (
            "These are possible conditions for further assessment, "
            "not confirmed diagnoses. A Healthy image prediction "
            "does not rule out disease."
        ),
        "urgent_attention": False,
        "rules_status": "awaiting_follow_up",
    }


# ============================================================
# RETRIEVE ASSESSMENT
# ============================================================

def get_assessment_evaluation(
    assessment_id: int,
    user_id: int,
    db_path=None,
):
    """Retrieve preliminary evidence and follow-up answers."""

    with get_db_connection(db_path) as connection:
        _verify_owner(
            connection,
            assessment_id,
            user_id,
        )

        result_rows = connection.execute(
            """
            SELECT
                d.disease_code,
                d.disease_name,
                ar.result_status,
                ar.score,
                ar.evidence_json,
                ar.explanation,
                ar.display_rank
            FROM assessment_results ar
            JOIN diseases d ON d.id = ar.disease_id
            WHERE ar.assessment_id = ?
            ORDER BY ar.display_rank, d.display_order
            """,
            (assessment_id,),
        ).fetchall()

        prediction_rows = connection.execute(
            """
            SELECT
                model_type,
                predicted_class,
                confidence,
                probabilities_json,
                model_version,
                prediction_status
            FROM assessment_predictions
            WHERE assessment_id = ?
            ORDER BY id
            """,
            (assessment_id,),
        ).fetchall()

        assessment_row = connection.execute(
            """
            SELECT
                da.id,
                da.assessment_date,
                da.bird_age_weeks,
                da.bird_age_group,
                da.total_birds,
                da.affected_birds,
                da.deaths,
                da.vaccination_status,
                da.vaccination_history,
                da.last_vaccination_date,
                da.preliminary_answers_json,
                da.overall_conclusion,
                da.assessment_status,
                da.flock_id,
                f.name AS flock_name,
                f.bird_count,
                u.farm_name
            FROM disease_assessments da
            LEFT JOIN flocks f ON f.id = da.flock_id
            LEFT JOIN users u ON u.id = da.user_id
            WHERE da.id = ?
            """,
            (assessment_id,),
        ).fetchone()

        answer_row = connection.execute(
            """
            SELECT *
            FROM assessment_answers
            WHERE assessment_id = ?
            """,
            (assessment_id,),
        ).fetchone()

        image_rows = connection.execute(
            """
            SELECT
                image_type,
                file_path,
                original_filename,
                mime_type
            FROM assessment_images
            WHERE assessment_id = ?
            ORDER BY id
            """,
            (assessment_id,),
        ).fetchall()

    assessment = (
        dict(assessment_row)
        if assessment_row
        else {}
    )

    preliminary_answers = _decode_json(
        assessment.get("preliminary_answers_json"),
        {},
    )

    if isinstance(preliminary_answers, list):
        converted = {}

        for item in preliminary_answers:
            if isinstance(item, dict):
                code = item.get("question_code")

                if code:
                    converted[code] = item.get("answer")

        preliminary_answers = converted

    if not isinstance(preliminary_answers, dict):
        preliminary_answers = {}

    follow_up_answers = []
    final_disease = None

    if answer_row:
        answer_data = dict(answer_row)

        for question_code, column_name in SYMPTOM_COLUMNS.items():
            answer_value = _normalise_answer(
                answer_data.get(column_name)
            )

            if answer_value == "Not asked":
                continue

            follow_up_answers.append({
                "question_code": question_code,
                "answer": answer_value,
                "answered_at": answer_data.get("answered_at"),
            })

        final_disease = answer_data.get("final_disease")

    final_disease_name = None

    if final_disease and final_disease != "Inconclusive":
        for row in result_rows:
            if row["disease_code"] == final_disease:
                final_disease_name = row["disease_name"]
                break

    assessment["final_disease"] = final_disease
    assessment["final_disease_name"] = (
        final_disease_name
        if final_disease != "Inconclusive"
        else "Inconclusive"
    )

    return {
        "assessment": assessment,
        "preliminary_answers": preliminary_answers,
        "answers": follow_up_answers,
        "images": [
            {
                "image_type": row["image_type"],
                "file_path": row["file_path"],
                "original_filename": row["original_filename"],
                "mime_type": row["mime_type"],
            }
            for row in image_rows
        ],
        "assessment_id": assessment_id,
        "results": [
            {
                "disease_code": row["disease_code"],
                "disease_name": row["disease_name"],
                "status": row["result_status"],
                "score": row["score"],
                "evidence": _decode_json(
                    row["evidence_json"],
                    [],
                ),
                "explanation": row["explanation"],
                "display_rank": row["display_rank"],
            }
            for row in result_rows
        ],
        "predictions": [
            {
                "model_type": row["model_type"],
                "predicted_class": row["predicted_class"],
                "confidence": row["confidence"],
                "probabilities": _decode_json(
                    row["probabilities_json"],
                    {},
                ),
                "model_version": row["model_version"],
                "status": row["prediction_status"],
            }
            for row in prediction_rows
        ],
    }


# ============================================================
# FOLLOW-UP COMPLETION VALIDATION
# ============================================================

def _get_required_follow_up_codes(
    connection,
    priorities: Dict[str, str],
):
    """
    Retrieve required questions matching each disease's assigned
    priority. Shared symptom codes are counted only once.
    """

    required_codes = set()

    for disease_code, priority in priorities.items():
        prefix = DISEASE_PREFIXES.get(disease_code)

        if not prefix:
            raise DiseaseEvaluationError(
                f"Unsupported disease code: {disease_code}"
            )

        if not isinstance(priority, str):
            raise DiseaseEvaluationError(
                f"Invalid priority for {disease_code}."
            )

        priority = priority.lower()

        if priority not in VALID_PRIORITIES:
            raise DiseaseEvaluationError(
                f"Invalid priority for {disease_code}: {priority}"
            )

        rows = connection.execute(
            """
            SELECT DISTINCT qb.question_code
            FROM question_bank qb
            JOIN disease_question_links dql
                ON dql.question_id = qb.id
            JOIN diseases d
                ON d.id = dql.disease_id
            WHERE d.disease_code = ?
              AND d.is_active = 1
              AND qb.is_active = 1
              AND qb.stage = 'follow_up'
              AND dql.is_active = 1
              AND qb.is_required = 1
              AND LOWER(qb.priority_level) = ?
            """,
            (disease_code, priority),
        ).fetchall()

        for row in rows:
            code = _normalise_code(row["question_code"])

            if not (
                code.startswith(f"char_{prefix}_")
                or code.startswith(f"support_{prefix}_")
            ):
                continue

            if code in SYMPTOM_COLUMNS:
                required_codes.add(code)

    return required_codes


def _validate_follow_up_completion(
    connection,
    assessment_id: int,
    priorities: Dict[str, str],
):
    """
    Ensure every required question for the assigned priorities
    has an answer. 'Not sure' is a valid submitted answer.
    """

    answer_row = connection.execute(
        """
        SELECT *
        FROM assessment_answers
        WHERE assessment_id = ?
        """,
        (assessment_id,),
    ).fetchone()

    if answer_row is None:
        raise DiseaseEvaluationError(
            "No follow-up answers have been saved for this assessment."
        )

    answer_data = dict(answer_row)

    required_codes = _get_required_follow_up_codes(
        connection,
        priorities,
    )

    if not required_codes:
        raise DiseaseEvaluationError(
            "No required follow-up questions were found for the "
            "assigned disease priorities. Check the question bank "
            "and disease-question links."
        )

    missing_codes = []

    for code in required_codes:
        column_name = SYMPTOM_COLUMNS[code]

        answer = _normalise_answer(
            answer_data.get(column_name)
        )

        if answer == "Not asked":
            missing_codes.append(code)

    if missing_codes:
        raise DiseaseEvaluationError(
            "Follow-up assessment is incomplete. Please answer "
            "the remaining required questions: "
            + ", ".join(sorted(missing_codes))
        )

    return answer_data


# ============================================================
# DISEASE EVIDENCE
# ============================================================

def _build_disease_evidence(
    disease_code: str,
    priority: str,
    age_group: Optional[str],
    answers: Dict[str, str],
    age_suitability: Dict[str, set],
    disease_name: str,
):
    """Build characteristic and supporting evidence for one disease."""

    prefix = DISEASE_PREFIXES[disease_code]

    characteristic_answers = {
        code: value
        for code, value in answers.items()
        if code.startswith(f"char_{prefix}_")
    }

    supporting_answers = {
        code: value
        for code, value in answers.items()
        if code.startswith(f"support_{prefix}_")
    }

    positive_chars = [
        code
        for code, value in characteristic_answers.items()
        if _is_yes(value)
    ]

    asked_supporting_answers = {
        code: value
        for code, value in supporting_answers.items()
        if _is_answered(value)
    }

    positive_support = [
        code
        for code, value in asked_supporting_answers.items()
        if _is_yes(value)
    ]

    # Supporting evidence is positive if at least ONE supporting
    # question is Yes. Both supporting questions need not be Yes.
    # No and Not sure are not positive supporting evidence.
    support_combination = bool(positive_support)

    within_age = (
        age_group in age_suitability.get(disease_code, set())
    )

    return {
        "disease_code": disease_code,
        "disease_name": disease_name,
        "priority": priority,
        "characteristic_yes_count": len(positive_chars),
        "characteristic_question_count": len(
            characteristic_answers
        ),
        "positive_characteristic_questions": positive_chars,
        "supporting_yes_count": len(positive_support),
        "supporting_question_count": len(
            asked_supporting_answers
        ),
        "positive_supporting_questions": positive_support,
        "supporting_combination_met": support_combination,
        "age_suitable": within_age,
    }


# ============================================================
# CANDIDATE COMPARISON
# ============================================================

def _compare_candidates(a, b):
    """
    Compare two disease candidates.

    Return:
        'a'   candidate a wins
        'b'   candidate b wins
        None  evidence does not resolve the conflict
    """

    disease_a = a["disease_code"]
    disease_b = b["disease_code"]

    priority_a = a["priority"]
    priority_b = b["priority"]

    # Highest CNN-supported disease beats Low.
    if (
        priority_a == "highest"
        and disease_a in CNN_SUPPORTED_DISEASES
        and priority_b == "low"
    ):
        return "a"

    if (
        priority_b == "highest"
        and disease_b in CNN_SUPPORTED_DISEASES
        and priority_a == "low"
    ):
        return "b"

    # Highest CNN-supported disease beats High when the competing
    # disease is also CNN-supported.
    if (
        priority_a == "highest"
        and disease_a in CNN_SUPPORTED_DISEASES
        and priority_b == "high"
        and disease_b in CNN_SUPPORTED_DISEASES
    ):
        return "a"

    if (
        priority_b == "highest"
        and disease_b in CNN_SUPPORTED_DISEASES
        and priority_a == "high"
        and disease_a in CNN_SUPPORTED_DISEASES
    ):
        return "b"

    # Highest CNN-supported disease versus High Gumboro/Fowl Cholera:
    # compare the number of positive characteristic signs.
    # Two Yes signs beat one Yes sign. Other combinations are unresolved.
    if (
        priority_a == "highest"
        and disease_a in CNN_SUPPORTED_DISEASES
        and priority_b == "high"
        and disease_b in NON_CNN_DISEASES
    ):
        count_a = a["characteristic_yes_count"]
        count_b = b["characteristic_yes_count"]

        if count_a == 2 and count_b == 1:
            return "a"

        if count_a == 1 and count_b == 2:
            return "b"

        return None

    if (
        priority_b == "highest"
        and disease_b in CNN_SUPPORTED_DISEASES
        and priority_a == "high"
        and disease_a in NON_CNN_DISEASES
    ):
        count_a = a["characteristic_yes_count"]
        count_b = b["characteristic_yes_count"]

        if count_b == 2 and count_a == 1:
            return "b"

        if count_b == 1 and count_a == 2:
            return "a"

        return None

    # High priority beats Low priority.
    if priority_a == "high" and priority_b == "low":
        return "a"

    if priority_b == "high" and priority_a == "low":
        return "b"

    # When priority does not resolve the conflict, compare
    # characteristic-sign evidence.
    count_a = a["characteristic_yes_count"]
    count_b = b["characteristic_yes_count"]

    if count_a != count_b:
        return "a" if count_a > count_b else "b"

    # Supporting evidence breaks a tie in characteristic evidence.
    if (
        a["supporting_combination_met"]
        != b["supporting_combination_met"]
    ):
        return (
            "a"
            if a["supporting_combination_met"]
            else "b"
        )

    # Do not use age again as a tie-breaker. Age has already
    # contributed to the assigned priority.
    return None


def _select_final_winner(candidates):
    """
    Select a single candidate only if it defeats every other
    candidate under the agreed pairwise comparison rules.

    If there is a tie or unresolved conflict, return None.
    """

    if not candidates:
        return None

    if len(candidates) == 1:
        return candidates[0]

    winners = []

    for candidate in candidates:
        defeats_all = True

        for opponent in candidates:
            if opponent is candidate:
                continue

            if _compare_candidates(
                candidate,
                opponent,
            ) != "a":
                defeats_all = False
                break

        if defeats_all:
            winners.append(candidate)

    if len(winners) == 1:
        return winners[0]

    return None


# ============================================================
# FINAL FOLLOW-UP EVALUATION
# ============================================================

def finalize_follow_up_assessment(
    assessment_id: int,
    user_id: int,
    db_path=None,
):
    """
    Evaluate follow-up answers and save one final outcome.

    All finalization reads and writes are performed in one
    BEGIN IMMEDIATE transaction.

    Rules:
    - At least one characteristic sign is required for a candidate.
    - Supporting evidence strengthens a candidate but cannot replace
      the characteristic-sign requirement.
    - At least one supporting Yes counts as positive support.
    - Highest priority is only valid for CNN-supported diseases.
    - Highest CNN versus High Gumboro/Fowl Cholera is resolved using
      the agreed two-characteristic-sign versus one-sign comparison.
    - Unresolved conflicts produce Inconclusive.
    """

    from services.assessment_workflow_service import (
        get_assessment_disease_priorities,
        AGE_SUITABILITY,
    )

    # The priority service uses the preliminary assessment results.
    # Retrieve the mapping, then acquire a write reservation and
    # revalidate the assessment before saving anything.
    priorities = get_assessment_disease_priorities(
        assessment_id,
        user_id,
        db_path=db_path,
    )

    if not isinstance(priorities, dict) or not priorities:
        raise DiseaseEvaluationError(
            "No preliminary disease priorities were found. "
            "Evaluate the preliminary assessment first."
        )

    normalized_priorities = {}

    for disease_code, priority in priorities.items():
        if disease_code not in DISEASE_PREFIXES:
            raise DiseaseEvaluationError(
                f"Unsupported disease code: {disease_code}"
            )

        if not isinstance(priority, str):
            raise DiseaseEvaluationError(
                f"Invalid priority for {disease_code}."
            )

        priority = priority.lower()

        if priority not in VALID_PRIORITIES:
            raise DiseaseEvaluationError(
                f"Invalid priority for {disease_code}: {priority}"
            )

        if (
            disease_code in NON_CNN_DISEASES
            and priority == "highest"
        ):
            raise DiseaseEvaluationError(
                f"{disease_code} cannot receive Highest priority "
                "because it is not a droppings CNN class."
            )

        normalized_priorities[disease_code] = priority

    # --------------------------------------------------------
    # One transaction: read, validate, calculate, and save
    # --------------------------------------------------------

    with get_db_connection(db_path) as connection:
        _begin_immediate(connection)

        assessment_row = _verify_owner(
            connection,
            assessment_id,
            user_id,
        )

        _ensure_not_completed(assessment_row)

        # Confirm that the priority mapping still refers to
        # diseases in this assessment's preliminary candidate set.
        preliminary_rows = connection.execute(
            """
            SELECT DISTINCT d.disease_code
            FROM assessment_results ar
            JOIN diseases d ON d.id = ar.disease_id
            WHERE ar.assessment_id = ?
              AND ar.result_status IN ('possible', 'suspected')
            """,
            (assessment_id,),
        ).fetchall()

        preliminary_codes = {
            row["disease_code"]
            for row in preliminary_rows
        }

        if not preliminary_codes:
            raise DiseaseEvaluationError(
                "No preliminary disease candidates were found. "
                "Evaluate the preliminary assessment first."
            )

        if set(normalized_priorities) != preliminary_codes:
            raise DiseaseEvaluationError(
                "The preliminary disease candidates have changed "
                "since their priorities were calculated. Please "
                "retrieve the priorities and follow-up questions again."
            )

        # Load assessment age and disease catalogue within
        # the same transaction.
        assessment_data = connection.execute(
            """
            SELECT
                bird_age_group,
                assessment_status
            FROM disease_assessments
            WHERE id = ?
            """,
            (assessment_id,),
        ).fetchone()

        age_group = assessment_data["bird_age_group"]

        disease_rows = connection.execute(
            """
            SELECT id, disease_code, disease_name
            FROM diseases
            WHERE is_active = 1
            """
        ).fetchall()

        disease_catalogue = {
            row["disease_code"]: dict(row)
            for row in disease_rows
        }

        missing_diseases = (
            set(normalized_priorities) - set(disease_catalogue)
        )

        if missing_diseases:
            raise DiseaseEvaluationError(
                "One or more candidate diseases are no longer active: "
                + ", ".join(sorted(missing_diseases))
            )

        # Validate every required follow-up question for the
        # exact priorities assigned to this assessment.
        answer_data = _validate_follow_up_completion(
            connection,
            assessment_id,
            normalized_priorities,
        )

        # Convert stored symptom columns into normalized answers.
        answers = {
            question_code: _normalise_answer(
                answer_data.get(column_name)
            )
            for question_code, column_name in SYMPTOM_COLUMNS.items()
        }

        # ----------------------------------------------------
        # Build evidence for each candidate disease
        # ----------------------------------------------------

        disease_evidence = {}
        candidates = []

        for disease_code, priority in normalized_priorities.items():
            disease = disease_catalogue[disease_code]

            item = _build_disease_evidence(
                disease_code=disease_code,
                priority=priority,
                age_group=age_group,
                answers=answers,
                age_suitability=AGE_SUITABILITY,
                disease_name=disease["disease_name"],
            )

            disease_evidence[disease_code] = item

            # A disease requires at least one positive
            # characteristic sign to become a candidate.
            if item["characteristic_yes_count"] >= 1:
                candidates.append(item)

        # ----------------------------------------------------
        # Select one final winner, if the evidence resolves it
        # ----------------------------------------------------

        winner = _select_final_winner(candidates)

        final_disease = (
            winner["disease_code"]
            if winner
            else "Inconclusive"
        )

        if winner:
            conclusion = (
                f"Suspicious for {winner['disease_name']}. "
                "Veterinary examination is recommended."
            )

        elif candidates:
            conclusion = (
                "Inconclusive: the reported characteristic signs "
                "did not distinguish one disease clearly."
            )

        else:
            conclusion = (
                "Inconclusive: no characteristic sign was reported "
                "to support a specific disease."
            )

        # ----------------------------------------------------
        # Save the final outcome in this same transaction
        # ----------------------------------------------------

        _ensure_answer_row(
            connection,
            assessment_id,
        )

        connection.execute(
            """
            UPDATE assessment_answers
            SET final_disease = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE assessment_id = ?
            """,
            (
                final_disease,
                assessment_id,
            ),
        )

        # Preliminary results are replaced with final outcomes.
        connection.execute(
            """
            DELETE FROM assessment_results
            WHERE assessment_id = ?
            """,
            (assessment_id,),
        )

        candidate_codes = {
            item["disease_code"]
            for item in candidates
        }

        ordered_evidence = sorted(
            disease_evidence.values(),
            key=lambda item: (
                disease_catalogue[item["disease_code"]].get(
                    "id",
                    0,
                )
            ),
        )

        for rank, item in enumerate(ordered_evidence, start=1):
            disease = disease_catalogue[item["disease_code"]]

            if (
                winner
                and winner["disease_code"] == item["disease_code"]
            ):
                status = "suspected"

                explanation = (
                    "Characteristic sign(s) were reported and this "
                    "disease was selected by the current assessment "
                    "rules. This is a suspicious finding, not a "
                    "confirmed diagnosis."
                )

            elif item["disease_code"] in candidate_codes:
                status = "inconclusive"

                explanation = (
                    "This disease was among the competing candidates, "
                    "but the available evidence did not distinguish "
                    "it as the single suspicious disease."
                )

            else:
                status = "not_assessed"

                explanation = (
                    "No characteristic sign was reported for this "
                    "disease in the follow-up answers."
                )

            connection.execute(
                """
                INSERT INTO assessment_results (
                    assessment_id,
                    disease_id,
                    result_status,
                    score,
                    evidence_json,
                    explanation,
                    display_rank
                )
                VALUES (?, ?, ?, NULL, ?, ?, ?)
                """,
                (
                    assessment_id,
                    disease["id"],
                    status,
                    json.dumps(
                        item,
                        ensure_ascii=False,
                        allow_nan=False,
                    ),
                    explanation,
                    rank,
                ),
            )

        connection.execute(
            """
            UPDATE disease_assessments
            SET assessment_status = 'completed',
                overall_conclusion = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND assessment_status != 'completed'
            """,
            (
                conclusion,
                assessment_id,
            ),
        )

    # The connection context commits only after all finalization
    # writes succeed. An exception rolls back the transaction.
    return {
        "assessment_id": assessment_id,
        "outcome": (
            "suspicious" if winner else "inconclusive"
        ),
        "suspicious_disease": winner,
        "final_disease": final_disease,
        "candidates": candidates,
        "disease_evidence": disease_evidence,
        "priorities": normalized_priorities,
        "age_group": age_group,
        "conclusion": conclusion,
        "notice": (
            "LayerCare provides preliminary decision support, not "
            "a veterinary diagnosis. Seek veterinary examination "
            "and laboratory confirmation."
        ),
    }
