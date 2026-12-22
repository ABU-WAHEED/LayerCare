from flask import Blueprint, jsonify, request, session
from functools import wraps
import sqlite3

from database import get_db_connection


flock_bp = Blueprint("flocks", __name__, url_prefix="/api/flocks")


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

def validate_flock_data(data, partial=False):
    if not isinstance(data, dict):
        return "Request body must be a JSON object."

    if not partial or "name" in data:
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            return "Flock name is required."
        if len(name.strip()) > 100:
            return "Flock name must not exceed 100 characters."

    if not partial or "bird_count" in data:
        bird_count = data.get("bird_count")
        if isinstance(bird_count, bool) or not isinstance(bird_count, int):
            return "Bird count must be a whole number."
        if bird_count < 0:
            return "Bird count cannot be negative."

    if "age_weeks" in data and data["age_weeks"] is not None:
        age = data["age_weeks"]
        if not isinstance(age, (int, float)) or age < 0:
            return "Age in weeks must be a non-negative number."

    if "status" in data and data["status"] is not None:
        allowed = {"Active", "Sold", "Culled", "Inactive"}
        if data["status"] not in allowed:
            return f"Status must be one of: {', '.join(sorted(allowed))}."

    return None


def serialize_flock(row):
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "name": row["name"],
        "bird_count": row["bird_count"],
        "age_weeks": row["age_weeks"],
        "purpose": row["purpose"],
        "acquired_date": row["acquired_date"],
        "status": row["status"],
        "notes": row["notes"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


# ============================================================
# GET ALL FLOCKS (only current user's flocks)
# ============================================================

@flock_bp.get("")
@login_required
def get_flocks():
    user_id = session["user_id"]
    search = request.args.get("search", "").strip()

    query = "SELECT * FROM flocks WHERE user_id = ?"
    params = [user_id]

    if search:
        query += " AND name LIKE ?"
        params.append(f"%{search}%")

    query += " ORDER BY created_at DESC, id DESC"

    with get_db_connection() as connection:
        rows = connection.execute(query, params).fetchall()

    return jsonify({
        "status": "success",
        "count": len(rows),
        "data": [serialize_flock(row) for row in rows]
    }), 200


# ============================================================
# CREATE A FLOCK
# ============================================================

@flock_bp.post("")
@login_required
def create_flock():
    user_id = session["user_id"]
    data = request.get_json(silent=True)

    if data is None:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    error = validate_flock_data(data)
    if error:
        return jsonify({"status": "error", "message": error}), 400

    name = data["name"].strip()
    bird_count = data.get("bird_count", 0)
    age_weeks = data.get("age_weeks", 0)
    purpose = data.get("purpose")
    acquired_date = data.get("acquired_date")
    status = data.get("status", "Active")
    notes = data.get("notes")

    try:
        with get_db_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO flocks (
                    user_id, name, bird_count, age_weeks,
                    purpose, acquired_date, status, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, name, bird_count, age_weeks,
                 purpose, acquired_date, status, notes),
            )
            flock_id = cursor.lastrowid

            row = connection.execute(
                "SELECT * FROM flocks WHERE id = ? AND user_id = ?",
                (flock_id, user_id),
            ).fetchone()

        return jsonify({
            "status": "success",
            "message": "Flock created successfully.",
            "data": serialize_flock(row)
        }), 201

    except sqlite3.IntegrityError:
        return jsonify({
            "status": "error",
            "message": "A flock with that name already exists in your account."
        }), 409


# ============================================================
# GET ONE FLOCK
# ============================================================

@flock_bp.get("/<int:flock_id>")
@login_required
def get_flock(flock_id):
    user_id = session["user_id"]

    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT * FROM flocks WHERE id = ? AND user_id = ?",
            (flock_id, user_id),
        ).fetchone()

    if row is None:
        return jsonify({"status": "error", "message": "Flock not found."}), 404

    return jsonify({
        "status": "success",
        "data": serialize_flock(row)
    }), 200


# ============================================================
# UPDATE A FLOCK
# ============================================================

@flock_bp.route("/<int:flock_id>", methods=["PUT", "PATCH"])
@login_required
def update_flock(flock_id):
    user_id = session["user_id"]
    data = request.get_json(silent=True)

    if data is None:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    if not data:
        return jsonify({"status": "error", "message": "Provide at least one field to update."}), 400

    allowed = {"name", "bird_count", "age_weeks", "purpose",
               "acquired_date", "status", "notes"}
    unknown = set(data.keys()) - allowed
    if unknown:
        return jsonify({
            "status": "error",
            "message": "Unknown fields: " + ", ".join(sorted(unknown))
        }), 400

    error = validate_flock_data(data, partial=True)
    if error:
        return jsonify({"status": "error", "message": error}), 400

    fields = list(data.keys())
    assignments = ", ".join(f"{f} = ?" for f in fields)
    values = [data[f] for f in fields]

    try:
        with get_db_connection() as connection:
            existing = connection.execute(
                "SELECT id FROM flocks WHERE id = ? AND user_id = ?",
                (flock_id, user_id),
            ).fetchone()

            if existing is None:
                return jsonify({"status": "error", "message": "Flock not found."}), 404

            connection.execute(
                f"""
                UPDATE flocks
                SET {assignments}, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """,
                (*values, flock_id, user_id),
            )

            row = connection.execute(
                "SELECT * FROM flocks WHERE id = ? AND user_id = ?",
                (flock_id, user_id),
            ).fetchone()

        return jsonify({
            "status": "success",
            "message": "Flock updated successfully.",
            "data": serialize_flock(row)
        }), 200

    except sqlite3.IntegrityError:
        return jsonify({
            "status": "error",
            "message": "A flock with that name already exists in your account."
        }), 409


# ============================================================
# DELETE A FLOCK
# ============================================================

@flock_bp.delete("/<int:flock_id>")
@login_required
def delete_flock(flock_id):
    user_id = session["user_id"]

    with get_db_connection() as connection:
        existing = connection.execute(
            "SELECT id FROM flocks WHERE id = ? AND user_id = ?",
            (flock_id, user_id),
        ).fetchone()

        if existing is None:
            return jsonify({"status": "error", "message": "Flock not found."}), 404

        connection.execute(
            "DELETE FROM flocks WHERE id = ? AND user_id = ?",
            (flock_id, user_id),
        )

    return jsonify({
        "status": "success",
        "message": "Flock deleted successfully."
    }), 200