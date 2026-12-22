"""Rule-based follow-up screening for LayerCare.

The combinations below are provisional candidate screening rules, not
validated veterinary diagnostic criteria. Gumboro combinations are
intentionally not enabled pending veterinary review.
"""
import json
from typing import Dict, List, Any

from database import get_db_connection
from services.question_service import (
    get_assessment_answers,
    get_follow_up_questions,
)


# Each group is AND; the disease rule is OR across groups.
# For entries beginning with "any:", at least one listed sign plus the
# remaining required signs must be Yes.
SUSPICION_RULES = {
    "newcastle_disease": [
        {"code": "NCD-A", "all": ["droppings_green"], "any": [
            "ncd_twisted_neck", "ncd_circling", "ncd_tremors", "ncd_paralysis"
        ]},
        {"code": "NCD-B", "all": ["breathing_difficulty"], "any": [
            "ncd_twisted_neck", "ncd_circling", "ncd_tremors", "ncd_paralysis"
        ]},
        {"code": "NCD-C", "all": ["sudden_deaths"], "any": [
            "ncd_twisted_neck", "ncd_circling", "ncd_tremors", "ncd_paralysis"
        ]},
        {"code": "NCD-D", "all": ["egg_production_reduced"], "any": [
            "ncd_twisted_neck", "ncd_circling", "ncd_tremors", "ncd_paralysis"
        ]},
    ],
    "salmonellosis": [
        {"code": "SAL-A", "all": ["joints_swollen", "feed_appetite_reduced"]},
        {"code": "SAL-B", "all": ["chicks_sleepy", "feed_appetite_reduced"]},
        {"code": "SAL-C", "all": ["pullorum_pasty_vent", "chicks_sleepy"]},
    ],
    "fowl_cholera": [
        {"code": "FC-A", "all": ["sudden_deaths", "breathing_difficulty"]},
        {"code": "FC-B", "all": ["wattles_swollen_dark", "breathing_difficulty"]},
        {"code": "FC-C", "all": ["joints_swollen", "walking_difficulty"]},
        {"code": "FC-D", "all": ["wattles_swollen_dark", "sudden_deaths"]},
    ],
    "coccidiosis": [
        {"code": "COC-A", "all": ["droppings_blood", "comb_pale"]},
        {"code": "COC-B", "all": ["poor_growth_weight_loss", "feed_appetite_reduced"]},
        {"code": "COC-C", "all": ["droppings_watery_mucus", "flock_dull_clustered"]},
        {"code": "COC-D", "all": ["comb_pale", "flock_dull_clustered"]},
    ],
}

DISEASE_NAMES = {
    "newcastle_disease": "Newcastle Disease",
    "gumboro": "Gumboro (Infectious Bursal Disease)",
    "salmonellosis": "Salmonellosis",
    "fowl_cholera": "Fowl Cholera",
    "coccidiosis": "Coccidiosis",
}


class FollowUpEvaluationError(ValueError):
    pass


def evaluate_follow_up(assessment_id: int, user_id: int, db_path=None) -> Dict[str, Any]:
    if isinstance(assessment_id, bool) or not isinstance(assessment_id, int) or assessment_id < 1:
        raise FollowUpEvaluationError("assessment_id must be a positive integer.")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        raise FollowUpEvaluationError("user_id must be a positive integer.")

    with get_db_connection(db_path) as connection:
        owner = connection.execute(
            "SELECT id FROM disease_assessments WHERE id = ? AND user_id = ?",
            (assessment_id, user_id),
        ).fetchone()
    if owner is None:
        raise FollowUpEvaluationError("Assessment was not found for this user.")

    answer_rows = get_assessment_answers(assessment_id, db_path=db_path)
    answers = {row["question_code"]: row["answer"] for row in answer_rows}
    with get_db_connection(db_path) as connection:
        result_rows = connection.execute(
            """SELECT d.disease_code, ar.evidence_json
               FROM assessment_results ar
               JOIN diseases d ON d.id = ar.disease_id
               WHERE ar.assessment_id = ?""",
            (assessment_id,),
        ).fetchall()
    candidate_codes = [row["disease_code"] for row in result_rows]
    priorities = {}
    for row in result_rows:
        try:
            evidence = json.loads(row["evidence_json"] or "[]")
        except (TypeError, json.JSONDecodeError):
            evidence = []
        priority_item = next(
            (entry for entry in evidence
             if entry.get("source") == "preliminary_priority"),
            None,
        )
        if priority_item:
            priorities[row["disease_code"]] = priority_item.get("priority", "high")

    displayed_questions = get_follow_up_questions(
        candidate_codes,
        disease_priorities=priorities,
        db_path=db_path,
    )
    required_codes = {
        question["question_code"]
        for question in displayed_questions
        if question["is_required"]
    }
    priority_by_disease = priorities
    missing_codes = sorted(required_codes - set(answers))
    if missing_codes:
        raise FollowUpEvaluationError(
            "Answer every displayed follow-up question before evaluating. "
            "Missing: " + ", ".join(missing_codes)
        )
    yes_codes = {code for code, answer in answers.items() if answer == "yes"}

    results = []
    for disease_code, disease_name in DISEASE_NAMES.items():
        if disease_code == "gumboro":
            results.append({
                "disease_code": disease_code,
                "disease_name": disease_name,
                "priority": priority_by_disease.get(disease_code, "high"),
                "status": "rules_pending_veterinary_review",
                "suspicious": None,
                "matched_combinations": [],
                "message": (
                    "Gumboro symptom combinations have not been enabled. "
                    "The doctor's signs are recorded, but their combinations "
                    "need veterinary review before they can trigger suspicion."
                ),
            })
            continue

        matched = []
        for group in SUSPICION_RULES[disease_code]:
            required = set(group.get("all", []))
            any_codes = group.get("any", [])
            all_required_yes = required.issubset(yes_codes)
            any_required_yes = (not any_codes) or bool(set(any_codes) & yes_codes)
            if all_required_yes and any_required_yes:
                matched.append(group["code"])

        results.append({
            "disease_code": disease_code,
            "disease_name": disease_name,
            "priority": priority_by_disease.get(disease_code, "high"),
            "status": "suspicious" if matched else "not_currently_supported",
            "suspicious": bool(matched),
            "matched_combinations": matched,
            "message": (
                "At least one provisional symptom combination was satisfied."
                if matched else
                "The recorded answers do not currently satisfy a provisional symptom combination."
            ),
        })

    return {
        "assessment_id": assessment_id,
        "answers_recorded": len(answers),
        "results": results,
        "rules_status": "provisional_pending_veterinary_review",
        "interpretation": (
            "These are preliminary screening flags, not confirmed diagnoses. "
            "A No or Not sure answer does not establish that a disease is absent."
        ),
    }
