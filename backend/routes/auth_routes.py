from flask import Blueprint, jsonify, request, session
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import re
import secrets

from database import get_db_connection

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

# Session lifetime (hours)
SESSION_HOURS = 24


def is_valid_email(email: str) -> bool:
    pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    return bool(re.match(pattern, email))


def create_session_record(connection, user_id: int) -> str:
    """Create a new session in the database and return the token."""
    token = secrets.token_hex(32)
    now = datetime.utcnow()
    expires_at = (now + timedelta(hours=SESSION_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")

    connection.execute(
        """
        INSERT INTO sessions (user_id, session_token, created_at, last_activity, expires_at, is_active)
        VALUES (?, ?, ?, ?, ?, 1)
        """,
        (user_id, token, now_str, now_str, expires_at),
    )
    return token


def is_session_valid(connection, token: str, user_id: int) -> bool:
    """Check if the session token is still valid and not expired."""
    if not token or not user_id:
        return False

    row = connection.execute(
        """
        SELECT id, expires_at, is_active
        FROM sessions
        WHERE session_token = ? AND user_id = ?
        """,
        (token, user_id),
    ).fetchone()

    if row is None or row["is_active"] != 1:
        return False

    expires_at = datetime.strptime(row["expires_at"], "%Y-%m-%d %H:%M:%S")
    if datetime.utcnow() > expires_at:
        # Mark as inactive
        connection.execute(
            "UPDATE sessions SET is_active = 0 WHERE id = ?",
            (row["id"],),
        )
        return False

    # Update last activity
    connection.execute(
        "UPDATE sessions SET last_activity = ? WHERE id = ?",
        (datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), row["id"]),
    )
    return True


# ============================================================
# REGISTER
# ============================================================
@auth_bp.post("/register")
def register():
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    phone = (data.get("phone") or "").strip() or None
    farm_name = (data.get("farm_name") or "").strip() or None

    if not full_name or len(full_name) < 2:
        return jsonify({"status": "error", "message": "Full name is required (min 2 characters)."}), 400

    if not email or not is_valid_email(email):
        return jsonify({"status": "error", "message": "A valid email address is required."}), 400

    if not password or len(password) < 6:
        return jsonify({"status": "error", "message": "Password must be at least 6 characters."}), 400

    password_hash = generate_password_hash(password)

    try:
        with get_db_connection() as connection:
            existing = connection.execute(
                "SELECT id FROM users WHERE email = ?", (email,)
            ).fetchone()

            if existing:
                return jsonify({"status": "error", "message": "An account with this email already exists."}), 409

            cursor = connection.execute(
                """
                INSERT INTO users (full_name, email, password_hash, phone, farm_name)
                VALUES (?, ?, ?, ?, ?)
                """,
                (full_name, email, password_hash, phone, farm_name),
            )
            user_id = cursor.lastrowid

            user = connection.execute(
                """
                SELECT id, full_name, email, phone, farm_name, role, created_at
                FROM users WHERE id = ?
                """,
                (user_id,),
            ).fetchone()

        return jsonify({
            "status": "success",
            "message": "Account created successfully.",
            "data": {
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "phone": user["phone"],
                "farm_name": user["farm_name"],
                "role": user["role"],
            }
        }), 201

    except Exception as exc:
        return jsonify({"status": "error", "message": f"Database error: {exc}"}), 500


# ============================================================
# LOGIN
# ============================================================
@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"status": "error", "message": "JSON body is required."}), 400

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"status": "error", "message": "Email and password are required."}), 400

    try:
        with get_db_connection() as connection:
            user = connection.execute(
                "SELECT * FROM users WHERE email = ?", (email,)
            ).fetchone()

            if user is None or not check_password_hash(user["password_hash"], password):
                return jsonify({"status": "error", "message": "Invalid email or password."}), 401

            # Create session record in database
            token = create_session_record(connection, user["id"])

            # Store in Flask session
            session["user_id"] = user["id"]
            session["user_email"] = user["email"]
            session["user_name"] = user["full_name"]
            session["session_token"] = token

        return jsonify({
            "status": "success",
            "message": "Login successful.",
            "data": {
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "phone": user["phone"],
                "farm_name": user["farm_name"],
                "role": user["role"],
            }
        }), 200

    except Exception as exc:
        return jsonify({"status": "error", "message": f"Database error: {exc}"}), 500


# ============================================================
# LOGOUT
# ============================================================
@auth_bp.post("/logout")
def logout():
    token = session.get("session_token")
    user_id = session.get("user_id")

    if token and user_id:
        with get_db_connection() as connection:
            connection.execute(
                "UPDATE sessions SET is_active = 0 WHERE session_token = ? AND user_id = ?",
                (token, user_id),
            )

    session.clear()
    return jsonify({
        "status": "success",
        "message": "Logged out successfully."
    }), 200


# ============================================================
# CURRENT USER (also checks session expiry)
# ============================================================
@auth_bp.get("/me")
def current_user():
    user_id = session.get("user_id")
    token = session.get("session_token")

    if not user_id or not token:
        return jsonify({"status": "error", "message": "Not authenticated."}), 401

    with get_db_connection() as connection:
        # Check session is still valid
        if not is_session_valid(connection, token, user_id):
            session.clear()
            return jsonify({
                "status": "error",
                "message": "Session expired. Please log in again."
            }), 401

        user = connection.execute(
            """
            SELECT id, full_name, email, phone, farm_name, role, created_at
            FROM users WHERE id = ?
            """,
            (user_id,),
        ).fetchone()

    if user is None:
        session.clear()
        return jsonify({"status": "error", "message": "User not found."}), 401

    return jsonify({
        "status": "success",
        "data": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "phone": user["phone"],
            "farm_name": user["farm_name"],
            "role": user["role"],
        }
    }), 200