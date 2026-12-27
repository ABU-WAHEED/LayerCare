
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from config import DATABASE_PATH


# ============================================================
# ASSESSMENT CONFIGURATION
# ============================================================

# Every follow-up symptom has one permanent column in
# assessment_answers. Question codes may have priority suffixes
# such as _highest, _high, and _low.
SYMPTOM_COLUMNS = {
    "char_ncd_neck_twist": "ncd_neck_twist",
    "char_ncd_paralysis": "ncd_paralysis",
    "support_ncd_breathing": "ncd_breathing",
    "support_ncd_green_droppings": "ncd_green_droppings",

    "char_salmonella_white_diarrhoea": "salmonella_white_diarrhoea",
    "char_salmonella_huddling": "salmonella_huddling",
    "support_salmonella_appetite": "salmonella_appetite",
    "support_salmonella_joints": "salmonella_joints",

    "char_gumboro_vent_pecking": "gumboro_vent_pecking",
    "char_gumboro_white_watery_droppings":
        "gumboro_white_watery_droppings",
    "support_gumboro_ruffled_feathers": "gumboro_ruffled_feathers",

    "char_cholera_swollen_wattles": "cholera_swollen_wattles",
    "char_cholera_green_diarrhoea": "cholera_green_diarrhoea",
    "support_cholera_breathing": "cholera_breathing",

    "char_cocci_bloody_droppings": "cocci_bloody_droppings",
    "char_cocci_pale_comb": "cocci_pale_comb",
    "support_cocci_weakness": "cocci_weakness",
    "support_cocci_growth": "cocci_growth",
}

ANSWER_VALUES = ("Yes", "No", "Not sure", "Not asked")


# ============================================================
# DATABASE CONNECTION
# ============================================================

@contextmanager
def get_db_connection(db_path=None):
    """
    Open a SQLite database connection.

    Successful operations are committed. Failed operations are
    rolled back, and the connection is always closed.
    """
    database_file = Path(db_path or DATABASE_PATH)
    database_file.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(database_file))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# ============================================================
# SMALL MIGRATION HELPERS
# ============================================================

def _get_columns(connection, table_name):
    """Return the existing column names for a table."""
    rows = connection.execute(
        f"PRAGMA table_info({table_name})"
    ).fetchall()

    return {row["name"] for row in rows}


def _add_column_if_missing(
    connection,
    table_name,
    column_name,
    definition,
):
    """Add a column to an existing table only when it is absent."""
    if column_name not in _get_columns(connection, table_name):
        connection.execute(
            f"ALTER TABLE {table_name} ADD COLUMN "
            f"{column_name} {definition}"
        )


def _migrate_disease_assessments(connection):
    """
    Extend disease_assessments without deleting existing records.

    The table remains the master record for all preliminary
    assessment information.
    """
    additions = {
        "assessment_status": "TEXT NOT NULL DEFAULT 'completed'",
        "overall_conclusion": "TEXT",
        "urgent_attention": "INTEGER NOT NULL DEFAULT 0",
        "updated_at": "TEXT",

        # Preliminary assessment information.
        "bird_age_group": "TEXT",
        "vaccination_status": "TEXT",
        "vaccination_history": "TEXT",
        "last_vaccination_date": "TEXT",
        "preliminary_answers_json": "TEXT",
    }

    for column_name, definition in additions.items():
        _add_column_if_missing(
            connection,
            "disease_assessments",
            column_name,
            definition,
        )

    connection.execute(
        """
        UPDATE disease_assessments
        SET updated_at = COALESCE(
            updated_at,
            created_at,
            assessment_date
        )
        WHERE updated_at IS NULL
        """
    )


def _normalize_question_code(question_code):
    """
    Remove priority suffixes from follow-up question codes.

    Example:
        char_ncd_neck_twist_highest
        becomes:
        char_ncd_neck_twist
    """
    if not question_code:
        return None

    for suffix in ("_highest", "_high", "_low"):
        if question_code.endswith(suffix):
            question_code = question_code[:-len(suffix)]
            break

    return question_code


def _normalize_answer(value):
    """Convert common answer representations to the wide-table values."""
    if value is None:
        return None

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, (list, dict)):
        return None

    text_value = str(value).strip().lower()

    if text_value in ("yes", "true", "1"):
        return "Yes"

    if text_value in ("no", "false", "0"):
        return "No"

    if text_value in ("not_sure", "not sure", "unsure", "unknown"):
        return "Not sure"

    if text_value in ("not_asked", "not asked"):
        return "Not asked"

    return None


def _decode_legacy_answer(answer_json):
    """Decode a legacy JSON answer without losing undecodable values."""
    try:
        return json.loads(answer_json)
    except (TypeError, ValueError):
        return answer_json


def _create_wide_answers_table(connection, table_name):
    """Create the one-row-per-assessment answer table."""
    symptom_definitions = ",\n".join(
        f"{column} TEXT NOT NULL DEFAULT 'Not asked' "
        f"CHECK ({column} IN "
        f"('Yes', 'No', 'Not sure', 'Not asked'))"
        for column in SYMPTOM_COLUMNS.values()
    )

    connection.execute(
        f"""
        CREATE TABLE {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            assessment_id INTEGER NOT NULL UNIQUE,

            {symptom_definitions},

            final_disease TEXT,

            legacy_answers_json TEXT NOT NULL DEFAULT '[]',

            answered_at TEXT,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (assessment_id)
                REFERENCES disease_assessments(id)
                ON DELETE CASCADE
        )
        """
    )


def _migrate_assessment_answers(connection):
    """
    Migrate assessment_answers from one row per question to
    one row per assessment.

    Existing answers are preserved in legacy_answers_json.
    Recognized follow-up answers are also copied into their
    corresponding symptom columns.

    Preliminary answers are preserved in the parent table's
    preliminary_answers_json column.
    """
    existing_columns = _get_columns(
        connection,
        "assessment_answers",
    )

    if not existing_columns:
        _create_wide_answers_table(
            connection,
            "assessment_answers",
        )
        return

    # The migration has already been completed.
    if (
        "ncd_neck_twist" in existing_columns
        and "final_disease" in existing_columns
        and "question_code_snapshot" not in existing_columns
    ):
        return

    legacy_rows = connection.execute(
        "SELECT * FROM assessment_answers ORDER BY id"
    ).fetchall()

    # Group old question-level answers by master assessment ID.
    grouped_answers = {}

    for row in legacy_rows:
        row_data = dict(row)
        assessment_id = row_data.get("assessment_id")

        if assessment_id is None:
            continue

        grouped_answers.setdefault(
            assessment_id,
            {
                "legacy": [],
                "symptoms": {},
                "preliminary": [],
                "answered_at": None,
            },
        )

        group = grouped_answers[assessment_id]
        group["legacy"].append(row_data)

        answered_at = row_data.get("answered_at")

        if answered_at and (
            group["answered_at"] is None
            or answered_at > group["answered_at"]
        ):
            group["answered_at"] = answered_at

        question_code = row_data.get("question_code_snapshot")
        answer_json = row_data.get("answer_json")
        decoded_answer = _decode_legacy_answer(answer_json)

        # Preserve preliminary answers for migration into the parent.
        if question_code in {
            "bird_age_group",
            "vaccination_status",
            "vaccines_received",
            "last_vaccination_date",
        }:
            group["preliminary"].append({
                "question_code": question_code,
                "question_text": row_data.get(
                    "question_text_snapshot"
                ),
                "answer": decoded_answer,
                "answered_at": answered_at,
            })
            continue

        base_code = _normalize_question_code(question_code)
        symptom_column = SYMPTOM_COLUMNS.get(base_code)

        if symptom_column:
            normalized = _normalize_answer(decoded_answer)

            if normalized:
                group["symptoms"][symptom_column] = normalized

    # Preserve preliminary answers in disease_assessments.
    for assessment_id, group in grouped_answers.items():
        if not group["preliminary"]:
            continue

        existing = connection.execute(
            """
            SELECT preliminary_answers_json
            FROM disease_assessments
            WHERE id = ?
            """,
            (assessment_id,),
        ).fetchone()

        if not existing:
            continue

        existing_json = existing["preliminary_answers_json"]

        if existing_json:
            continue

        connection.execute(
            """
            UPDATE disease_assessments
            SET preliminary_answers_json = ?
            WHERE id = ?
            """,
            (
                json.dumps(
                    group["preliminary"],
                    ensure_ascii=False,
                ),
                assessment_id,
            ),
        )

        # Copy known preliminary values into dedicated columns.
        for item in group["preliminary"]:
            code = item["question_code"]
            answer = item["answer"]

            if code == "bird_age_group":
                connection.execute(
                    """
                    UPDATE disease_assessments
                    SET bird_age_group = ?
                    WHERE id = ?
                    """,
                    (str(answer), assessment_id),
                )

            elif code == "vaccination_status":
                connection.execute(
                    """
                    UPDATE disease_assessments
                    SET vaccination_status = ?
                    WHERE id = ?
                    """,
                    (str(answer), assessment_id),
                )

            elif code == "last_vaccination_date":
                connection.execute(
                    """
                    UPDATE disease_assessments
                    SET last_vaccination_date = ?
                    WHERE id = ?
                    """,
                    (str(answer), assessment_id),
                )

            elif code == "vaccines_received":
                if isinstance(answer, list):
                    history = ",".join(
                        str(value).strip()
                        for value in answer
                        if str(value).strip()
                    )
                elif answer is None:
                    history = None
                else:
                    history = str(answer)

                connection.execute(
                    """
                    UPDATE disease_assessments
                    SET vaccination_history = ?
                    WHERE id = ?
                    """,
                    (history, assessment_id),
                )

    # Create the replacement table before removing the old one.
    _create_wide_answers_table(
        connection,
        "assessment_answers_new",
    )

    for assessment_id, group in grouped_answers.items():
        symptom_columns = list(SYMPTOM_COLUMNS.values())

        values = {
            column: group["symptoms"].get(column, "Not asked")
            for column in symptom_columns
        }

        columns_sql = ", ".join(symptom_columns)
        placeholders = ", ".join("?" for _ in symptom_columns)

        connection.execute(
            f"""
            INSERT INTO assessment_answers_new (
                assessment_id,
                {columns_sql},
                legacy_answers_json,
                answered_at
            )
            VALUES (
                ?,
                {placeholders},
                ?,
                ?
            )
            """,
            (
                assessment_id,
                *[values[column] for column in symptom_columns],
                json.dumps(group["legacy"], ensure_ascii=False),
                group["answered_at"],
            ),
        )

    # The old table is no longer needed after its data has been copied.
    connection.execute("DROP TABLE assessment_answers")

    connection.execute(
        """
        ALTER TABLE assessment_answers_new
        RENAME TO assessment_answers
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_answers_assessment
        ON assessment_answers(assessment_id)
        """
    )


def _migrate_flock_name_constraint(connection):
    """
    Allow flock names to be reused after a flock is no longer Active.

    Older databases used UNIQUE(user_id, name), which applies to every
    historical flock. Rebuild that table without the table-level
    constraint, preserve all flock IDs and data, then enforce uniqueness
    only for Active flocks with a partial unique index.
    """
    table_row = connection.execute(
        """
        SELECT sql
        FROM sqlite_master
        WHERE type = 'table' AND name = 'flocks'
        """
    ).fetchone()

    if table_row is None:
        return

    table_sql = re.sub(r"\s+", "", table_row["sql"] or "").lower()
    has_legacy_unique_constraint = "unique(user_id,name)" in table_sql

    if not has_legacy_unique_constraint:
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS
                idx_unique_active_flock_name
            ON flocks (user_id, name)
            WHERE status = 'Active'
            """
        )
        return

    # PRAGMA foreign_keys can only be changed outside a transaction.
    # The schema script has completed before this migration is called.
    connection.commit()
    connection.execute("PRAGMA foreign_keys = OFF")

    try:
        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            CREATE TABLE flocks_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                bird_count INTEGER NOT NULL DEFAULT 0
                    CHECK (bird_count >= 0),
                age_weeks REAL NOT NULL DEFAULT 0
                    CHECK (age_weeks >= 0),
                purpose TEXT,
                acquired_date TEXT,
                status TEXT NOT NULL DEFAULT 'Active',
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            INSERT INTO flocks_new (
                id, user_id, name, bird_count, age_weeks,
                purpose, acquired_date, status, notes,
                created_at, updated_at
            )
            SELECT
                id, user_id, name, bird_count, age_weeks,
                purpose, acquired_date, status, notes,
                created_at, updated_at
            FROM flocks
            """
        )

        connection.execute("DROP TABLE flocks")
        connection.execute(
            "ALTER TABLE flocks_new RENAME TO flocks"
        )

        connection.execute(
            """
            CREATE UNIQUE INDEX idx_unique_active_flock_name
            ON flocks (user_id, name)
            WHERE status = 'Active'
            """
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.execute("PRAGMA foreign_keys = ON")

    violations = connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    if violations:
        raise sqlite3.IntegrityError(
            "Foreign-key validation failed after the flock table migration."
        )


# ============================================================
# DATABASE INITIALIZATION
# ============================================================

def init_db(db_path=None):
    """
    Create LayerCare tables and initialize the assessment database.

    Existing users, sessions, flocks, farm records, vaccinations,
    disease assessments, predictions, historical answers, and
    aggregate page-view analytics are preserved.
    """
    with get_db_connection(db_path) as connection:

        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                phone TEXT,
                farm_name TEXT,
                role TEXT DEFAULT 'owner',
                profile_picture TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                session_token TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_activity TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                expires_at TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS page_view_counts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                page_path TEXT NOT NULL,
                view_date TEXT NOT NULL,

                view_count INTEGER NOT NULL DEFAULT 0
                CHECK (view_count >= 0),

                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                UNIQUE (page_path, view_date)
            );

            CREATE TABLE IF NOT EXISTS flocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                bird_count INTEGER NOT NULL DEFAULT 0
                    CHECK (bird_count >= 0),
                age_weeks REAL NOT NULL DEFAULT 0
                    CHECK (age_weeks >= 0),
                purpose TEXT,
                acquired_date TEXT,
                status TEXT NOT NULL DEFAULT 'Active',
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS farm_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                record_date TEXT NOT NULL,
                activity TEXT NOT NULL,
                flock_id INTEGER,
                quantity REAL NOT NULL DEFAULT 0,
                unit TEXT,
                amount_ngn REAL NOT NULL DEFAULT 0,
                description TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (flock_id)
                    REFERENCES flocks(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS vaccinations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                administration_date TEXT NOT NULL,
                flock_id INTEGER,
                disease TEXT NOT NULL,
                vaccine_name TEXT NOT NULL,
                birds_vaccinated INTEGER NOT NULL
                    CHECK (birds_vaccinated >= 0),
                administration_method TEXT,
                batch_number TEXT,
                administered_by TEXT,
                next_scheduled_date TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (flock_id)
                    REFERENCES flocks(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS disease_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                flock_id INTEGER,
                assessment_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                bird_age_weeks REAL,
                total_birds INTEGER,
                affected_birds INTEGER,
                deaths INTEGER,

                symptoms TEXT,

                -- Legacy fields retained for compatibility.
                newcastle_vaccinated INTEGER,
                gumboro_vaccinated INTEGER,

                -- Preliminary vaccination information.
                bird_age_group TEXT,
                vaccination_status TEXT,
                vaccination_history TEXT,
                last_vaccination_date TEXT,
                preliminary_answers_json TEXT,

                droppings_image_path TEXT,
                feathers_image_path TEXT,
                model_prediction TEXT,
                model_confidence REAL,
                assessment_notes TEXT,

                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                assessment_status TEXT NOT NULL DEFAULT 'completed',
                overall_conclusion TEXT,
                urgent_attention INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (flock_id)
                    REFERENCES flocks(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS diseases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                disease_code TEXT NOT NULL UNIQUE,
                disease_name TEXT NOT NULL,
                description TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                display_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS question_bank (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_code TEXT NOT NULL UNIQUE,
                question_text TEXT NOT NULL,
                answer_type TEXT NOT NULL CHECK (
                    answer_type IN (
                        'single_choice',
                        'multiple_choice',
                        'yes_no',
                        'number',
                        'text'
                    )
                ),
                stage TEXT NOT NULL DEFAULT 'follow_up' CHECK (
                    stage IN ('preliminary', 'follow_up')
                ),
                help_text TEXT,
                is_required INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                display_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT,
                priority_level TEXT
            );

            CREATE TABLE IF NOT EXISTS question_options (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id INTEGER NOT NULL,
                option_value TEXT NOT NULL,
                option_label TEXT NOT NULL,
                display_order INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,

                FOREIGN KEY (question_id)
                    REFERENCES question_bank(id) ON DELETE CASCADE,
                UNIQUE (question_id, option_value)
            );

            CREATE TABLE IF NOT EXISTS disease_question_links (
                disease_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL,
                relevance_weight REAL NOT NULL DEFAULT 1.0,
                is_active INTEGER NOT NULL DEFAULT 1,

                PRIMARY KEY (disease_id, question_id),

                FOREIGN KEY (disease_id)
                    REFERENCES diseases(id) ON DELETE CASCADE,
                FOREIGN KEY (question_id)
                    REFERENCES question_bank(id) ON DELETE CASCADE
            );

            -- This legacy definition is created only when the table
            -- does not exist. It is migrated to the wide structure
            -- immediately after the core schema is initialized.
            CREATE TABLE IF NOT EXISTS assessment_answers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assessment_id INTEGER NOT NULL,
                question_id INTEGER,
                question_code_snapshot TEXT NOT NULL,
                question_text_snapshot TEXT NOT NULL,
                answer_json TEXT NOT NULL,
                answered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (assessment_id)
                    REFERENCES disease_assessments(id) ON DELETE CASCADE,
                FOREIGN KEY (question_id)
                    REFERENCES question_bank(id) ON DELETE SET NULL,
                UNIQUE (assessment_id, question_code_snapshot)
            );

            CREATE TABLE IF NOT EXISTS assessment_predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assessment_id INTEGER NOT NULL,
                model_type TEXT NOT NULL CHECK (
                    model_type IN ('droppings', 'feathers', 'other')
                ),
                predicted_class TEXT,
                confidence REAL,
                probabilities_json TEXT,
                model_version TEXT,
                prediction_status TEXT NOT NULL DEFAULT 'completed'
                    CHECK (
                        prediction_status IN (
                            'completed',
                            'failed',
                            'skipped'
                        )
                    ),
                error_message TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (assessment_id)
                    REFERENCES disease_assessments(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS assessment_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assessment_id INTEGER NOT NULL,
                disease_id INTEGER NOT NULL,
                result_status TEXT NOT NULL CHECK (
                    result_status IN (
                        'suspected',
                        'possible',
                        'less_likely',
                        'not_assessed',
                        'inconclusive'
                    )
                ),
                score REAL,
                evidence_json TEXT,
                explanation TEXT,
                display_rank INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (assessment_id)
                    REFERENCES disease_assessments(id) ON DELETE CASCADE,
                FOREIGN KEY (disease_id)
                    REFERENCES diseases(id) ON DELETE RESTRICT,
                UNIQUE (assessment_id, disease_id)
            );

            CREATE TABLE IF NOT EXISTS assessment_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assessment_id INTEGER NOT NULL,
                image_type TEXT NOT NULL CHECK (
                    image_type IN ('droppings', 'feathers', 'other')
                ),
                file_path TEXT NOT NULL,
                original_filename TEXT,
                mime_type TEXT,
                size_bytes INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (assessment_id)
                    REFERENCES disease_assessments(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_token
                ON sessions(session_token);

            CREATE INDEX IF NOT EXISTS idx_sessions_user
                ON sessions(user_id);

            CREATE INDEX IF NOT EXISTS idx_farm_records_date
                ON farm_records(record_date);

            CREATE INDEX IF NOT EXISTS idx_farm_records_flock
                ON farm_records(flock_id);

            CREATE INDEX IF NOT EXISTS idx_vaccinations_date
                ON vaccinations(administration_date);

            CREATE INDEX IF NOT EXISTS idx_assessments_date
                ON disease_assessments(assessment_date);

            CREATE INDEX IF NOT EXISTS idx_assessments_flock
                ON disease_assessments(flock_id);

            CREATE INDEX IF NOT EXISTS idx_assessments_user
                ON disease_assessments(user_id);

            CREATE INDEX IF NOT EXISTS idx_question_bank_stage
                ON question_bank(stage, is_active, display_order);

            CREATE INDEX IF NOT EXISTS idx_question_options_question
                ON question_options(question_id, is_active, display_order);

            CREATE INDEX IF NOT EXISTS idx_disease_question_links_question
                ON disease_question_links(question_id, is_active);

            CREATE INDEX IF NOT EXISTS idx_predictions_assessment
                ON assessment_predictions(assessment_id);

            CREATE INDEX IF NOT EXISTS idx_results_assessment
                ON assessment_results(assessment_id, display_rank);

            CREATE INDEX IF NOT EXISTS idx_images_assessment
                ON assessment_images(assessment_id);

            CREATE INDEX IF NOT EXISTS idx_users_email
                ON users(email);
            """
        )

        _migrate_flock_name_constraint(connection)
        _migrate_disease_assessments(connection)
        _migrate_assessment_answers(connection)

        disease_rows = [
            ("coccidiosis", "Coccidiosis", 1),
            ("newcastle_disease", "Newcastle Disease", 2),
            ("salmonellosis", "Salmonellosis", 3),
            ("gumboro", "Gumboro (Infectious Bursal Disease)", 4),
            ("fowl_cholera", "Fowl Cholera", 5),
        ]

        connection.executemany(
            """
            INSERT OR IGNORE INTO diseases (
                disease_code,
                disease_name,
                display_order
            )
            VALUES (?, ?, ?)
            """,
            disease_rows,
        )

    # Seed questions after the database schema is ready.
    # Local imports prevent circular imports.
    from services.question_service import (
        seed_preliminary_questions,
        seed_follow_up_questions,
    )

    with get_db_connection(db_path) as connection:
        columns = _get_columns(connection, "question_bank")

        if "priority_level" not in columns:
            connection.execute(
                """
                ALTER TABLE question_bank
                ADD COLUMN priority_level TEXT
                """
            )

    seed_preliminary_questions(db_path)
    seed_follow_up_questions(db_path)

    print("LayerCare database initialized successfully.")


# ============================================================
# BASIC DATABASE TESTS
# ============================================================

def test_db_connection(db_path=None):
    """Check whether SQLite can execute a simple query."""
    with get_db_connection(db_path) as connection:
        result = connection.execute(
            "SELECT sqlite_version() AS version"
        ).fetchone()

        return result["version"]


def test_assessment_schema(db_path=None):
    """
    Verify the assessment tables, five supported diseases,
    master assessment relationships, and wide answer columns.
    """
    required_tables = [
        "diseases",
        "question_bank",
        "question_options",
        "disease_question_links",
        "disease_assessments",
        "assessment_answers",
        "assessment_predictions",
        "assessment_results",
        "assessment_images",
    ]

    with get_db_connection(db_path) as connection:
        existing_tables = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }

        disease_count = connection.execute(
            "SELECT COUNT(*) AS count FROM diseases"
        ).fetchone()["count"]

        missing_tables = [
            table for table in required_tables
            if table not in existing_tables
        ]

        answer_columns = _get_columns(
            connection,
            "assessment_answers",
        )

        assessment_columns = _get_columns(
            connection,
            "disease_assessments",
        )

        required_answer_columns = {
            "assessment_id",
            "final_disease",
            "legacy_answers_json",
            *SYMPTOM_COLUMNS.values(),
        }

        required_preliminary_columns = {
            "bird_age_weeks",
            "total_birds",
            "affected_birds",
            "deaths",
            "vaccination_history",
            "preliminary_answers_json",
        }

        missing_answer_columns = sorted(
            required_answer_columns - answer_columns
        )

        missing_preliminary_columns = sorted(
            required_preliminary_columns - assessment_columns
        )

        return {
            "database_version": test_db_connection(db_path),
            "assessment_tables_ready": not missing_tables,
            "missing_tables": missing_tables,
            "disease_count": disease_count,
            "wide_answers_ready": not missing_answer_columns,
            "missing_answer_columns": missing_answer_columns,
            "preliminary_assessment_ready":
                not missing_preliminary_columns,
            "missing_preliminary_columns":
                missing_preliminary_columns,
            "symptom_column_count": len(SYMPTOM_COLUMNS),
        }


def test_visitor_analytics_schema(db_path=None):
    """
    Verify that aggregate page-view analytics storage is ready.
    """
    with get_db_connection(db_path) as connection:
        existing_tables = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }

        table_exists = "page_view_counts" in existing_tables

        if not table_exists:
            return {
                "visitor_analytics_ready": False,
                "table_exists": False,
                "missing_columns": [
                    "page_path",
                    "view_date",
                    "view_count",
                ],
            }

        columns = _get_columns(
            connection,
            "page_view_counts",
        )

        required_columns = {
            "id",
            "page_path",
            "view_date",
            "view_count",
            "created_at",
            "updated_at",
        }

        missing_columns = sorted(
            required_columns - columns
        )

        unique_constraint_exists = False

        indexes = connection.execute(
            "PRAGMA index_list(page_view_counts)"
        ).fetchall()

        for index in indexes:
            if index["unique"]:
                index_columns = connection.execute(
                    f"PRAGMA index_info('{index['name']}')"
                ).fetchall()

                indexed_columns = [
                    row["name"] for row in index_columns
                ]

                if indexed_columns == [
                    "page_path",
                    "view_date",
                ]:
                    unique_constraint_exists = True
                    break

        return {
            "visitor_analytics_ready": (
                not missing_columns
                and unique_constraint_exists
            ),
            "table_exists": table_exists,
            "missing_columns": missing_columns,
            "unique_page_date_constraint":
                unique_constraint_exists,
        }