
from datetime import datetime

from database import get_db_connection


def _validate_date(value, field_name):
    """Validate an optional date in YYYY-MM-DD format."""

    if not value:
        return None

    try:
        datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise ValueError(
            f"{field_name} must use YYYY-MM-DD format."
        )

    return value


def get_registered_users(
    search_query=None,
    role=None,
    start_date=None,
    end_date=None
):
    """
    Retrieve registered farmer accounts.

    Supports:
    - Search by name, email, phone and farm name.
    - Filtering by account role.
    - Filtering by registration date.
    - Actual last-login information.

    Administrator accounts and authentication credentials
    are excluded.
    """

    start_date = _validate_date(start_date, "Start date")
    end_date = _validate_date(end_date, "End date")

    if start_date and end_date and start_date > end_date:
        raise ValueError(
            "Start date cannot be later than end date."
        )

    search_query = (search_query or "").strip()
    role = (role or "").strip().lower()

    if role == "admin":
        raise ValueError("Administrator accounts cannot be displayed.")

    conditions = [
        "LOWER(COALESCE(u.role, 'owner')) != 'admin'"
    ]

    parameters = []

    if search_query:
        search_pattern = f"%{search_query}%"

        conditions.append("""
            (
                u.full_name LIKE ? COLLATE NOCASE
                OR u.email LIKE ? COLLATE NOCASE
                OR COALESCE(u.phone, '') LIKE ? COLLATE NOCASE
                OR COALESCE(u.farm_name, '') LIKE ? COLLATE NOCASE
            )
        """)

        parameters.extend([
            search_pattern,
            search_pattern,
            search_pattern,
            search_pattern
        ])

    if role:
        conditions.append(
            "LOWER(COALESCE(u.role, 'owner')) = ?"
        )
        parameters.append(role)

    if start_date:
        conditions.append(
            "date(u.created_at) >= date(?)"
        )
        parameters.append(start_date)

    if end_date:
        conditions.append(
            "date(u.created_at) <= date(?)"
        )
        parameters.append(end_date)

    where_clause = " AND ".join(conditions)

    with get_db_connection() as connection:

        total_row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM users
            WHERE LOWER(COALESCE(role, 'owner')) != 'admin'
            """
        ).fetchone()

        rows = connection.execute(
            f"""
            SELECT
                u.id,
                u.full_name,
                u.email,
                u.phone,
                u.farm_name,
                u.role,
                u.created_at,

                (
                    SELECT MAX(s.created_at)
                    FROM sessions s
                    WHERE s.user_id = u.id
                ) AS last_login

            FROM users u

            WHERE {where_clause}

            ORDER BY
                datetime(u.created_at) DESC,
                u.id DESC
            """,
            parameters
        ).fetchall()

        users = [
            {
                "id": row["id"],
                "full_name": row["full_name"],
                "email": row["email"],
                "phone": row["phone"],
                "farm_name": row["farm_name"],
                "role": row["role"] or "owner",
                "created_at": row["created_at"],
                "last_login": row["last_login"]
            }
            for row in rows
        ]

        return {
            "total_users": total_row["total"],
            "filtered_users": len(users),
            "users": users
        }


def get_registered_user_details(user_id):
    """
    Retrieve detailed information about one registered farmer.

    Administrator accounts are excluded.
    """

    with get_db_connection() as connection:

        row = connection.execute(
            """
            SELECT
                u.id,
                u.full_name,
                u.email,
                u.phone,
                u.farm_name,
                u.role,
                u.created_at,

                (
                    SELECT MAX(s.created_at)
                    FROM sessions s
                    WHERE s.user_id = u.id
                ) AS last_login

            FROM users u

            WHERE u.id = ?
            AND LOWER(COALESCE(u.role, 'owner')) != 'admin'
            """,
            (user_id,)
        ).fetchone()

        if row is None:
            return None

        return {
            "id": row["id"],
            "full_name": row["full_name"],
            "email": row["email"],
            "phone": row["phone"],
            "farm_name": row["farm_name"],
            "role": row["role"] or "owner",
            "created_at": row["created_at"],
            "last_login": row["last_login"]
        }
