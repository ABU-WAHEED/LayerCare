
"""
LayerCare question-bank service.

Responsibilities:
- Seed general preliminary questions into the database.
- Retrieve preliminary questions and their answer options.
- Select follow-up questions linked to currently plausible diseases.
- Save preliminary information to disease_assessments.
- Save follow-up answers to the wide assessment_answers table.
- Save and retrieve the final suspected disease.
- Manage reusable questions and disease-question links.

Clinical note:
Question-to-disease links and follow-up question sets are provisional
administrative metadata. They should be reviewed by a poultry veterinarian
before being used in a live diagnostic assessment.
"""

import json
from typing import Any, Dict, Iterable, List, Optional

from database import get_db_connection


# ============================================================
# PRELIMINARY QUESTIONS
# ============================================================

PRELIMINARY_QUESTIONS = [
    {
        "code": "bird_age_group",
        "text": "How old are the chickens showing signs of illness?",
        "answer_type": "single_choice",
        "stage": "preliminary",
        "help_text": (
            "If your flock contains different age groups, assess each "
            "age group separately."
        ),
        "required": True,
        "order": 10,
        "options": [
            ("1_to_2_weeks", "1–2 weeks", 10),
            ("3_to_6_weeks", "3–6 weeks", 20),
            ("7_to_8_weeks", "7–8 weeks", 30),
            ("9_to_14_weeks", "9–14 weeks", 40),
            ("15_to_20_weeks", "15–20 weeks", 50),
            ("above_20_weeks", "Above 20 weeks", 60),
            ("unknown", "Not sure", 70),
        ],
    },
    {
        "code": "vaccination_status",
        "text": "Have the chickens received any vaccinations?",
        "answer_type": "single_choice",
        "stage": "preliminary",
        "help_text": "Choose the option that best describes their vaccination history.",
        "required": True,
        "order": 20,
        "options": [
            ("fully_vaccinated", "Yes, fully vaccinated", 10),
            ("partially_vaccinated", "Yes, partially vaccinated", 20),
            ("not_vaccinated", "No vaccination", 30),
            ("unknown", "I don't know", 40),
        ],
    },
    {
        "code": "vaccines_received",
        "text": "Which vaccines have the chickens received?",
        "answer_type": "multiple_choice",
        "stage": "preliminary",
        "help_text": (
            "Select all that apply. If you do not know, select "
            "‘I don't know’."
        ),
        "required": False,
        "order": 30,
        "options": [
            ("newcastle", "Newcastle Disease vaccine", 10),
            ("gumboro", "Gumboro vaccine", 20),
            ("salmonellosis", "Salmonellosis vaccine", 30),
            ("fowl_cholera", "Fowl Cholera vaccine", 40),
            ("coccidiosis", "Coccidiosis vaccine", 50),
            ("other", "Other vaccine", 60),
            ("unknown", "I don't know", 70),
        ],
    },
    {
        "code": "last_vaccination_date",
        "text": "When did they receive their most recent vaccination?",
        "answer_type": "text",
        "stage": "preliminary",
        "help_text": (
            "Enter the date if known. Leave blank if the chickens have "
            "not been vaccinated or you do not know the date."
        ),
        "required": False,
        "order": 40,
        "options": [],
    },
]


PRELIMINARY_CODES = {
    item["code"] for item in PRELIMINARY_QUESTIONS
}


# Map the farmer-facing vaccine option values to the disease codes
# stored in disease_assessments.vaccination_history.
DISEASE_VACCINE_CODES = {
    "newcastle": "newcastle_disease",
    "newcastle_disease": "newcastle_disease",
    "gumboro": "gumboro",
    "salmonellosis": "salmonellosis",
    "fowl_cholera": "fowl_cholera",
    "coccidiosis": "coccidiosis",
}


# ============================================================
# FOLLOW-UP QUESTION DEFINITIONS
# ============================================================

FOLLOW_UP_QUESTION_SETS = {
    "newcastle_disease": {
        "highest": [
            (
                "char_ncd_neck_twist",
                "Have you noticed chickens twisting their necks or holding "
                "their heads in an unusual position?",
            ),
            (
                "char_ncd_paralysis",
                "Have you noticed paralysis or inability to use the wings "
                "or legs?",
            ),
            (
                "support_ncd_breathing",
                "Are the chickens coughing, gasping or having difficulty "
                "breathing?",
            ),
            (
                "support_ncd_green_droppings",
                "Have you noticed greenish droppings?",
            ),
        ],
        "high": [
            (
                "char_ncd_neck_twist",
                "Have you noticed chickens twisting their necks or holding "
                "their heads in an unusual position?",
            ),
            (
                "char_ncd_paralysis",
                "Have you noticed paralysis or inability to use the wings "
                "or legs?",
            ),
        ],
        "low": [
            (
                "char_ncd_neck_twist",
                "Have you noticed chickens twisting their necks or holding "
                "their heads in an unusual position?",
            ),
        ],
    },
    "salmonellosis": {
        "highest": [
            (
                "char_salmonella_white_diarrhoea",
                "Have you noticed white, chalky diarrhoea in the chickens?",
            ),
            (
                "char_salmonella_huddling",
                "Have sick chicks been huddling together under a heat source?",
            ),
            (
                "support_salmonella_appetite",
                "Have the chickens been eating less than usual?",
            ),
            (
                "support_salmonella_joints",
                "Have you noticed swollen joints or difficulty walking?",
            ),
        ],
        "high": [
            (
                "char_salmonella_white_diarrhoea",
                "Have you noticed white, chalky diarrhoea in the chickens?",
            ),
            (
                "char_salmonella_huddling",
                "Have sick chicks been huddling together under a heat source?",
            ),
        ],
        "low": [
            (
                "char_salmonella_white_diarrhoea",
                "Have you noticed white, chalky diarrhoea in the chickens?",
            ),
        ],
    },
    "gumboro": {
        "high": [
            (
                "char_gumboro_vent_pecking",
                "Have you noticed chickens pecking at their own vents?",
            ),
            (
                "char_gumboro_white_watery_droppings",
                "Have you noticed whitish, watery droppings?",
            ),
            (
                "support_gumboro_ruffled_feathers",
                "Have you noticed ruffled feathers or unusually inactive chickens?",
            ),
        ],
        "low": [
            (
                "char_gumboro_vent_pecking",
                "Have you noticed chickens pecking at their own vents?",
            ),
            (
                "char_gumboro_white_watery_droppings",
                "Have you noticed whitish, watery droppings?",
            ),
        ],
    },
    "fowl_cholera": {
        "high": [
            (
                "char_cholera_swollen_wattles",
                "Have you noticed swollen, hot or unusually enlarged wattles?",
            ),
            (
                "char_cholera_green_diarrhoea",
                "Have you noticed greenish diarrhoea?",
            ),
            (
                "support_cholera_breathing",
                "Are the chickens having difficulty breathing?",
            ),
        ],
        "low": [
            (
                "char_cholera_swollen_wattles",
                "Have you noticed swollen, hot or unusually enlarged wattles?",
            ),
            (
                "char_cholera_green_diarrhoea",
                "Have you noticed greenish diarrhoea?",
            ),
        ],
    },
    "coccidiosis": {
        "highest": [
            (
                "char_cocci_bloody_droppings",
                "Have you noticed blood in the chickens' droppings?",
            ),
            (
                "char_cocci_pale_comb",
                "Have you noticed pale combs or wattles in affected chickens?",
            ),
            (
                "support_cocci_weakness",
                "Have the chickens become weak, dull or less active?",
            ),
            (
                "support_cocci_growth",
                "Have you noticed poor growth or weight loss?",
            ),
        ],
        "high": [
            (
                "char_cocci_bloody_droppings",
                "Have you noticed blood in the chickens' droppings?",
            ),
            (
                "char_cocci_pale_comb",
                "Have you noticed pale combs or wattles in affected chickens?",
            ),
        ],
        "low": [
            (
                "char_cocci_bloody_droppings",
                "Have you noticed blood in the chickens' droppings?",
            ),
        ],
    },
}


# The database uses one column per symptom in assessment_answers.
#
# These mappings connect the question-bank codes to those columns.
# Multiple priority versions of the same question resolve to the same
# symptom column.
SYMPTOM_COLUMN_MAP = {
    # Newcastle Disease
    "char_ncd_neck_twist": "ncd_neck_twist",
    "char_ncd_paralysis": "ncd_paralysis",
    "support_ncd_breathing": "ncd_breathing",
    "support_ncd_green_droppings": "ncd_green_droppings",

    # Salmonellosis
    "char_salmonella_white_diarrhoea": "salmonella_white_diarrhoea",
    "char_salmonella_huddling": "salmonella_huddling",
    "support_salmonella_appetite": "salmonella_appetite",
    "support_salmonella_joints": "salmonella_joints",

    # Gumboro
    "char_gumboro_vent_pecking": "gumboro_vent_pecking",
    "char_gumboro_white_watery_droppings": "gumboro_white_watery_droppings",
    "support_gumboro_ruffled_feathers": "gumboro_ruffled_feathers",

    # Fowl Cholera
    "char_cholera_swollen_wattles": "cholera_swollen_wattles",
    "char_cholera_green_diarrhoea": "cholera_green_diarrhoea",
    "support_cholera_breathing": "cholera_breathing",

    # Coccidiosis
    "char_cocci_bloody_droppings": "cocci_bloody_droppings",
    "char_cocci_pale_comb": "cocci_pale_comb",
    "support_cocci_weakness": "cocci_weakness",
    "support_cocci_growth": "cocci_growth",
}

# Also accept existing symptom codes that may be returned by older
# assessment workflow implementations.
LEGACY_SYMPTOM_COLUMN_MAP = {
    "ncd_twisted_neck": "ncd_twisted_neck",
    "ncd_circling": "ncd_circling",
    "ncd_tremors": "ncd_tremors",
    "ncd_paralysis": "ncd_paralysis",
    "flock_dull_clustered": "flock_dull_clustered",
    "droppings_green": "droppings_green",
    "droppings_blood": "droppings_blood",
    "droppings_watery_mucus": "droppings_watery_mucus",
    "litter_wet": "litter_wet",
    "pullorum_pasty_vent": "pullorum_pasty_vent",
    "comb_pale": "comb_pale",
    "wattles_swollen_dark": "wattles_swollen_dark",
    "joints_swollen": "joints_swollen",
    "feathers_ruffled": "feathers_ruffled",
    "eyes_watery": "eyes_watery",
    "vent_pecking": "vent_pecking",
    "reduced_appetite": "reduced_appetite",
    "poor_growth": "poor_growth",
    "ncd_breathing": "ncd_breathing",
}


# ============================================================
# QUESTION RETRIEVAL HELPERS
# ============================================================

def _question_to_dict(question_row, option_rows, linked_diseases=None):
    """Convert SQLite rows into a consistent API-friendly structure."""
    question = dict(question_row)
    question["is_required"] = bool(question["is_required"])
    question["is_active"] = bool(question["is_active"])
    question["options"] = [
        {
            "value": option["option_value"],
            "label": option["option_label"],
            "display_order": option["display_order"],
        }
        for option in option_rows
    ]
    question["linked_diseases"] = linked_diseases or []
    return question


def seed_preliminary_questions(db_path=None):
    """
    Insert or update general preliminary question definitions.

    Existing question IDs and historical answer information are preserved.
    """
    with get_db_connection(db_path) as connection:
        connection.execute(
            "UPDATE question_bank SET is_active = 0 WHERE stage = 'preliminary'"
        )

        for item in PRELIMINARY_QUESTIONS:
            connection.execute(
                """
                INSERT INTO question_bank (
                    question_code,
                    question_text,
                    answer_type,
                    stage,
                    help_text,
                    is_required,
                    is_active,
                    display_order
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(question_code) DO UPDATE SET
                    question_text = excluded.question_text,
                    answer_type = excluded.answer_type,
                    stage = excluded.stage,
                    help_text = excluded.help_text,
                    is_required = excluded.is_required,
                    is_active = 1,
                    display_order = excluded.display_order,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    item["code"],
                    item["text"],
                    item["answer_type"],
                    item["stage"],
                    item["help_text"],
                    int(item["required"]),
                    item["order"],
                ),
            )

            question_id = connection.execute(
                """
                SELECT id FROM question_bank
                WHERE question_code = ?
                """,
                (item["code"],),
            ).fetchone()["id"]

            connection.execute(
                """
                UPDATE question_options
                SET is_active = 0
                WHERE question_id = ?
                """,
                (question_id,),
            )

            for option_value, option_label, option_order in item["options"]:
                connection.execute(
                    """
                    INSERT INTO question_options (
                        question_id,
                        option_value,
                        option_label,
                        display_order,
                        is_active
                    )
                    VALUES (?, ?, ?, ?, 1)
                    ON CONFLICT(question_id, option_value) DO UPDATE SET
                        option_label = excluded.option_label,
                        display_order = excluded.display_order,
                        is_active = 1
                    """,
                    (
                        question_id,
                        option_value,
                        option_label,
                        option_order,
                    ),
                )


def _load_questions(connection, where_sql, params=(), include_links=False):
    """Internal helper to load questions and their active options."""
    rows = connection.execute(
        f"""
        SELECT qb.*
        FROM question_bank AS qb
        WHERE {where_sql}
        ORDER BY qb.display_order, qb.id
        """,
        params,
    ).fetchall()

    result = []

    for row in rows:
        options = connection.execute(
            """
            SELECT option_value, option_label, display_order
            FROM question_options
            WHERE question_id = ? AND is_active = 1
            ORDER BY display_order, id
            """,
            (row["id"],),
        ).fetchall()

        linked_diseases = []

        if include_links:
            disease_rows = connection.execute(
                """
                SELECT
                    d.disease_code,
                    d.disease_name,
                    dql.relevance_weight
                FROM disease_question_links AS dql
                JOIN diseases AS d ON d.id = dql.disease_id
                WHERE dql.question_id = ?
                  AND dql.is_active = 1
                  AND d.is_active = 1
                ORDER BY d.disease_name
                """,
                (row["id"],),
            ).fetchall()

            linked_diseases = [dict(disease) for disease in disease_rows]

        result.append(_question_to_dict(row, options, linked_diseases))

    return result


def get_preliminary_questions(db_path=None):
    """Return active general questions for the preliminary assessment stage."""
    with get_db_connection(db_path) as connection:
        return _load_questions(
            connection,
            "qb.stage = 'preliminary' AND qb.is_active = 1",
        )



def get_follow_up_questions(
    candidate_disease_codes: Iterable[str],
    answered_question_codes: Optional[Iterable[str]] = None,
    limit: Optional[int] = None,
    priority_by_disease: Optional[Dict[str, str]] = None,
    db_path=None,
):
    """
    Return follow-up questions eligible for the candidate diseases.

    A priority mapping is mandatory. Each disease receives only the
    question tier matching its assigned priority.

    Shared clinical symptoms are returned once, with all eligible
    disease associations retained.
    """
    candidate_codes = sorted({
        str(code).strip()
        for code in candidate_disease_codes
        if code and str(code).strip()
    })

    if not candidate_codes:
        return []

    if not isinstance(priority_by_disease, dict):
        raise ValueError(
            "priority_by_disease is required when retrieving "
            "follow-up questions."
        )

    valid_priorities = {"highest", "high", "low"}
    normalized_priorities = {}

    for disease_code in candidate_codes:
        priority = priority_by_disease.get(disease_code)

        if not isinstance(priority, str):
            raise ValueError(
                f"Missing priority for candidate disease: {disease_code}"
            )

        priority = priority.strip().lower()

        if priority not in valid_priorities:
            raise ValueError(
                f"Invalid priority '{priority}' for {disease_code}."
            )

        normalized_priorities[disease_code] = priority

    answered_codes = {
        _normalize_follow_up_code(str(code).strip())
        for code in (answered_question_codes or [])
        if code and str(code).strip()
    }

    if limit is not None:
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer.")

    placeholders = ",".join("?" for _ in candidate_codes)

    sql = f"""
        SELECT DISTINCT qb.*
        FROM question_bank AS qb
        JOIN disease_question_links AS dql
            ON dql.question_id = qb.id
        JOIN diseases AS d
            ON d.id = dql.disease_id
        WHERE qb.stage = 'follow_up'
          AND qb.is_active = 1
          AND d.is_active = 1
          AND dql.is_active = 1
          AND d.disease_code IN ({placeholders})
        ORDER BY
            CASE qb.priority_level
                WHEN 'highest' THEN 0
                WHEN 'high' THEN 1
                WHEN 'low' THEN 2
                ELSE 9
            END,
            qb.display_order,
            qb.id
    """

    priority_order = {
        "highest": 0,
        "high": 1,
        "low": 2,
    }

    with get_db_connection(db_path) as connection:
        rows = connection.execute(sql, candidate_codes).fetchall()

        unique_questions = {}

        for row in rows:
            row_priority = str(
                row["priority_level"] or ""
            ).strip().lower()

            base_code = _normalize_follow_up_code(
                row["question_code"]
            )

            if base_code in answered_codes:
                continue

            if row_priority not in valid_priorities:
                continue

            disease_rows = connection.execute(
                f"""
                SELECT
                    d.disease_code,
                    d.disease_name,
                    dql.relevance_weight
                FROM disease_question_links AS dql
                JOIN diseases AS d
                    ON d.id = dql.disease_id
                WHERE dql.question_id = ?
                  AND dql.is_active = 1
                  AND d.is_active = 1
                  AND d.disease_code IN ({placeholders})
                ORDER BY d.disease_name
                """,
                [row["id"], *candidate_codes],
            ).fetchall()

            eligible_links = []

            for disease_row in disease_rows:
                disease = dict(disease_row)
                disease_code = disease["disease_code"]

                assigned_priority = normalized_priorities.get(
                    disease_code
                )

                if assigned_priority != row_priority:
                    continue

                disease["assigned_priority"] = assigned_priority
                eligible_links.append(disease)

            if not eligible_links:
                continue

            options = connection.execute(
                """
                SELECT
                    option_value,
                    option_label,
                    display_order
                FROM question_options
                WHERE question_id = ?
                  AND is_active = 1
                ORDER BY display_order, id
                """,
                (row["id"],),
            ).fetchall()

            question = _question_to_dict(
                row,
                options,
                eligible_links,
            )

            question["base_question_code"] = base_code
            question["selection_priority"] = max(
                float(item["relevance_weight"] or 0)
                for item in eligible_links
            )

            if base_code not in unique_questions:
                unique_questions[base_code] = question
                continue

            existing = unique_questions[base_code]

            known_diseases = {
                item["disease_code"]
                for item in existing["linked_diseases"]
            }

            for disease in eligible_links:
                if disease["disease_code"] not in known_diseases:
                    existing["linked_diseases"].append(disease)
                    known_diseases.add(disease["disease_code"])

            # Keep the most informative question-bank row as the
            # representative wording and metadata for this symptom.
            existing_priority = str(
                existing.get("priority_level") or ""
            ).lower()

            current_key = (
                priority_order.get(row_priority, 9),
                -float(question["selection_priority"] or 0),
                question.get("display_order", 0),
                question.get("id", 0),
            )

            existing_key = (
                priority_order.get(existing_priority, 9),
                -float(existing.get("selection_priority") or 0),
                existing.get("display_order", 0),
                existing.get("id", 0),
            )

            if current_key < existing_key:
                combined_links = existing["linked_diseases"]
                question["linked_diseases"] = combined_links
                unique_questions[base_code] = question

        questions = list(unique_questions.values())

        questions.sort(
            key=lambda question: (
                priority_order.get(
                    str(question.get("priority_level") or "").lower(),
                    9,
                ),
                -float(question.get("selection_priority") or 0),
                question.get("display_order", 0),
                question.get("id", 0),
            )
        )

        if limit is not None:
            questions = questions[:limit]

        return questions
        
# ============================================================
# FOLLOW-UP QUESTION SEEDING
# ============================================================

def seed_follow_up_questions(db_path=None):
    """Create or update the disease-specific priority question bank."""
    with get_db_connection(db_path) as connection:
        connection.execute(
            """
            UPDATE question_bank
            SET is_active = 0
            WHERE stage = 'follow_up'
            """
        )

        connection.execute(
            "UPDATE disease_question_links SET is_active = 0"
        )

        for disease_code, priority_sets in FOLLOW_UP_QUESTION_SETS.items():
            disease = connection.execute(
                """
                SELECT id
                FROM diseases
                WHERE disease_code = ?
                """,
                (disease_code,),
            ).fetchone()

            if disease is None:
                continue

            disease_id = disease["id"]
            order = 0

            for priority in ("highest", "high", "low"):
                for code, question_text in priority_sets.get(priority, []):
                    order += 10
                    stored_code = f"{code}_{priority}"

                    connection.execute(
                        """
                        INSERT INTO question_bank (
                            question_code,
                            question_text,
                            answer_type,
                            stage,
                            help_text,
                            is_required,
                            is_active,
                            display_order,
                            priority_level
                        )
                        VALUES (?, ?, 'single_choice', 'follow_up', ?, 1, 1, ?, ?)
                        ON CONFLICT(question_code) DO UPDATE SET
                            question_text = excluded.question_text,
                            answer_type = excluded.answer_type,
                            stage = 'follow_up',
                            help_text = excluded.help_text,
                            is_required = 1,
                            is_active = 1,
                            display_order = excluded.display_order,
                            priority_level = excluded.priority_level,
                            updated_at = CURRENT_TIMESTAMP
                        """,
                        (
                            stored_code,
                            question_text,
                            "Choose Yes, No or Not sure.",
                            order,
                            priority,
                        ),
                    )

                    question_id = connection.execute(
                        """
                        SELECT id
                        FROM question_bank
                        WHERE question_code = ?
                        """,
                        (stored_code,),
                    ).fetchone()["id"]

                    connection.execute(
                        """
                        INSERT INTO disease_question_links (
                            disease_id,
                            question_id,
                            relevance_weight,
                            is_active
                        )
                        VALUES (?, ?, 1.0, 1)
                        ON CONFLICT(disease_id, question_id) DO UPDATE SET
                            is_active = 1
                        """,
                        (disease_id, question_id),
                    )

                    connection.execute(
                        """
                        UPDATE question_options
                        SET is_active = 0
                        WHERE question_id = ?
                        """,
                        (question_id,),
                    )

                    for option_order, (value, label) in enumerate(
                        (
                            ("yes", "Yes"),
                            ("no", "No"),
                            ("not_sure", "Not sure"),
                        ),
                        1,
                    ):
                        connection.execute(
                            """
                            INSERT INTO question_options (
                                question_id,
                                option_value,
                                option_label,
                                display_order,
                                is_active
                            )
                            VALUES (?, ?, ?, ?, 1)
                            ON CONFLICT(question_id, option_value) DO UPDATE SET
                                option_label = excluded.option_label,
                                display_order = excluded.display_order,
                                is_active = 1
                            """,
                            (
                                question_id,
                                value,
                                label,
                                option_order * 10,
                            ),
                        )


# ============================================================
# DISEASE CATALOGUE
# ============================================================

def get_disease_catalogue(active_only=True, db_path=None):
    """Return the configured disease catalogue."""
    sql = """
        SELECT
            disease_code,
            disease_name,
            description,
            is_active,
            display_order
        FROM diseases
    """

    if active_only:
        sql += " WHERE is_active = 1"

    sql += " ORDER BY display_order, disease_name"

    with get_db_connection(db_path) as connection:
        return [
            dict(row)
            for row in connection.execute(sql).fetchall()
        ]


# ============================================================
# ANSWER NORMALIZATION HELPERS
# ============================================================

def _normalize_yes_no_answer(answer):
    """
    Normalize a follow-up answer to the wide-table values.

    The database stores:
        Yes
        No
        Not sure
        Not asked
    """
    if answer is None:
        return "Not sure"

    normalized = str(answer).strip().lower().replace("_", " ")

    aliases = {
        "yes": "Yes",
        "y": "Yes",
        "true": "Yes",
        "1": "Yes",
        "no": "No",
        "n": "No",
        "false": "No",
        "0": "No",
        "not sure": "Not sure",
        "notsure": "Not sure",
        "unsure": "Not sure",
        "unknown": "Not sure",
    }

    if normalized not in aliases:
        raise ValueError(
            "Follow-up answers must be Yes, No or Not sure."
        )

    return aliases[normalized]

def _validate_preliminary_answer(connection, question_code, answer):
    """Validate a preliminary answer against its active question options."""
    question = connection.execute(
        """
        SELECT id, answer_type, is_required
        FROM question_bank
        WHERE question_code = ?
          AND stage = 'preliminary'
          AND is_active = 1
        """,
        (question_code,),
    ).fetchone()

    if question is None:
        raise ValueError(
            f"Unknown or inactive preliminary question: {question_code}"
        )

    answer_type = question["answer_type"]

    if answer is None or answer == "":
        if question["is_required"]:
            raise ValueError(
                f"An answer is required for {question_code}."
            )
        return None

    option_rows = connection.execute(
        """
        SELECT option_value
        FROM question_options
        WHERE question_id = ?
          AND is_active = 1
        """,
        (question["id"],),
    ).fetchall()

    allowed_values = {
        row["option_value"]
        for row in option_rows
    }

    if answer_type == "single_choice":
        if not isinstance(answer, str) or answer not in allowed_values:
            raise ValueError(
                f"Invalid answer for {question_code}. "
                "Choose one of the available options."
            )
        return answer

    if answer_type == "multiple_choice":
        if isinstance(answer, str):
            values = [answer]
        elif isinstance(answer, (list, tuple, set)):
            values = list(answer)
        else:
            raise ValueError(
                f"{question_code} must be answered with a list of options."
            )

        if not values:
            if question["is_required"]:
                raise ValueError(
                    f"An answer is required for {question_code}."
                )
            return []

        if any(not isinstance(value, str) for value in values):
            raise ValueError(
                f"Invalid option value for {question_code}."
            )

        invalid_values = set(values) - allowed_values

        if invalid_values:
            raise ValueError(
                f"Invalid option(s) for {question_code}: "
                f"{', '.join(sorted(invalid_values))}"
            )

        # Remove duplicate selections while preserving their order.
        return list(dict.fromkeys(values))

    if answer_type == "text":
        if not isinstance(answer, str):
            raise ValueError(
                f"{question_code} must be answered with text."
            )
        return answer.strip() or None

    raise ValueError(
        f"Unsupported preliminary answer type for {question_code}: "
        f"{answer_type}"
    )


def _ensure_assessment_not_completed(connection, assessment_id):
    """Prevent changes to an assessment that has already been finalized."""
    assessment = connection.execute(
        """
        SELECT assessment_status
        FROM disease_assessments
        WHERE id = ?
        """,
        (assessment_id,),
    ).fetchone()

    if assessment is None:
        raise ValueError("Assessment does not exist.")

    if str(assessment["assessment_status"] or "").lower() == "completed":
        raise ValueError(
            "This assessment has already been finalized and cannot be modified."
        )

def _normalize_follow_up_code(question_code):
    """
    Convert a priority-specific question code to its base symptom code.

    Example:
        char_ncd_neck_twist_highest -> char_ncd_neck_twist
    """
    code = str(question_code).strip()

    for suffix in ("_highest", "_high", "_low"):
        if code.endswith(suffix):
            return code[:-len(suffix)]

    return code


def _normalize_vaccination_history(value):
    """
    Convert vaccine selections into the comma-separated disease codes
    stored in disease_assessments.vaccination_history.

    'other' and 'unknown' remain in preliminary_answers_json but are
    intentionally excluded from the disease-code history.
    """
    if value is None:
        return []

    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple, set)):
        values = list(value)
    else:
        raise ValueError(
            "vaccines_received must be a list of vaccine values."
        )

    normalized = []

    for item in values:
        if not isinstance(item, str):
            continue

        code = item.strip().lower()

        if code in {"", "other", "unknown"}:
            continue

        mapped_code = DISEASE_VACCINE_CODES.get(code)

        if mapped_code and mapped_code not in normalized:
            normalized.append(mapped_code)

    return normalized


def _load_preliminary_answers(existing_value):
    """Load preliminary JSON while preserving older list-based migrations."""
    if not existing_value:
        return {}

    try:
        loaded = json.loads(existing_value)
    except (TypeError, json.JSONDecodeError):
        return {}

    if isinstance(loaded, dict):
        return loaded

    # Older migrations may have stored a list of answer records.
    # Convert those records into a dictionary without discarding them.
    if isinstance(loaded, list):
        converted = {}

        for item in loaded:
            if not isinstance(item, dict):
                continue

            code = item.get("question_code") or item.get("code")
            answer = item.get("answer")

            if code:
                converted[str(code)] = answer

        return converted

    return {}


def _get_table_columns(connection, table_name):
    """Return the column names present in a SQLite table."""
    rows = connection.execute(
        f"PRAGMA table_info({table_name})"
    ).fetchall()

    return {row["name"] for row in rows}


def _resolve_symptom_column(connection, base_code):
    """
    Resolve a symptom code to a column that actually exists.

    This protects the service from trying to update a column that is not
    present in the installed database schema.
    """
    candidates = []

    if base_code in SYMPTOM_COLUMN_MAP:
        candidates.append(SYMPTOM_COLUMN_MAP[base_code])

    if base_code in LEGACY_SYMPTOM_COLUMN_MAP:
        candidates.append(LEGACY_SYMPTOM_COLUMN_MAP[base_code])

    # Some older clients submit the underlying symptom code directly.
    candidates.append(base_code)

    available_columns = _get_table_columns(
        connection,
        "assessment_answers",
    )

    for candidate in candidates:
        if candidate in available_columns:
            return candidate

    return None


# ============================================================
# SAVE ASSESSMENT ANSWERS
# ============================================================
def save_assessment_answers(
    assessment_id: int,
    answers: Dict[str, Any],
    db_path=None,
):
    """
    Save preliminary or follow-up answers for one assessment.

    Preliminary answers are stored in disease_assessments.
    Follow-up answers are stored in assessment_answers symptom columns.
    """
    if not isinstance(assessment_id, int) or isinstance(assessment_id, bool) or assessment_id < 1:
        raise ValueError("assessment_id must be a positive integer.")

    if not isinstance(answers, dict):
        raise ValueError(
            "answers must be a dictionary keyed by question code."
        )

    if not answers:
        return 0

    saved_count = 0

    with get_db_connection(db_path) as connection:
        _ensure_assessment_not_completed(
            connection,
            assessment_id,
        )

        assessment = connection.execute(
            """
            SELECT preliminary_answers_json
            FROM disease_assessments
            WHERE id = ?
            """,
            (assessment_id,),
        ).fetchone()

        if assessment is None:
            raise ValueError("Assessment does not exist.")

        preliminary_answers = _load_preliminary_answers(
            assessment["preliminary_answers_json"]
        )

        preliminary_updates = {}
        symptom_updates = {}
        answer_snapshots = {}

        for question_code, answer in answers.items():
            if (
                not isinstance(question_code, str)
                or not question_code.strip()
            ):
                raise ValueError(
                    "Every answer must have a valid question code."
                )

            code = question_code.strip()

            # ------------------------------------------------
            # PRELIMINARY ANSWERS
            # ------------------------------------------------
            if code in PRELIMINARY_CODES:
                normalized_answer = _validate_preliminary_answer(
                    connection,
                    code,
                    answer,
                )

                preliminary_answers[code] = normalized_answer
                preliminary_updates[code] = normalized_answer

                question = connection.execute(
                    """
                    SELECT question_text
                    FROM question_bank
                    WHERE question_code = ?
                      AND stage = 'preliminary'
                      AND is_active = 1
                    """,
                    (code,),
                ).fetchone()

                answer_snapshots[code] = {
                    "question_text": question["question_text"],
                    "answer": normalized_answer,
                }

                saved_count += 1
                continue

            # ------------------------------------------------
            # FOLLOW-UP ANSWERS
            # ------------------------------------------------
            question = connection.execute(
                """
                SELECT
                    id,
                    question_code,
                    question_text,
                    stage
                FROM question_bank
                WHERE question_code = ?
                  AND is_active = 1
                """,
                (code,),
            ).fetchone()

            if question is None:
                raise ValueError(
                    f"Unknown or inactive question code: {code}"
                )

            if question["stage"] != "follow_up":
                raise ValueError(
                    f"Question is not a follow-up question: {code}"
                )

            option_rows = connection.execute(
                """
                SELECT option_value
                FROM question_options
                WHERE question_id = ?
                  AND is_active = 1
                """,
                (question["id"],),
            ).fetchall()

            allowed_values = {
                row["option_value"]
                for row in option_rows
            }

            if not {"yes", "no", "not_sure"}.issubset(allowed_values):
                raise ValueError(
                    f"Follow-up question {code} does not have all "
                    "required answer options."
                )

            if not isinstance(answer, str):
                raise ValueError(
                    f"Follow-up answer for {code} must be a string."
                )

            normalized_answer = _normalize_yes_no_answer(answer)

            base_code = _normalize_follow_up_code(code)

            symptom_column = _resolve_symptom_column(
                connection,
                base_code,
            )

            if symptom_column is None:
                raise ValueError(
                    f"No assessment_answers symptom column is configured "
                    f"for question: {code} (base code: {base_code}). "
                    "Check SYMPTOM_COLUMN_MAP against database.py."
                )

            symptom_updates[symptom_column] = normalized_answer

            answer_snapshots[code] = {
                "base_code": base_code,
                "question_text": question["question_text"],
                "answer": normalized_answer,
            }

            saved_count += 1

        # ----------------------------------------------------
        # SAVE PRELIMINARY INFORMATION
        # ----------------------------------------------------
        if preliminary_updates:
            update_fields = []
            update_values = []

            if "bird_age_group" in preliminary_updates:
                update_fields.append("bird_age_group = ?")
                update_values.append(
                    preliminary_updates["bird_age_group"]
                )

            if "vaccination_status" in preliminary_updates:
                update_fields.append("vaccination_status = ?")
                update_values.append(
                    preliminary_updates["vaccination_status"]
                )

            if "vaccines_received" in preliminary_updates:
                vaccine_codes = _normalize_vaccination_history(
                    preliminary_updates["vaccines_received"]
                )

                update_fields.append("vaccination_history = ?")
                update_values.append(",".join(vaccine_codes))

            if "last_vaccination_date" in preliminary_updates:
                update_fields.append("last_vaccination_date = ?")
                update_values.append(
                    preliminary_updates["last_vaccination_date"] or None
                )

            update_fields.append("preliminary_answers_json = ?")
            update_values.append(
                json.dumps(
                    preliminary_answers,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )

            update_values.append(assessment_id)

            connection.execute(
                f"""
                UPDATE disease_assessments
                SET {", ".join(update_fields)}
                WHERE id = ?
                """,
                update_values,
            )

        # ----------------------------------------------------
        # SAVE FOLLOW-UP ANSWERS IN THE WIDE TABLE
        # ----------------------------------------------------
        if symptom_updates:
            columns = _get_table_columns(
                connection,
                "assessment_answers",
            )

            if "assessment_id" not in columns:
                raise RuntimeError(
                    "assessment_answers is missing assessment_id."
                )

            connection.execute(
                """
                INSERT OR IGNORE INTO assessment_answers (assessment_id)
                VALUES (?)
                """,
                (assessment_id,),
            )

            update_fields = []
            update_values = []

            for column, value in symptom_updates.items():
                if column not in columns:
                    raise RuntimeError(
                        f"Column {column} does not exist in "
                        "assessment_answers."
                    )

                update_fields.append(f'"{column}" = ?')
                update_values.append(value)

            if "updated_at" in columns:
                update_fields.append(
                    "updated_at = CURRENT_TIMESTAMP"
                )

            update_values.append(assessment_id)

            connection.execute(
                f"""
                UPDATE assessment_answers
                SET {", ".join(update_fields)}
                WHERE assessment_id = ?
                """,
                update_values,
            )

        # ----------------------------------------------------
        # PRESERVE HISTORICAL QUESTION SNAPSHOTS
        # ----------------------------------------------------
        if answer_snapshots:
            columns = _get_table_columns(
                connection,
                "assessment_answers",
            )

            if "legacy_answers_json" in columns:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO assessment_answers (assessment_id)
                    VALUES (?)
                    """,
                    (assessment_id,),
                )

                existing = connection.execute(
                    """
                    SELECT legacy_answers_json
                    FROM assessment_answers
                    WHERE assessment_id = ?
                    """,
                    (assessment_id,),
                ).fetchone()

                try:
                    legacy_answers = json.loads(
                        existing["legacy_answers_json"] or "{}"
                    )
                except (TypeError, json.JSONDecodeError):
                    legacy_answers = {}

                if not isinstance(legacy_answers, dict):
                    legacy_answers = {}

                # Updating an existing key preserves the latest submitted
                # snapshot for that exact priority-specific question.
                for snapshot_code, snapshot_data in answer_snapshots.items():
                    # Move an existing snapshot to the end so retrieval can identify
                    # the most recently submitted version of that question.
                    legacy_answers.pop(snapshot_code, None)
                    legacy_answers[snapshot_code] = snapshot_data

                connection.execute(
                    """
                    UPDATE assessment_answers
                    SET legacy_answers_json = ?
                    WHERE assessment_id = ?
                    """,
                    (
                        json.dumps(
                            legacy_answers,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        assessment_id,
                    ),
                )

    return saved_count

# ============================================================
# RETRIEVE ASSESSMENT ANSWERS
# ============================================================

def get_assessment_answers(assessment_id: int, db_path=None):
    """
    Retrieve saved follow-up answers from the wide assessment_answers table.

    The latest matching historical question snapshot is used to recover
    the question wording.
    """
    if not isinstance(assessment_id, int) or isinstance(assessment_id, bool) or assessment_id < 1:
        raise ValueError("assessment_id must be a positive integer.")

    with get_db_connection(db_path) as connection:
        columns = _get_table_columns(
            connection,
            "assessment_answers",
        )

        row = connection.execute(
            """
            SELECT *
            FROM assessment_answers
            WHERE assessment_id = ?
            """,
            (assessment_id,),
        ).fetchone()

        if row is None:
            return []

        answer_row = dict(row)

        try:
            snapshots = json.loads(
                answer_row.get("legacy_answers_json") or "{}"
            )
        except (TypeError, json.JSONDecodeError):
            snapshots = {}

        if not isinstance(snapshots, dict):
            snapshots = {}

        # Build a reverse lookup, preferring the current schema mappings.
        column_to_base_code = {}

        for base_code, column in SYMPTOM_COLUMN_MAP.items():
            column_to_base_code[column] = base_code

        for base_code, column in LEGACY_SYMPTOM_COLUMN_MAP.items():
            column_to_base_code.setdefault(column, base_code)

        answers = []

        for column in columns:
            base_code = column_to_base_code.get(column)

            if not base_code:
                continue

            value = answer_row.get(column)

            if value is None or str(value).strip().lower() in {
                "",
                "not asked",
                "not_asked",
            }:
                continue

            # Search newest snapshots first. Dict insertion order is
            # preserved by Python, and updating an existing snapshot
            # moves its value to the latest submitted content.
            matching_snapshot = None

            for saved_code, saved_data in reversed(
                list(snapshots.items())
            ):
                if not isinstance(saved_data, dict):
                    continue

                saved_base_code = saved_data.get("base_code")

                if (
                    saved_base_code == base_code
                    or _normalize_follow_up_code(saved_code) == base_code
                ):
                    matching_snapshot = saved_data
                    break

            question_text = (
                matching_snapshot.get("question_text")
                if matching_snapshot
                else None
            )

            if not question_text:
                # Look for the known priority-specific question codes
                # without using SQL LIKE, where underscores act as
                # wildcard characters.
                possible_codes = [
                    f"{base_code}_highest",
                    f"{base_code}_high",
                    f"{base_code}_low",
                ]

                placeholders = ",".join(
                    "?" for _ in possible_codes
                )

                question = connection.execute(
                    f"""
                    SELECT question_text
                    FROM question_bank
                    WHERE question_code IN ({placeholders})
                    ORDER BY
                        CASE priority_level
                            WHEN 'highest' THEN 1
                            WHEN 'high' THEN 2
                            WHEN 'low' THEN 3
                            ELSE 4
                        END
                    LIMIT 1
                    """,
                    possible_codes,
                ).fetchone()

                question_text = (
                    question["question_text"]
                    if question
                    else base_code.replace("_", " ").capitalize()
                )

            answers.append({
                "question_code": base_code,
                "question_text": question_text,
                "answer": value,
            })

        return answers

# ============================================================
# FINAL DISEASE STORAGE
# ============================================================

def save_final_disease(
    assessment_id: int,
    final_disease: str,
    db_path=None,
):
    """
    Save the final suspected disease for an assessment.

    The final outcome is stored in assessment_answers.final_disease.
    Use 'Inconclusive' when no disease remains sufficiently suspicious.
    """
    if not isinstance(assessment_id, int) or assessment_id < 1:
        raise ValueError("assessment_id must be a positive integer.")

    if not isinstance(final_disease, str) or not final_disease.strip():
        raise ValueError("final_disease is required.")

    final_disease = final_disease.strip()

    allowed_diseases = {
        "newcastle_disease",
        "gumboro",
        "salmonellosis",
        "fowl_cholera",
        "coccidiosis",
        "Inconclusive",
    }

    if final_disease not in allowed_diseases:
        raise ValueError(
            "final_disease must be one of the five supported diseases "
            "or 'Inconclusive'."
        )

    with get_db_connection(db_path) as connection:

        _ensure_assessment_not_completed(
            connection,
            assessment_id,
        )
        assessment = connection.execute(
            """
            SELECT id
            FROM disease_assessments
            WHERE id = ?
            """,
            (assessment_id,),
        ).fetchone()
        

        if assessment is None:
            raise ValueError("Assessment does not exist.")

        columns = _get_table_columns(
            connection,
            "assessment_answers",
        )

        if "final_disease" not in columns:
            raise RuntimeError(
                "assessment_answers is missing the final_disease column. "
                "Run the database migration first."
            )

        connection.execute(
            """
            INSERT OR IGNORE INTO assessment_answers (assessment_id)
            VALUES (?)
            """,
            (assessment_id,),
        )

        if "updated_at" in columns:
            connection.execute(
                """
                UPDATE assessment_answers
                SET final_disease = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE assessment_id = ?
                """,
                (final_disease, assessment_id),
            )
        else:
            connection.execute(
                """
                UPDATE assessment_answers
                SET final_disease = ?
                WHERE assessment_id = ?
                """,
                (final_disease, assessment_id),
            )

    return True


def get_final_disease(assessment_id: int, db_path=None):
    """Retrieve the final suspected disease for an assessment."""
    if not isinstance(assessment_id, int) or assessment_id < 1:
        raise ValueError("assessment_id must be a positive integer.")

    with get_db_connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT final_disease
            FROM assessment_answers
            WHERE assessment_id = ?
            """,
            (assessment_id,),
        ).fetchone()

    if row is None:
        return None

    return row["final_disease"]


# ============================================================
# QUESTION-TO-DISEASE LINK MANAGEMENT
# ============================================================

def link_question_to_disease(
    question_code: str,
    disease_code: str,
    relevance_weight: float = 1.0,
    db_path=None,
):
    """
    Create or update a question-to-disease link.

    Use this administrative helper only after the association and its
    relevance have been reviewed by a qualified poultry veterinarian.
    """
    if not question_code or not disease_code:
        raise ValueError(
            "Both question_code and disease_code are required."
        )

    try:
        weight = float(relevance_weight)
    except (TypeError, ValueError):
        raise ValueError("relevance_weight must be numeric.")

    if weight <= 0:
        raise ValueError(
            "relevance_weight must be greater than zero."
        )

    with get_db_connection(db_path) as connection:
        question = connection.execute(
            """
            SELECT id
            FROM question_bank
            WHERE question_code = ?
            """,
            (question_code,),
        ).fetchone()

        disease = connection.execute(
            """
            SELECT id
            FROM diseases
            WHERE disease_code = ?
            """,
            (disease_code,),
        ).fetchone()

        if question is None:
            raise ValueError(
                f"Question not found: {question_code}"
            )

        if disease is None:
            raise ValueError(
                f"Disease not found: {disease_code}"
            )

        connection.execute(
            """
            INSERT INTO disease_question_links (
                disease_id,
                question_id,
                relevance_weight,
                is_active
            )
            VALUES (?, ?, ?, 1)
            ON CONFLICT(disease_id, question_id) DO UPDATE SET
                relevance_weight = excluded.relevance_weight,
                is_active = 1
            """,
            (
                disease["id"],
                question["id"],
                weight,
            ),
        )


# ============================================================
# QUESTION-BANK MANAGEMENT
# ============================================================

_ALLOWED_ANSWER_TYPES = {
    "single_choice",
    "multiple_choice",
    "yes_no",
    "number",
    "text",
}

_ALLOWED_STAGES = {
    "preliminary",
    "follow_up",
}


def _clean_question_code(value):
    """Normalize and validate a stable question code."""
    import re

    if not isinstance(value, str):
        raise ValueError("question_code must be a string.")

    code = value.strip().lower()

    if not re.fullmatch(r"[a-z][a-z0-9_]{1,79}", code):
        raise ValueError(
            "question_code must start with a letter and contain only "
            "lowercase letters, numbers, or underscores (2–80 characters)."
        )

    return code


def _normalize_options(options):
    """Validate option definitions supplied as dictionaries or tuples."""
    if options is None:
        return []

    if isinstance(options, (str, bytes)) or not isinstance(
        options,
        (list, tuple),
    ):
        raise ValueError(
            "options must be a list of option definitions."
        )

    normalized = []
    seen = set()

    for index, item in enumerate(options):
        if isinstance(item, dict):
            value = item.get("value")
            label = item.get("label")
            order = item.get(
                "display_order",
                (index + 1) * 10,
            )

        elif isinstance(item, (list, tuple)) and len(item) in (2, 3):
            value = item[0]
            label = item[1]
            order = (
                item[2]
                if len(item) == 3
                else (index + 1) * 10
            )

        else:
            raise ValueError(
                "Each option must be a dictionary or a "
                "(value, label[, order]) tuple."
            )

        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                "Every option needs a non-empty string value."
            )

        if not isinstance(label, str) or not label.strip():
            raise ValueError(
                "Every option needs a non-empty string label."
            )

        value = value.strip()

        if value in seen:
            raise ValueError(
                f"Duplicate option value: {value}"
            )

        seen.add(value)

        try:
            order = int(order)
        except (TypeError, ValueError):
            raise ValueError(
                "Option display_order must be an integer."
            )

        normalized.append((value, label.strip(), order))

    return normalized


def create_question(
    question_code: str,
    question_text: str,
    answer_type: str,
    *,
    stage: str = "follow_up",
    help_text: Optional[str] = None,
    required: bool = False,
    display_order: int = 100,
    options=None,
    db_path=None,
):
    """Create a reusable question and its initial options."""
    code = _clean_question_code(question_code)

    if not isinstance(question_text, str) or not question_text.strip():
        raise ValueError("question_text is required.")

    if answer_type not in _ALLOWED_ANSWER_TYPES:
        raise ValueError(
            f"answer_type must be one of {sorted(_ALLOWED_ANSWER_TYPES)}."
        )

    if stage not in _ALLOWED_STAGES:
        raise ValueError(
            f"stage must be one of {sorted(_ALLOWED_STAGES)}."
        )

    normalized_options = _normalize_options(options)

    if answer_type in {"single_choice", "multiple_choice"}:
        if not normalized_options:
            raise ValueError(
                "Choice questions must have at least one option."
            )

    if not isinstance(required, bool):
        raise ValueError("required must be True or False.")

    try:
        display_order = int(display_order)
    except (TypeError, ValueError):
        raise ValueError(
            "display_order must be an integer."
        )

    with get_db_connection(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO question_bank (
                question_code,
                question_text,
                answer_type,
                stage,
                help_text,
                is_required,
                is_active,
                display_order
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                code,
                question_text.strip(),
                answer_type,
                stage,
                (
                    help_text.strip()
                    if isinstance(help_text, str) and help_text.strip()
                    else None
                ),
                int(required),
                display_order,
            ),
        )

        question_id = cursor.lastrowid

        for value, label, order in normalized_options:
            connection.execute(
                """
                INSERT INTO question_options (
                    question_id,
                    option_value,
                    option_label,
                    display_order,
                    is_active
                )
                VALUES (?, ?, ?, ?, 1)
                """,
                (
                    question_id,
                    value,
                    label,
                    order,
                ),
            )

    return question_id


def update_question(
    question_code: str,
    *,
    question_text: Optional[str] = None,
    help_text: Optional[str] = None,
    required: Optional[bool] = None,
    display_order: Optional[int] = None,
    db_path=None,
):
    """Update editable wording and display fields."""
    code = _clean_question_code(question_code)

    updates = []
    values = []

    if question_text is not None:
        if not isinstance(question_text, str) or not question_text.strip():
            raise ValueError(
                "question_text cannot be empty."
            )

        updates.append("question_text = ?")
        values.append(question_text.strip())

    if help_text is not None:
        updates.append("help_text = ?")
        values.append(
            help_text.strip()
            if isinstance(help_text, str) and help_text.strip()
            else None
        )

    if required is not None:
        if not isinstance(required, bool):
            raise ValueError(
                "required must be True or False."
            )

        updates.append("is_required = ?")
        values.append(int(required))

    if display_order is not None:
        try:
            display_order = int(display_order)
        except (TypeError, ValueError):
            raise ValueError(
                "display_order must be an integer."
            )

        updates.append("display_order = ?")
        values.append(display_order)

    if not updates:
        raise ValueError(
            "Provide at least one field to update."
        )

    updates.append("updated_at = CURRENT_TIMESTAMP")
    values.append(code)

    with get_db_connection(db_path) as connection:
        cursor = connection.execute(
            f"""
            UPDATE question_bank
            SET {", ".join(updates)}
            WHERE question_code = ?
            """,
            values,
        )

        if cursor.rowcount == 0:
            raise ValueError(
                f"Question not found: {code}"
            )

    return True


def set_question_active(
    question_code: str,
    active: bool,
    db_path=None,
):
    """Activate or deactivate a question without deleting its history."""
    code = _clean_question_code(question_code)

    if not isinstance(active, bool):
        raise ValueError(
            "active must be True or False."
        )

    with get_db_connection(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE question_bank
            SET is_active = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE question_code = ?
            """,
            (int(active), code),
        )

        if cursor.rowcount == 0:
            raise ValueError(
                f"Question not found: {code}"
            )

    return True


def add_question_option(
    question_code: str,
    option_value: str,
    option_label: str,
    display_order: int = 100,
    db_path=None,
):
    """Add an option to an existing choice question."""
    code = _clean_question_code(question_code)

    if not isinstance(option_value, str) or not option_value.strip():
        raise ValueError("option_value is required.")

    if not isinstance(option_label, str) or not option_label.strip():
        raise ValueError("option_label is required.")

    try:
        display_order = int(display_order)
    except (TypeError, ValueError):
        raise ValueError(
            "display_order must be an integer."
        )

    with get_db_connection(db_path) as connection:
        question = connection.execute(
            """
            SELECT id, answer_type
            FROM question_bank
            WHERE question_code = ?
            """,
            (code,),
        ).fetchone()

        if question is None:
            raise ValueError(
                f"Question not found: {code}"
            )

        if question["answer_type"] not in {
            "single_choice",
            "multiple_choice",
        }:
            raise ValueError(
                "Options can only be added to choice questions."
            )

        cursor = connection.execute(
            """
            INSERT INTO question_options (
                question_id,
                option_value,
                option_label,
                display_order,
                is_active
            )
            VALUES (?, ?, ?, ?, 1)
            """,
            (
                question["id"],
                option_value.strip(),
                option_label.strip(),
                display_order,
            ),
        )

        return cursor.lastrowid


def set_question_option_active(
    question_code: str,
    option_value: str,
    active: bool,
    db_path=None,
):
    """Activate or deactivate an option without deleting answer history."""
    code = _clean_question_code(question_code)

    if not isinstance(active, bool):
        raise ValueError(
            "active must be True or False."
        )

    with get_db_connection(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE question_options
            SET is_active = ?
            WHERE question_id = (
                SELECT id
                FROM question_bank
                WHERE question_code = ?
            )
            AND option_value = ?
            """,
            (
                int(active),
                code,
                option_value,
            ),
        )

        if cursor.rowcount == 0:
            raise ValueError(
                "Question option not found."
            )

    return True


def set_question_disease_link_active(
    question_code: str,
    disease_code: str,
    active: bool,
    db_path=None,
):
    """Enable or disable an existing question-to-disease association."""
    code = _clean_question_code(question_code)

    if not isinstance(disease_code, str) or not disease_code.strip():
        raise ValueError("disease_code is required.")

    if not isinstance(active, bool):
        raise ValueError(
            "active must be True or False."
        )

    with get_db_connection(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE disease_question_links
            SET is_active = ?
            WHERE question_id = (
                SELECT id
                FROM question_bank
                WHERE question_code = ?
            )
            AND disease_id = (
                SELECT id
                FROM diseases
                WHERE disease_code = ?
            )
            """,
            (
                int(active),
                code,
                disease_code.strip(),
            ),
        )

        if cursor.rowcount == 0:
            raise ValueError(
                "Question-to-disease link not found."
            )

    return True


def get_question_bank(
    include_inactive=False,
    db_path=None,
):
    """Return the question bank for the administrative management screen."""
    where = (
        "1 = 1"
        if include_inactive
        else "qb.is_active = 1"
    )

    with get_db_connection(db_path) as connection:
        return _load_questions(
            connection,
            where,
            include_links=True,
        )
