
from flask import Blueprint, jsonify, request, session
from functools import wraps

from database import get_db_connection


vaccination_bp = Blueprint(
    "vaccinations",
    __name__,
    url_prefix="/api/vaccinations"
)


# ============================================================
# AUTH HELPER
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
# VALIDATION & SERIALIZATION
# ============================================================

ALLOWED_DISEASES = {
    "Newcastle Disease",
    "Gumboro Disease",
    "Salmonellosis",
    "Fowl Cholera",
    "Coccidiosis"
}

ALLOWED_METHODS = {
    "Drinking water",
    "Eye drop",
    "Nasal drop",
    "Injection",
    "Spray",
    "Wing web",
    "Other"
}


def validate_vaccination_data(data, partial=False):

    if not isinstance(data, dict):
        return "Request body must be a JSON object."

    if not partial or "administration_date" in data:
        if not data.get("administration_date"):
            return "Administration date is required."

    if not partial or "disease" in data:
        if data.get("disease") not in ALLOWED_DISEASES:
            return "A valid disease is required."

    if not partial or "vaccine_name" in data:
        if (
            not data.get("vaccine_name")
            or not str(data["vaccine_name"]).strip()
        ):
            return "Vaccine name is required."

    if not partial or "birds_vaccinated" in data:
        birds = data.get("birds_vaccinated")

        if (
            not isinstance(birds, int)
            or isinstance(birds, bool)
            or birds < 1
        ):
            return "Number of birds vaccinated must be at least 1."

    if not partial or "administration_method" in data:
        if data.get("administration_method") not in ALLOWED_METHODS:
            return "A valid administration method is required."

    # A flock must be selected when creating a new record.
    if not partial or "flock_id" in data:

        flock_id = data.get("flock_id")

        if (
            not isinstance(flock_id, int)
            or isinstance(flock_id, bool)
            or flock_id < 1
        ):
            return "Please select a valid registered flock."

    return None


def serialize_vaccination(row):

    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "administration_date": row["administration_date"],
        "flock_id": row["flock_id"],
        "flock_name": row["flock_name"],
        "disease": row["disease"],
        "vaccine_name": row["vaccine_name"],
        "birds_vaccinated": row["birds_vaccinated"],
        "administration_method": row["administration_method"],
        "batch_number": row["batch_number"],
        "administered_by": row["administered_by"],
        "next_scheduled_date": row["next_scheduled_date"],
        "notes": row["notes"],
        "created_at": row["created_at"],
    }


# ============================================================
# SHARED VACCINATION QUERY
# ============================================================

def get_vaccination_query():

    return """
        SELECT
            v.*,
            f.name AS flock_name

        FROM vaccinations v

        LEFT JOIN flocks f
            ON f.id = v.flock_id
            AND f.user_id = v.user_id
    """


# ============================================================
# GET ALL VACCINATIONS
# ============================================================

@vaccination_bp.get("")
@login_required
def get_vaccinations():

    user_id = session["user_id"]

    search = request.args.get("search", "").strip()
    disease = request.args.get("disease", "").strip()

    query = get_vaccination_query() + """
        WHERE v.user_id = ?
    """

    params = [user_id]

    if search:

        query += """
            AND (
                v.vaccine_name LIKE ?
                OR v.disease LIKE ?
                OR v.notes LIKE ?
                OR v.administered_by LIKE ?
                OR f.name LIKE ?
            )
        """

        like = f"%{search}%"

        params.extend([
            like,
            like,
            like,
            like,
            like
        ])

    if disease:

        query += " AND v.disease = ?"
        params.append(disease)

    query += """
        ORDER BY
            v.administration_date DESC,
            v.id DESC
    """

    with get_db_connection() as connection:

        rows = connection.execute(
            query,
            params
        ).fetchall()

    return jsonify({
        "status": "success",
        "count": len(rows),
        "data": [
            serialize_vaccination(row)
            for row in rows
        ]
    }), 200


# ============================================================
# CREATE A VACCINATION
# ============================================================

@vaccination_bp.post("")
@login_required
def create_vaccination():

    user_id = session["user_id"]

    data = request.get_json(silent=True)

    if data is None:
        return jsonify({
            "status": "error",
            "message": "JSON body is required."
        }), 400

    error = validate_vaccination_data(data)

    if error:
        return jsonify({
            "status": "error",
            "message": error
        }), 400

    administration_date = data["administration_date"]
    flock_id = data["flock_id"]
    disease = data["disease"]
    vaccine_name = data["vaccine_name"].strip()
    birds_vaccinated = data["birds_vaccinated"]
    administration_method = data["administration_method"]

    batch_number = data.get("batch_number")
    administered_by = data.get("administered_by")
    next_scheduled_date = data.get("next_scheduled_date") or None
    notes = data.get("notes")

    try:

        with get_db_connection() as connection:

            # Verify that the flock belongs to the logged-in farmer.
            flock = connection.execute(
                """
                SELECT id
                FROM flocks
                WHERE id = ? AND user_id = ?
                """,
                (flock_id, user_id)
            ).fetchone()

            if flock is None:
                return jsonify({
                    "status": "error",
                    "message": "The selected flock does not belong to you."
                }), 400

            cursor = connection.execute(
                """
                INSERT INTO vaccinations (
                    user_id,
                    administration_date,
                    flock_id,
                    disease,
                    vaccine_name,
                    birds_vaccinated,
                    administration_method,
                    batch_number,
                    administered_by,
                    next_scheduled_date,
                    notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    administration_date,
                    flock_id,
                    disease,
                    vaccine_name,
                    birds_vaccinated,
                    administration_method,
                    batch_number,
                    administered_by,
                    next_scheduled_date,
                    notes
                )
            )

            record_id = cursor.lastrowid

            row = connection.execute(
                get_vaccination_query() + """
                    WHERE v.id = ? AND v.user_id = ?
                """,
                (record_id, user_id)
            ).fetchone()

        return jsonify({
            "status": "success",
            "message": "Vaccination record created successfully.",
            "data": serialize_vaccination(row)
        }), 201

    except Exception as exc:

        return jsonify({
            "status": "error",
            "message": f"Database error: {exc}"
        }), 500


# ============================================================
# GET ONE VACCINATION
# ============================================================

@vaccination_bp.get("/<int:record_id>")
@login_required
def get_vaccination(record_id):

    user_id = session["user_id"]

    with get_db_connection() as connection:

        row = connection.execute(
            get_vaccination_query() + """
                WHERE v.id = ? AND v.user_id = ?
            """,
            (record_id, user_id)
        ).fetchone()

    if row is None:

        return jsonify({
            "status": "error",
            "message": "Record not found."
        }), 404

    return jsonify({
        "status": "success",
        "data": serialize_vaccination(row)
    }), 200


# ============================================================
# UPDATE A VACCINATION
# ============================================================

@vaccination_bp.route(
    "/<int:record_id>",
    methods=["PUT", "PATCH"]
)
@login_required
def update_vaccination(record_id):

    user_id = session["user_id"]

    data = request.get_json(silent=True)

    if data is None:
        return jsonify({
            "status": "error",
            "message": "JSON body is required."
        }), 400

    if not data:
        return jsonify({
            "status": "error",
            "message": "Provide at least one field to update."
        }), 400

    allowed = {
        "administration_date",
        "flock_id",
        "disease",
        "vaccine_name",
        "birds_vaccinated",
        "administration_method",
        "batch_number",
        "administered_by",
        "next_scheduled_date",
        "notes"
    }

    unknown = set(data.keys()) - allowed

    if unknown:
        return jsonify({
            "status": "error",
            "message": "Unknown fields: " + ", ".join(sorted(unknown))
        }), 400

    error = validate_vaccination_data(data, partial=True)

    if error:
        return jsonify({
            "status": "error",
            "message": error
        }), 400

    try:

        with get_db_connection() as connection:

            existing = connection.execute(
                """
                SELECT id
                FROM vaccinations
                WHERE id = ? AND user_id = ?
                """,
                (record_id, user_id)
            ).fetchone()

            if existing is None:
                return jsonify({
                    "status": "error",
                    "message": "Record not found."
                }), 404

            # Verify ownership if the flock is being changed.
            if "flock_id" in data:

                flock = connection.execute(
                    """
                    SELECT id
                    FROM flocks
                    WHERE id = ? AND user_id = ?
                    """,
                    (data["flock_id"], user_id)
                ).fetchone()

                if flock is None:
                    return jsonify({
                        "status": "error",
                        "message": "The selected flock does not belong to you."
                    }), 400

            fields = list(data.keys())

            assignments = ", ".join(
                f"{field} = ?"
                for field in fields
            )

            values = [data[field] for field in fields]

            connection.execute(
                f"""
                UPDATE vaccinations
                SET {assignments}
                WHERE id = ? AND user_id = ?
                """,
                (*values, record_id, user_id)
            )

            row = connection.execute(
                get_vaccination_query() + """
                    WHERE v.id = ? AND v.user_id = ?
                """,
                (record_id, user_id)
            ).fetchone()

        return jsonify({
            "status": "success",
            "message": "Vaccination record updated successfully.",
            "data": serialize_vaccination(row)
        }), 200

    except Exception as exc:

        return jsonify({
            "status": "error",
            "message": f"Database error: {exc}"
        }), 500


# ============================================================
# DELETE A VACCINATION
# ============================================================

@vaccination_bp.delete("/<int:record_id>")
@login_required
def delete_vaccination(record_id):

    user_id = session["user_id"]

    with get_db_connection() as connection:

        existing = connection.execute(
            """
            SELECT id
            FROM vaccinations
            WHERE id = ? AND user_id = ?
            """,
            (record_id, user_id)
        ).fetchone()

        if existing is None:
            return jsonify({
                "status": "error",
                "message": "Record not found."
            }), 404

        connection.execute(
            """
            DELETE FROM vaccinations
            WHERE id = ? AND user_id = ?
            """,
            (record_id, user_id)
        )

    return jsonify({
        "status": "success",
        "message": "Vaccination record deleted successfully."
    }), 200
