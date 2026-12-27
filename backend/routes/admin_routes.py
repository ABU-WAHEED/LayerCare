import os
import secrets

from werkzeug.security import (
    check_password_hash,
    generate_password_hash
)

from functools import wraps

from flask import (
    Blueprint,
    jsonify,
    request,
    session,
    g
)

from database import get_db_connection

from routes.auth_routes import (
    create_session_record,
    is_session_valid,
    is_valid_email
)

from services.admin_dashboard_service import (
    get_dashboard_overview
)

from services.admin_visitor_service import (
    get_visitor_analytics_overview,
    get_visitor_page_statistics,
    get_visitor_daily_trends
)

from services.admin_user_service import (
    get_registered_users,
    get_registered_user_details
)

from services.admin_assessment_service import (
    get_assessment_analytics_overview,
    get_assessment_disease_distribution,
    get_assessment_daily_trends
)

from services.admin_flock_service import (
    get_flock_analytics_overview,
    get_flock_purpose_distribution,
    get_flock_size_statistics,
    get_flock_registration_trends
)

from services.admin_settings_service import (
    get_admin_profile,
    update_admin_name,
    update_admin_email,
    update_admin_phone,
    update_admin_password
)

admin_bp = Blueprint(
    "admin",
    __name__,
    url_prefix="/api/admin"
)


# ============================================================
# ADMINISTRATOR REGISTRATION
# ============================================================

@admin_bp.post("/register")
def register_admin():
    """
    Create an administrator account using a private setup key.
    Multiple administrator accounts are permitted.
    """

    setup_key = os.environ.get("ADMIN_SETUP_KEY", "")

    if len(setup_key) < 32:
        return jsonify({
            "status": "error",
            "message": "Administrator registration is not currently enabled."
        }), 503

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON request body is required."
        }), 400

    submitted_key = request.headers.get("X-Admin-Setup-Token", "")

    if not isinstance(submitted_key, str) or not secrets.compare_digest(
        submitted_key, setup_key
    ):
        return jsonify({
            "status": "error",
            "message": "The administrator setup key is invalid."
        }), 403

    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password")
    confirm_password = data.get("confirm_password")

    if not isinstance(full_name, str):
        return jsonify({
            "status": "error",
            "message": "Enter a valid full name."
        }), 400

    full_name = full_name.strip()

    if not 2 <= len(full_name) <= 100:
        return jsonify({
            "status": "error",
            "message": "Full name must contain between 2 and 100 characters."
        }), 400

    if not isinstance(email, str):
        return jsonify({
            "status": "error",
            "message": "Enter a valid email address."
        }), 400

    email = email.strip().lower()

    if len(email) > 254 or not is_valid_email(email):
        return jsonify({
            "status": "error",
            "message": "Enter a valid email address."
        }), 400

    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return jsonify({
            "status": "error",
            "message": "Password must contain between 12 and 128 characters."
        }), 400

    if not isinstance(confirm_password, str) or password != confirm_password:
        return jsonify({
            "status": "error",
            "message": "The passwords do not match."
        }), 400

    password_hash = generate_password_hash(password)

    try:
        with get_db_connection() as connection:

            connection.execute("BEGIN IMMEDIATE")

            existing_email = connection.execute(
                """
                SELECT id
                FROM users
                WHERE LOWER(email) = ?
                LIMIT 1
                """,
                (email,)
            ).fetchone()

            if existing_email is not None:
                return jsonify({
                    "status": "error",
                    "message": "An account with this email address already exists."
                }), 409

            cursor = connection.execute(
                """
                INSERT INTO users (
                    full_name,
                    email,
                    password_hash,
                    role
                )
                VALUES (?, ?, ?, 'admin')
                """,
                (full_name, email, password_hash)
            )

            admin_id = cursor.lastrowid

        return jsonify({
            "status": "success",
            "message": "Administrator account created successfully.",
            "data": {
                "id": admin_id,
                "full_name": full_name,
                "email": email,
                "role": "admin"
            }
        }), 201

    except Exception:
        return jsonify({
            "status": "error",
            "message": "Unable to create the administrator account."
        }), 500

# ============================================================
# ADMIN SESSION VALIDATION
# ============================================================

def get_valid_admin_user(connection):
    """
    Validate the current browser session and confirm
    that its associated account is an administrator.
    """

    user_id = session.get("user_id")
    token = session.get("session_token")

    if not user_id or not token:
        return None

    if not is_session_valid(connection, token, user_id):
        session.clear()
        return None

    user = connection.execute(
        """
        SELECT id, full_name, email, role
        FROM users
        WHERE id = ?
        """,
        (user_id,)
    ).fetchone()

    if user is None or user["role"] != "admin":

        connection.execute(
            """
            UPDATE sessions
            SET is_active = 0
            WHERE session_token = ?
            AND user_id = ?
            """,
            (token, user_id)
        )

        session.clear()
        return None

    return user


# ============================================================
# ADMIN AUTHORIZATION DECORATOR
# ============================================================

def admin_required(view_function):
    """
    Protect an endpoint so only authenticated administrators
    with valid, active database sessions can access it.
    """

    @wraps(view_function)
    def decorated_function(*args, **kwargs):

        user_id = session.get("user_id")
        token = session.get("session_token")

        if not user_id or not token:
            return jsonify({
                "status": "error",
                "message": "Administrator authentication required."
            }), 401

        try:
            with get_db_connection() as connection:

                if not is_session_valid(
                    connection,
                    token,
                    user_id
                ):
                    session.clear()

                    return jsonify({
                        "status": "error",
                        "message": (
                            "Session expired or invalid. "
                            "Please log in again."
                        )
                    }), 401

                user = connection.execute(
                    """
                    SELECT id, full_name, email, role
                    FROM users
                    WHERE id = ?
                    """,
                    (user_id,)
                ).fetchone()

                if user is None:
                    session.clear()

                    return jsonify({
                        "status": "error",
                        "message": "User account not found."
                    }), 401

                if user["role"] != "admin":
                    return jsonify({
                        "status": "error",
                        "message": (
                            "You do not have administrator permission."
                        )
                    }), 403

                g.admin_user = dict(user)

            return view_function(*args, **kwargs)

        except Exception:
            return jsonify({
                "status": "error",
                "message": (
                    "Unable to verify administrator permissions."
                )
            }), 500

    return decorated_function


# ============================================================
# ADMIN LOGIN
# ============================================================

@admin_bp.post("/login")
def admin_login():

    data = request.get_json(silent=True)

    if not data:
        return jsonify({
            "status": "error",
            "message": "JSON body is required."
        }), 400

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({
            "status": "error",
            "message": "Email and password are required."
        }), 400

    try:
        with get_db_connection() as connection:

            user = connection.execute(
                """
                SELECT
                    id,
                    full_name,
                    email,
                    password_hash,
                    role
                FROM users
                WHERE email = ?
                """,
                (email,)
            ).fetchone()

            if user is None:
                return jsonify({
                    "status": "error",
                    "message": "Invalid email or password."
                }), 401

            if not check_password_hash(
                user["password_hash"],
                password
            ):
                return jsonify({
                    "status": "error",
                    "message": "Invalid email or password."
                }), 401

            if user["role"] != "admin":
                return jsonify({
                    "status": "error",
                    "message": "Administrator access is required."
                }), 403

            old_token = session.get("session_token")
            old_user_id = session.get("user_id")

            if old_token and old_user_id:
                connection.execute(
                    """
                    UPDATE sessions
                    SET is_active = 0
                    WHERE session_token = ?
                    AND user_id = ?
                    """,
                    (old_token, old_user_id)
                )

            session.clear()

            token = create_session_record(
                connection,
                user["id"]
            )

            session["user_id"] = user["id"]
            session["user_email"] = user["email"]
            session["user_name"] = user["full_name"]
            session["session_token"] = token
            session["user_role"] = "admin"

        return jsonify({
            "status": "success",
            "message": "Administrator login successful.",
            "data": {
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "role": user["role"]
            }
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "An error occurred while processing "
                "administrator login."
            )
        }), 500


# ============================================================
# CHECK ADMIN SESSION
# ============================================================

@admin_bp.get("/session")
@admin_required
def check_admin_session():

    user = g.admin_user

    return jsonify({
        "status": "success",
        "authenticated": True,
        "message": "Valid administrator session.",
        "data": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role": user["role"]
        }
    }), 200


# ============================================================
# ADMIN ACCESS CHECK
# ============================================================

@admin_bp.get("/access-check")
@admin_required
def admin_access_check():

    user = g.admin_user

    return jsonify({
        "status": "success",
        "message": "Administrator access granted.",
        "admin": {
            "id": user["id"],
            "name": user["full_name"],
            "email": user["email"],
            "role": user["role"]
        }
    }), 200


# ============================================================
# ADMIN DASHBOARD OVERVIEW
# ============================================================

@admin_bp.get("/dashboard/overview")
@admin_required
def admin_dashboard_overview():

    try:
        dashboard_data = get_dashboard_overview()

        return jsonify({
            "status": "success",
            "message": "Dashboard overview retrieved successfully.",
            "data": dashboard_data
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve administrator dashboard data."
            )
        }), 500


# ============================================================
# REGISTERED USER MANAGEMENT
# ============================================================

@admin_bp.get("/users")
@admin_required
def admin_registered_users():

    search_query = request.args.get("search", "")
    role = request.args.get("role", "")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")

    try:
        users_data = get_registered_users(
            search_query=search_query,
            role=role,
            start_date=start_date,
            end_date=end_date
        )

        return jsonify({
            "status": "success",
            "message": (
                "Registered users retrieved successfully."
            ),
            "data": users_data
        }), 200

    except ValueError as error:

        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:

        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve registered users."
            )
        }), 500


@admin_bp.get("/users/<int:user_id>")
@admin_required
def admin_registered_user_details(user_id):

    try:
        user = get_registered_user_details(user_id)

        if user is None:
            return jsonify({
                "status": "error",
                "message": "Registered user not found."
            }), 404

        return jsonify({
            "status": "success",
            "message": (
                "User details retrieved successfully."
            ),
            "data": user
        }), 200

    except Exception:

        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve user details."
            )
        }), 500


# ============================================================
# VISITOR ANALYTICS OVERVIEW
# ============================================================

@admin_bp.get("/visitors/overview")
@admin_required
def admin_visitor_analytics_overview():

    try:
        analytics_data = get_visitor_analytics_overview()

        return jsonify({
            "status": "success",
            "message": (
                "Visitor analytics overview retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve visitor analytics overview."
            )
        }), 500


# ============================================================
# VISITOR PAGE STATISTICS
# ============================================================

@admin_bp.get("/visitors/pages")
@admin_required
def admin_visitor_page_statistics():

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")

    try:
        analytics_data = get_visitor_page_statistics(
            start_date=start_date,
            end_date=end_date
        )

        return jsonify({
            "status": "success",
            "message": (
                "Page-view statistics retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve page-view statistics."
            )
        }), 500


# ============================================================
# DAILY VISITOR TRENDS
# ============================================================

@admin_bp.get("/visitors/trends")
@admin_required
def admin_visitor_daily_trends():

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")

    try:
        analytics_data = get_visitor_daily_trends(
            start_date=start_date,
            end_date=end_date
        )

        return jsonify({
            "status": "success",
            "message": (
                "Daily page-view trends retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve daily page-view trends."
            )
        }), 500


# ============================================================
# ASSESSMENT ANALYTICS OVERVIEW
# ============================================================

@admin_bp.get("/assessments/overview")
@admin_required
def admin_assessment_analytics_overview():

    try:
        analytics_data = get_assessment_analytics_overview()

        return jsonify({
            "status": "success",
            "message": (
                "Assessment analytics overview retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve assessment analytics overview."
            )
        }), 500


# ============================================================
# ASSESSMENT DISEASE DISTRIBUTION
# ============================================================

@admin_bp.get("/assessments/disease-distribution")
@admin_required
def admin_assessment_disease_distribution():

    try:
        analytics_data = get_assessment_disease_distribution()

        return jsonify({
            "status": "success",
            "message": (
                "Disease assessment distribution retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve disease assessment distribution."
            )
        }), 500


# ============================================================
# DAILY ASSESSMENT TRENDS
# ============================================================

@admin_bp.get("/assessments/trends")
@admin_required
def admin_assessment_daily_trends():

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")

    try:
        analytics_data = get_assessment_daily_trends(
            start_date=start_date,
            end_date=end_date
        )

        return jsonify({
            "status": "success",
            "message": (
                "Daily assessment trends retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except ValueError as error:

        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:

        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve daily assessment trends."
            )
        }), 500


# ============================================================
# FLOCK ANALYTICS OVERVIEW
# ============================================================

@admin_bp.get("/flocks/overview")
@admin_required
def admin_flock_overview():

    try:
        analytics_data = get_flock_analytics_overview()

        return jsonify({
            "status": "success",
            "message": (
                "Flock overview retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve flock overview."
            )
        }), 500


# ============================================================
# FLOCK PURPOSE DISTRIBUTION
# ============================================================

@admin_bp.get("/flocks/purpose-distribution")
@admin_required
def admin_flock_purpose_distribution():

    try:
        analytics_data = get_flock_purpose_distribution()

        return jsonify({
            "status": "success",
            "message": (
                "Flock purpose distribution retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve flock purpose distribution."
            )
        }), 500


# ============================================================
# FLOCK SIZE STATISTICS
# ============================================================

@admin_bp.get("/flocks/size-statistics")
@admin_required
def admin_flock_size_statistics():

    try:
        analytics_data = get_flock_size_statistics()

        return jsonify({
            "status": "success",
            "message": (
                "Flock size statistics retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve flock size statistics."
            )
        }), 500


# ============================================================
# FLOCK REGISTRATION TRENDS
# ============================================================

@admin_bp.get("/flocks/trends")
@admin_required
def admin_flock_registration_trends():

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")

    try:
        analytics_data = get_flock_registration_trends(
            start_date=start_date,
            end_date=end_date
        )

        return jsonify({
            "status": "success",
            "message": (
                "Flock registration trends retrieved successfully."
            ),
            "data": analytics_data
        }), 200

    except ValueError as error:

        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:

        return jsonify({
            "status": "error",
            "message": (
                "Unable to retrieve flock registration trends."
            )
        }), 500


# ============================================================
# ADMINISTRATOR SETTINGS
# ============================================================

@admin_bp.route("/settings/profile", methods=["GET"])
@admin_required
def admin_settings_profile():
    try:
        profile = get_admin_profile(g.admin_user["id"])

        return jsonify({
            "status": "success",
            "message": "Administrator profile retrieved successfully.",
            "data": profile
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 404

    except Exception:
        return jsonify({
            "status": "error",
            "message": "Unable to retrieve administrator profile."
        }), 500


@admin_bp.route("/settings/profile/name", methods=["PATCH"])
@admin_required
def admin_settings_update_name():
    data = request.get_json(silent=True) or {}

    try:
        full_name = update_admin_name(
            g.admin_user["id"],
            data.get("full_name")
        )

        session["user_name"] = full_name

        return jsonify({
            "status": "success",
            "message": "Administrator name updated successfully.",
            "data": {
                "full_name": full_name
            }
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:
        return jsonify({
            "status": "error",
            "message": "Unable to update administrator name."
        }), 500


@admin_bp.route("/settings/profile/email", methods=["PATCH"])
@admin_required
def admin_settings_update_email():
    data = request.get_json(silent=True) or {}

    try:
        email = update_admin_email(
            user_id=g.admin_user["id"],
            email=data.get("email"),
            current_password=data.get("current_password")
        )

        session["user_email"] = email

        return jsonify({
            "status": "success",
            "message": "Administrator email updated successfully.",
            "data": {
                "email": email
            }
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:
        return jsonify({
            "status": "error",
            "message": "Unable to update administrator email."
        }), 500


@admin_bp.route("/settings/profile/phone", methods=["PATCH"])
@admin_required
def admin_settings_update_phone():
    data = request.get_json(silent=True) or {}

    try:
        phone = update_admin_phone(
            user_id=g.admin_user["id"],
            phone=data.get("phone"),
            current_password=data.get("current_password")
        )

        return jsonify({
            "status": "success",
            "message": "Administrator phone number updated successfully.",
            "data": {
                "phone": phone
            }
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:
        return jsonify({
            "status": "error",
            "message": "Unable to update administrator phone number."
        }), 500


@admin_bp.route("/settings/password", methods=["PATCH"])
@admin_required
def admin_settings_update_password():
    data = request.get_json(silent=True) or {}

    try:
        update_admin_password(
            user_id=g.admin_user["id"],
            current_password=data.get("current_password"),
            new_password=data.get("new_password"),
            confirm_password=data.get("confirm_password"),
            current_session_token=session.get("session_token")
        )

        return jsonify({
            "status": "success",
            "message": "Administrator password changed successfully."
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except Exception:
        return jsonify({
            "status": "error",
            "message": "Unable to change administrator password."
        }), 500

# ============================================================
# ADMIN LOGOUT
# ============================================================

@admin_bp.post("/logout")
@admin_required
def admin_logout():

    user_id = g.admin_user["id"]
    token = session.get("session_token")

    try:
        with get_db_connection() as connection:

            connection.execute(
                """
                UPDATE sessions
                SET is_active = 0
                WHERE session_token = ?
                AND user_id = ?
                """,
                (token, user_id)
            )

        session.clear()

        return jsonify({
            "status": "success",
            "message": "Administrator logout successful."
        }), 200

    except Exception:
        return jsonify({
            "status": "error",
            "message": "An error occurred while logging out."
        }), 500
