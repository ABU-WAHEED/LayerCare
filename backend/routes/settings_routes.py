from flask import Blueprint, jsonify, request, session, current_app
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from pathlib import Path
import uuid
import os

from database import get_db_connection
from config import UPLOAD_DIR, Config

settings_bp = Blueprint("settings", __name__, url_prefix="/api/settings")

ALLOWED_EXTENSIONS = Config.ALLOWED_IMAGE_EXTENSIONS


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({
                "status": "error",
                "message": "Authentication required."
            }), 401
        return f(*args, **kwargs)
    return decorated


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# ============================================================
# GET PROFILE
# ============================================================
@settings_bp.get("/profile")
@login_required
def get_profile():
    user_id = session["user_id"]

    with get_db_connection() as connection:
        user = connection.execute(
            """
            SELECT id, full_name, email, phone, farm_name, role,
                   profile_picture, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

    if not user:
        return jsonify({"status": "error", "message": "User not found."}), 404

    return jsonify({
        "status": "success",
        "data": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "phone": user["phone"],
            "farm_name": user["farm_name"],
            "role": user["role"],
            "profile_picture": user["profile_picture"],
            "created_at": user["created_at"],
        }
    }), 200


# ============================================================
# UPDATE PROFILE (text fields)
# ============================================================
@settings_bp.put("/profile")
@login_required
def update_profile():
    user_id = session["user_id"]
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    full_name = (data.get("full_name") or "").strip()
    phone = (data.get("phone") or "").strip() or None
    farm_name = (data.get("farm_name") or "").strip() or None

    if not full_name or len(full_name) < 2:
        return jsonify({
            "status": "error",
            "message": "Full name is required (minimum 2 characters)."
        }), 400

    try:
        with get_db_connection() as connection:
            connection.execute(
                """
                UPDATE users
                SET full_name = ?, phone = ?, farm_name = ?
                WHERE id = ?
                """,
                (full_name, phone, farm_name, user_id)
            )

            user = connection.execute(
                """
                SELECT id, full_name, email, phone, farm_name, role, profile_picture
                FROM users WHERE id = ?
                """,
                (user_id,)
            ).fetchone()

        session["user_name"] = user["full_name"]

        return jsonify({
            "status": "success",
            "message": "Profile updated successfully.",
            "data": {
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "phone": user["phone"],
                "farm_name": user["farm_name"],
                "role": user["role"],
                "profile_picture": user["profile_picture"],
            }
        }), 200

    except Exception as exc:
        return jsonify({"status": "error", "message": f"Database error: {exc}"}), 500


# ============================================================
# UPLOAD PROFILE PICTURE
# POST /api/settings/profile-picture
# ============================================================
@settings_bp.post("/profile-picture")
@login_required
def upload_profile_picture():
    user_id = session["user_id"]

    if "picture" not in request.files:
        return jsonify({"status": "error", "message": "No file provided."}), 400

    file = request.files["picture"]

    if not file or file.filename == "":
        return jsonify({"status": "error", "message": "No file selected."}), 400

    if not allowed_file(file.filename):
        return jsonify({
            "status": "error",
            "message": "Only JPG, JPEG, PNG or WEBP images are allowed."
        }), 400

    try:
        # Create folder
        target_dir = UPLOAD_DIR / "profile_pictures"
        target_dir.mkdir(parents=True, exist_ok=True)

        # Unique filename
        original = secure_filename(file.filename)
        extension = original.rsplit(".", 1)[1].lower()
        unique_name = f"user_{user_id}_{uuid.uuid4().hex[:12]}.{extension}"
        full_path = target_dir / unique_name

        file.save(full_path)

        # Relative path to store in database
        relative_path = f"profile_pictures/{unique_name}"

        with get_db_connection() as connection:
            # Optional: delete old picture file
            old = connection.execute(
                "SELECT profile_picture FROM users WHERE id = ?",
                (user_id,)
            ).fetchone()

            if old and old["profile_picture"]:
                old_file = UPLOAD_DIR / old["profile_picture"]
                if old_file.exists():
                    try:
                        old_file.unlink()
                    except Exception:
                        pass

            connection.execute(
                "UPDATE users SET profile_picture = ? WHERE id = ?",
                (relative_path, user_id)
            )

        return jsonify({
            "status": "success",
            "message": "Profile picture updated successfully.",
            "data": {
                "profile_picture": relative_path
            }
        }), 200

    except Exception as exc:
        return jsonify({"status": "error", "message": f"Upload failed: {exc}"}), 500


# ============================================================
# CHANGE PASSWORD
# ============================================================
@settings_bp.put("/password")
@login_required
def change_password():
    user_id = session["user_id"]
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    confirm_password = data.get("confirm_password") or ""

    if not current_password or not new_password:
        return jsonify({
            "status": "error",
            "message": "Current password and new password are required."
        }), 400

    if len(new_password) < 6:
        return jsonify({
            "status": "error",
            "message": "New password must be at least 6 characters."
        }), 400

    if new_password != confirm_password:
        return jsonify({
            "status": "error",
            "message": "New password and confirmation do not match."
        }), 400

    try:
        with get_db_connection() as connection:
            user = connection.execute(
                "SELECT password_hash FROM users WHERE id = ?",
                (user_id,)
            ).fetchone()

            if not user or not check_password_hash(user["password_hash"], current_password):
                return jsonify({
                    "status": "error",
                    "message": "Current password is incorrect."
                }), 401

            new_hash = generate_password_hash(new_password)
            connection.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (new_hash, user_id)
            )

        return jsonify({
            "status": "success",
            "message": "Password changed successfully."
        }), 200

    except Exception as exc:
        return jsonify({"status": "error", "message": f"Database error: {exc}"}), 500
