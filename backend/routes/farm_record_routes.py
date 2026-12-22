from flask import Blueprint, jsonify, request, session
from functools import wraps
import sqlite3

from database import get_db_connection


farm_record_bp = Blueprint(
    "farm_records",
    __name__,
    url_prefix="/api/farm-records"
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

ALLOWED_ACTIVITIES = {
    "Egg Production", "Feed Consumption", "Mortality",
    "Water Consumption", "Medication", "Vaccination",
    "Cleaning", "Expense", "Sales", "Other"
}

ALLOWED_UNITS = {
    "eggs", "kg", "bags", "litres", "birds", "packs", "units", "naira", ""
}


def validate_farm_record_data(data, partial=False):
    if not isinstance(data, dict):
        return "Request body must be a JSON object."

    if not partial or "record_date" in data:
        if not data.get("record_date"):
            return "Record date is required."

    if not partial or "activity" in data:
        activity = data.get("activity")
        if not activity or activity not in ALLOWED_ACTIVITIES:
            return "A valid activity is required."

    if "quantity" in data and data["quantity"] is not None:
        try:
            qty = float(data["quantity"])
            if qty < 0:
                return "Quantity cannot be negative."
        except (TypeError, ValueError):
            return "Quantity must be a number."

    if "amount_ngn" in data and data["amount_ngn"] is not None:
        try:
            amt = float(data["amount_ngn"])
            if amt < 0:
                return "Amount cannot be negative."
        except (TypeError, ValueError):
            return "Amount must be a number."

    if "flock_id" in data and data["flock_id"] is not None:
        if not isinstance(data["flock_id"], int) or data["flock_id"] < 1:
            return "Flock ID must be a positive integer."

    return None


def serialize_farm_record(row):
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "record_date": row["record_date"],
        "activity": row["activity"],
        "flock_id": row["flock_id"],
        "flock_name": row["flock_name"] if "flock_name" in row.keys() else None,
        "quantity": row["quantity"],
        "unit": row["unit"],
        "amount_ngn": row["amount_ngn"],
        "description": row["description"],
        "notes": row["notes"],
        "created_at": row["created_at"],
    }

# ============================================================
# GET ALL RECORDS (current user only)
# ============================================================

@farm_record_bp.get("")
@login_required
def get_farm_records():
    user_id = session["user_id"]
    search = request.args.get("search", "").strip()
    activity = request.args.get("activity", "").strip()

    query = "SELECT fr.*, f.name AS flock_name FROM farm_records fr LEFT JOIN flocks f ON fr.flock_id = f.id WHERE fr.user_id = ?"

    params = [user_id]

    if search:
        query += " AND (description LIKE ? OR notes LIKE ? OR activity LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like])

    if activity:
        query += " AND activity = ?"
        params.append(activity)

    query += " ORDER BY record_date DESC, id DESC"

    with get_db_connection() as connection:
        rows = connection.execute(query, params).fetchall()

    return jsonify({
        "status": "success",
        "count": len(rows),
        "data": [serialize_farm_record(row) for row in rows]
    }), 200


# ============================================================
# CREATE A RECORD
# ============================================================

@farm_record_bp.post("")
@login_required
def create_farm_record():
    user_id = session["user_id"]
    data = request.get_json(silent=True)

    if data is None:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    error = validate_farm_record_data(data)
    if error:
        return jsonify({"status": "error", "message": error}), 400

    record_date = data["record_date"]
    activity = data["activity"]
    quantity = float(data.get("quantity", 0))
    unit = data.get("unit") or None
    amount_ngn = float(data.get("amount_ngn", 0))
    description = data.get("description") or ""
    notes = data.get("notes") or None
    flock_id = data.get("flock_id")

    # Optional: verify the flock belongs to this user
    if flock_id is not None:
        with get_db_connection() as connection:
            flock = connection.execute(
                "SELECT id FROM flocks WHERE id = ? AND user_id = ?",
                (flock_id, user_id),
            ).fetchone()
            if flock is None:
                return jsonify({
                    "status": "error",
                    "message": "The selected flock does not exist or does not belong to you."
                }), 400

    try:
        with get_db_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO farm_records (
                    user_id, record_date, activity, flock_id,
                    quantity, unit, amount_ngn, description, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, record_date, activity, flock_id,
                 quantity, unit, amount_ngn, description, notes),
            )
            record_id = cursor.lastrowid

            row = connection.execute(
                "SELECT * FROM farm_records WHERE id = ? AND user_id = ?",
                (record_id, user_id),
            ).fetchone()

        return jsonify({
            "status": "success",
            "message": "Farm record created successfully.",
            "data": serialize_farm_record(row)
        }), 201

    except Exception as exc:
        return jsonify({"status": "error", "message": f"Database error: {exc}"}), 500


# ============================================================
# GET ONE RECORD
# ============================================================

@farm_record_bp.get("/<int:record_id>")
@login_required
def get_farm_record(record_id):
    user_id = session["user_id"]

    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT * FROM farm_records WHERE id = ? AND user_id = ?",
            (record_id, user_id),
        ).fetchone()

    if row is None:
        return jsonify({"status": "error", "message": "Record not found."}), 404

    return jsonify({
        "status": "success",
        "data": serialize_farm_record(row)
    }), 200


# ============================================================
# UPDATE A RECORD
# ============================================================

@farm_record_bp.route("/<int:record_id>", methods=["PUT", "PATCH"])
@login_required
def update_farm_record(record_id):
    user_id = session["user_id"]
    data = request.get_json(silent=True)

    if data is None:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    if not data:
        return jsonify({"status": "error", "message": "Provide at least one field to update."}), 400

    allowed = {
        "record_date", "activity", "flock_id", "quantity",
        "unit", "amount_ngn", "description", "notes"
    }
    unknown = set(data.keys()) - allowed
    if unknown:
        return jsonify({
            "status": "error",
            "message": "Unknown fields: " + ", ".join(sorted(unknown))
        }), 400

    error = validate_farm_record_data(data, partial=True)
    if error:
        return jsonify({"status": "error", "message": error}), 400

    # Optional flock ownership check
    if "flock_id" in data and data["flock_id"] is not None:
        with get_db_connection() as connection:
            flock = connection.execute(
                "SELECT id FROM flocks WHERE id = ? AND user_id = ?",
                (data["flock_id"], user_id),
            ).fetchone()
            if flock is None:
                return jsonify({
                    "status": "error",
                    "message": "The selected flock does not belong to you."
                }), 400

    fields = list(data.keys())
    assignments = ", ".join(f"{f} = ?" for f in fields)
    values = [data[f] for f in fields]

    try:
        with get_db_connection() as connection:
            existing = connection.execute(
                "SELECT id FROM farm_records WHERE id = ? AND user_id = ?",
                (record_id, user_id),
            ).fetchone()

            if existing is None:
                return jsonify({"status": "error", "message": "Record not found."}), 404

            connection.execute(
                f"""
                UPDATE farm_records
                SET {assignments}
                WHERE id = ? AND user_id = ?
                """,
                (*values, record_id, user_id),
            )

            row = connection.execute(
                "SELECT * FROM farm_records WHERE id = ? AND user_id = ?",
                (record_id, user_id),
            ).fetchone()

        return jsonify({
            "status": "success",
            "message": "Farm record updated successfully.",
            "data": serialize_farm_record(row)
        }), 200

    except Exception as exc:
        return jsonify({"status": "error", "message": f"Database error: {exc}"}), 500


# ============================================================
# DELETE A RECORD
# ============================================================

@farm_record_bp.delete("/<int:record_id>")
@login_required
def delete_farm_record(record_id):
    user_id = session["user_id"]

    with get_db_connection() as connection:
        existing = connection.execute(
            "SELECT id FROM farm_records WHERE id = ? AND user_id = ?",
            (record_id, user_id),
        ).fetchone()

        if existing is None:
            return jsonify({"status": "error", "message": "Record not found."}), 404

        connection.execute(
            "DELETE FROM farm_records WHERE id = ? AND user_id = ?",
            (record_id, user_id),
        )

    return jsonify({
        "status": "success",
        "message": "Farm record deleted successfully."
    }), 200