"""
LayerCare Disease Assessment – Rule Engine
Nested priority scoring with covered flags.
Droppings confidence is used only inside Group 1.
Extra +2 accuracy bonus when droppings model contributes.
No 0.55/0.45 weighting.
"""

from typing import Dict, List, Any

MAX_NCD = 40
MAX_GUMBORO = 32

def score_assessment(answers: Dict[str, Any]) -> Dict[str, Any]:
    """
    Calculate NCD and Gumboro scores from questionnaire answers.
    """

    ncd = 0
    gumboro = 0

    # ----------------------------------------------------------
    # Extract answers
    # ----------------------------------------------------------
    age = answers.get("age", "unknown")
    spread = answers.get("spread", "unknown")
    droppings_whitish = answers.get("droppings_whitish", "unknown")
    first = answers.get("first_symptom", "unknown")
    signs: List[str] = answers.get("signs", []) or []
    mortality = answers.get("mortality", "unknown")
    vaccination = answers.get("vaccination", "unknown")
    resp = answers.get("resp_progress", "unknown")
    neuro = answers.get("neuro_progress", "unknown")
    exposure = answers.get("exposure", "unknown")

    ncd_droppings = float(answers.get("ncd_droppings_confidence", 0) or 0)
    other_conf = float(answers.get("other_confidence", 0) or 0)
    feather = answers.get("feather_result", "")

    has_respiratory = "respiratory" in signs
    has_neurological = "neurological" in signs
    has_facial = "facial_swelling" in signs
    has_weakness = "weakness" in signs
    has_whitish = droppings_whitish in ("yes", "somewhat")
    has_ncd_droppings = ncd_droppings > 70
    age_3_6 = age == "3-6 weeks"

    # Covered flags – no symptom graded more than once
    covered_respiratory = False
    covered_neurological = False
    covered_facial = False
    covered_weakness = False
    covered_whitish = False
    covered_ncd_droppings = False
    covered_age_3_6 = False

    # ----------------------------------------------------------
    # BASE SCORES (never part of combinations)
    # ----------------------------------------------------------

    # Q1 – Age
    if age == "3-6 weeks":
        gumboro += 3
    elif age == "<3 weeks":
        gumboro += 1
    elif age == "6-12 weeks":
        gumboro += 1

    # Q2 – Spread
    if spread == "several_birds_suddenly":
        ncd += 2
        gumboro += 2
    elif spread == "few_gradually":
        ncd += 1
        gumboro += 1

    # Q3 – Whitish watery droppings
    if droppings_whitish == "yes":
        gumboro += 3
    elif droppings_whitish == "somewhat":
        gumboro += 1

    # Q4 – First symptom
    if first == "weakness":
        ncd += 1
        gumboro += 3
    elif first == "diarrhea":
        gumboro += 3
    elif first == "respiratory":
        ncd += 3
    elif first == "neurological":
        ncd += 4
    elif first == "reduced_feeding":
        ncd += 1
        gumboro += 1
    elif first == "multiple":
        ncd += 1
        gumboro += 1

    # Q6 – Mortality
    if mortality == "sudden_daily_deaths":
        ncd += 3
        gumboro += 1
    elif mortality == "gradual_increase":
        ncd += 1
        gumboro += 1

    # Q7 – Vaccination
    if vaccination == "ncd_only":
        ncd -= 1
        gumboro += 1
    elif vaccination == "gumboro_only":
        ncd += 1
        gumboro -= 1
    elif vaccination == "none":
        ncd += 1
        gumboro += 1

    # Q8 – Respiratory progression
    if resp == "from_beginning":
        ncd += 2
    elif resp == "appeared_later":
        gumboro += 2
    elif resp == "none":
        gumboro += 1

    # Q9 – Neurological progression
    if neuro == "head_twisting_paralysis":
        ncd += 4
    elif neuro == "mild_uncoordination":
        ncd += 1
        gumboro += 1

    # Q10 – Exposure
    if exposure in ("new_birds_introduced", "shared_equipment_visitors"):
        ncd += 1
        gumboro += 1

    # ----------------------------------------------------------
    # NESTED COMBINATION RULES
    # ----------------------------------------------------------

    # GROUP 1 – Droppings + Respiratory + Neurological
    # (droppings confidence is evaluated ONLY here)
    if has_ncd_droppings and has_respiratory and has_neurological:
        ncd += 8
        ncd += 2          # accuracy bonus for droppings model
        covered_ncd_droppings = True
        covered_respiratory = True
        covered_neurological = True
    else:
        # Double 1a
        if has_ncd_droppings and has_respiratory:
            ncd += 3
            ncd += 2      # accuracy bonus
            covered_ncd_droppings = True
            covered_respiratory = True
        else:
            if has_respiratory and not covered_respiratory:
                ncd += 2
                covered_respiratory = True

        # Double 1b
        if has_ncd_droppings and has_neurological:
            ncd += 4
            ncd += 2      # accuracy bonus
            covered_ncd_droppings = True
            covered_neurological = True
        else:
            if has_neurological and not covered_neurological:
                ncd += 4
                covered_neurological = True

    # GROUP 2 – Respiratory + Neurological + Facial
    if (has_respiratory and has_neurological and has_facial
            and not covered_respiratory and not covered_neurological):
        ncd += 9
        covered_respiratory = True
        covered_neurological = True
        covered_facial = True
    else:
        if has_respiratory and has_facial and not covered_respiratory:
            ncd += 4
            covered_respiratory = True
            covered_facial = True
        else:
            if has_respiratory and not covered_respiratory:
                ncd += 2
                covered_respiratory = True
            if has_facial and not covered_facial:
                ncd += 3
                covered_facial = True

    # GROUP 3 – Weakness + Whitish + Age 3-6 weeks
    if has_weakness and has_whitish and age_3_6:
        gumboro += 7
        covered_weakness = True
        covered_whitish = True
        covered_age_3_6 = True
    else:
        # Double 3a
        if has_weakness and has_whitish:
            gumboro += 3
            covered_weakness = True
            covered_whitish = True
        else:
            if has_weakness and not covered_weakness:
                ncd += 1
                gumboro += 1
                covered_weakness = True

        # Double 3b
        if has_weakness and age_3_6 and not covered_weakness:
            gumboro += 2
            covered_weakness = True
            covered_age_3_6 = True
        else:
            if has_weakness and not covered_weakness:
                ncd += 1
                gumboro += 1
                covered_weakness = True

    # ----------------------------------------------------------
    # REMAINING INDIVIDUAL SYMPTOMS
    # ----------------------------------------------------------
    if "fluffed_feathers" in signs:
        gumboro += 1

    if "watery_diarrhea" in signs:
        ncd += 1
        gumboro += 2

    if "increasing_deaths" in signs:
        ncd += 2
        gumboro += 1

    if "uneven_size" in signs:
        gumboro += 2

    # ----------------------------------------------------------
    # Safety
    # ----------------------------------------------------------
    ncd = max(0, ncd)
    gumboro = max(0, gumboro)

        # Final scores (no 0.55/0.45 weighting)
    final_ncd = float(ncd)
    final_gumboro = float(gumboro)

    # Convert to percentages
    ncd_percent = min(100, round((final_ncd / MAX_NCD) * 100))
    gumboro_percent = min(100, round((final_gumboro / MAX_GUMBORO) * 100))

    # Simple confidence
    confidence = 75
    if feather == "unhealthy":
        confidence += 2

    conclusion = _build_conclusion(ncd_percent, gumboro_percent, ncd_droppings, other_conf)

    return {
        "ncd_score": round(final_ncd, 1),
        "gumboro_score": round(final_gumboro, 1),
        "ncd_percent": ncd_percent,
        "gumboro_percent": gumboro_percent,
        "raw_ncd": ncd,
        "raw_gumboro": gumboro,
        "confidence": confidence,
        "conclusion": conclusion,
        "disclaimer": (
            "This is a decision-support tool only. "
            "It is not a veterinary diagnosis. "
            "If birds are dying rapidly or showing severe symptoms, "
            "contact a qualified veterinarian immediately."
        ),
    }

def _build_conclusion(ncd_percent: float, gumboro_percent: float, ncd_drop: float, other_drop: float) -> str:
    lines = []

    if ncd_drop > 80:
        lines.append("Possible Newcastle pattern detected in droppings image.")
    if other_drop > 70:
        lines.append("Droppings pattern does not strongly match Newcastle.")

    if ncd_percent >= 60 and ncd_percent > gumboro_percent + 10:
        lines.append(
            f"The assessment points more strongly toward Newcastle Disease "
            f"({ncd_percent}%)."
        )
    elif gumboro_percent >= 60 and gumboro_percent > ncd_percent + 10:
        lines.append(
            f"The assessment points more strongly toward Gumboro Disease "
            f"({gumboro_percent}%)."
        )
    elif ncd_percent >= 40 or gumboro_percent >= 40:
        lines.append(
            f"Both Newcastle ({ncd_percent}%) and Gumboro ({gumboro_percent}%) "
            "remain possible. Further observation or laboratory testing is advised."
        )
    else:
        lines.append(
            "Current answers do not strongly indicate Newcastle or Gumboro. "
            "Continue monitoring and consult a veterinarian if the situation worsens."
        )

    return " ".join(lines)

# ----------------------------------------------------------
# Quick self-test
# ----------------------------------------------------------
if __name__ == "__main__":
    sample = {
        "age": "3-6 weeks",
        "spread": "several_birds_suddenly",
        "droppings_whitish": "yes",
        "first_symptom": "weakness",
        "signs": ["weakness", "watery_diarrhea", "fluffed_feathers", "respiratory"],
        "mortality": "sudden_daily_deaths",
        "vaccination": "none",
        "resp_progress": "none",
        "neuro_progress": "none",
        "exposure": "new_birds_introduced",
        "ncd_droppings_confidence": 0,
    }
    result = score_assessment(sample)
    from pprint import pprint
    pprint(result)