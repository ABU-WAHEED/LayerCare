import re

from werkzeug.security import (
    check_password_hash,
    generate_password_hash
)

from database import get_db_connection


# ============================================================
# VALIDATION
# ============================================================

def _validate_name(full_name):
    if not isinstance(full_name, str):
        raise ValueError("Full name is required.")

    full_name = full_name.strip()

    if len(full_name) < 2:
        raise ValueError("Full name must contain at least 2 characters.")

    if len(full_name) > 100:
        raise ValueError("Full name cannot exceed 100 characters.")

    return full_name


def _validate_email(email):
    if not isinstance(email, str):
        raise ValueError("Email address is required.")

    email = email.strip().lower()

    pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

    if not re.match(pattern, email):
        raise ValueError("Please provide a valid email address.")

    if len(email) > 254:
        raise ValueError("Email address is too long.")

    return email


def _validate_phone(phone):
    if phone is None:
        return None

    if not isinstance(phone, str):
        raise ValueError("Phone number must be text.")

    phone = phone.strip()

    # An empty phone number clears the existing number.
    if not phone:
        return None

    if len(phone) > 30:
        raise ValueError("Phone number is too long.")

    if not re.fullmatch(r"[+\d\s()\-]+", phone):
        raise ValueError("Phone number contains invalid characters.")

    digit_count = sum(character.isdigit() for character in phone)

    if not 7 <= digit_count <= 20:
        raise ValueError("Phone number must contain between 7 and 20 digits.")

    return phone


def _verify_current_password(user, current_password):
    if not isinstance(current_password, str) or not current_password:
        raise ValueError("Current password is required.")

    if not check_password_hash(
        user["password_hash"],
        current_password
    ):
        raise ValueError("Current password is incorrect.")


# ============================================================
# PROFILE RETRIEVAL
# ============================================================

def get_admin_profile(user_id):
    with get_db_connection() as connection:
        user = connection.execute(
            """
            SELECT
                id,
                full_name,
                email,
                phone,
                role,
                created_at,
                updated_at
            FROM users
            WHERE id = ?
              AND role = 'admin'
            """,
            (user_id,)
        ).fetchone()

    if user is None:
        raise ValueError("Administrator account was not found.")

    return dict(user)


# ============================================================
# PROFILE NAME UPDATE
# ============================================================

def update_admin_name(user_id, full_name):
    full_name = _validate_name(full_name)

    with get_db_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE users
            SET
                full_name = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND role = 'admin'
            """,
            (full_name, user_id)
        )

        if cursor.rowcount == 0:
            raise ValueError("Administrator account was not found.")

    return full_name


# ============================================================
# EMAIL UPDATE
# ============================================================

def update_admin_email(user_id, email, current_password):
    email = _validate_email(email)

    with get_db_connection() as connection:
        user = connection.execute(
            """
            SELECT id, password_hash, email
            FROM users
            WHERE id = ?
              AND role = 'admin'
            """,
            (user_id,)
        ).fetchone()

        if user is None:
            raise ValueError("Administrator account was not found.")

        _verify_current_password(user, current_password)

        duplicate = connection.execute(
            """
            SELECT id
            FROM users
            WHERE LOWER(email) = LOWER(?)
              AND id != ?
            LIMIT 1
            """,
            (email, user_id)
        ).fetchone()

        if duplicate:
            raise ValueError("This email address is already in use.")

        connection.execute(
            """
            UPDATE users
            SET
                email = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND role = 'admin'
            """,
            (email, user_id)
        )

    return email


# ============================================================
# PHONE UPDATE
# ============================================================

def update_admin_phone(user_id, phone, current_password):
    phone = _validate_phone(phone)

    with get_db_connection() as connection:
        user = connection.execute(
            """
            SELECT id, password_hash
            FROM users
            WHERE id = ?
              AND role = 'admin'
            """,
            (user_id,)
        ).fetchone()

        if user is None:
            raise ValueError("Administrator account was not found.")

        _verify_current_password(user, current_password)

        connection.execute(
            """
            UPDATE users
            SET
                phone = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND role = 'admin'
            """,
            (phone, user_id)
        )

    return phone


# ============================================================
# PASSWORD UPDATE
# ============================================================

def update_admin_password(
    user_id,
    current_password,
    new_password,
    confirm_password,
    current_session_token
):
    if not isinstance(new_password, str) or not new_password:
        raise ValueError("New password is required.")

    if len(new_password) < 6:
        raise ValueError("New password must contain at least 6 characters.")

    if len(new_password) > 128:
        raise ValueError("New password is too long.")

    if new_password != confirm_password:
        raise ValueError("New passwords do not match.")

    with get_db_connection() as connection:
        user = connection.execute(
            """
            SELECT id, password_hash
            FROM users
            WHERE id = ?
              AND role = 'admin'
            """,
            (user_id,)
        ).fetchone()

        if user is None:
            raise ValueError("Administrator account was not found.")

        _verify_current_password(user, current_password)

        if check_password_hash(user["password_hash"], new_password):
            raise ValueError(
                "Your new password must be different from your current password."
            )

        new_password_hash = generate_password_hash(new_password)

        connection.execute(
            """
            UPDATE users
            SET
                password_hash = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND role = 'admin'
            """,
            (new_password_hash, user_id)
        )

        # Keep the current administrator session active.
        # Invalidate other active sessions for this account.
        connection.execute(
            """
            UPDATE sessions
            SET is_active = 0
            WHERE user_id = ?
              AND session_token != ?
              AND is_active = 1
            """,
            (user_id, current_session_token)
        )

    return True