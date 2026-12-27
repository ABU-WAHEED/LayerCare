from flask import Blueprint, jsonify, request, session
from functools import wraps
from datetime import date
import calendar
import re

from database import get_db_connection


dashboard_bp = Blueprint(
    "dashboard",
    __name__,
    url_prefix="/api/dashboard"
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
# MONTH HELPERS
# ============================================================
def get_month_range(month_value, today):
    """
    Validate a YYYY-MM month and return its inclusive date range.
    The current month ends today; past months use their calendar
    month-end. Future months are not allowed.
    """
    if not month_value:
        month_value = today.strftime("%Y-%m")

    if not re.fullmatch(r"\d{4}-\d{2}", month_value):
        raise ValueError("Month must use YYYY-MM format.")

    year, month = map(int, month_value.split("-"))

    if month < 1 or month > 12:
        raise ValueError("Invalid month.")

    selected_month = date(year, month, 1)

    if selected_month > date(today.year, today.month, 1):
        raise ValueError("Future months cannot be selected.")

    last_day = calendar.monthrange(year, month)[1]
    month_start = selected_month.isoformat()
    month_end = date(year, month, last_day)

    if year == today.year and month == today.month:
        month_end = today

    return month_value, month_start, month_end.isoformat()


def get_assessment_date_column(connection):
    """
    Find the date/timestamp column used by disease_assessments.
    This avoids assuming a column name that may differ between
    database versions.
    """
    columns = connection.execute(
        "PRAGMA table_info(disease_assessments)"
    ).fetchall()

    available = {row["name"] for row in columns}

    for candidate in (
        "created_at",
        "assessment_date",
        "date",
        "timestamp",
        "record_date",
    ):
        if candidate in available:
            return candidate

    return None


@dashboard_bp.get("")
@login_required
def get_dashboard_summary():
    """
    Return current farm-wide figures and monthly figures for the
    selected month. All records remain stored; selecting a month
    only changes the date range used by the summary queries.

    Optional query parameter:
        month=YYYY-MM
    """
    user_id = session["user_id"]
    today = date.today()

    try:
        selected_month, month_start, month_end = get_month_range(
            request.args.get("month", "").strip(),
            today
        )
    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    with get_db_connection() as connection:

        # --------------------------------------------------
        # Current farm-wide total birds
        # --------------------------------------------------
        total_birds_row = connection.execute(
            """
            SELECT COALESCE(SUM(bird_count), 0) AS total
            FROM flocks
            WHERE status=? AND user_id = ?
            """,
            ("Active", user_id,)
        ).fetchone()
        total_birds = total_birds_row["total"] or 0

        # --------------------------------------------------
        # Current farm-wide active flocks
        # --------------------------------------------------
        active_flocks_row = connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM flocks
            WHERE status = 'Active' AND user_id = ?
            """,
            (user_id,)
        ).fetchone()
        active_flocks = active_flocks_row["count"] or 0

        # --------------------------------------------------
        # Monthly farm-record totals
        # --------------------------------------------------
        monthly_records = connection.execute(
            """
            SELECT
                COALESCE(SUM(
                    CASE WHEN activity = 'Egg Production'
                         THEN COALESCE(quantity, 0) ELSE 0 END
                ), 0) AS eggs,
                COALESCE(SUM(
                    CASE WHEN activity = 'Mortality'
                         THEN COALESCE(quantity, 0) ELSE 0 END
                ), 0) AS mortality,
                COALESCE(SUM(
                    CASE WHEN activity = 'Feed Consumption'
                         THEN COALESCE(quantity, 0) ELSE 0 END
                ), 0) AS feed_consumption,
                COALESCE(SUM(
                    CASE WHEN activity = 'Sales'
                         THEN COALESCE(quantity, 0) * COALESCE(amount_ngn, 0)
                         ELSE 0 END
                ), 0) AS sales,
                COALESCE(SUM(
                    CASE WHEN activity = 'Expense'
                         THEN COALESCE(quantity, 0) * COALESCE(amount_ngn, 0)
                         ELSE 0 END
                ), 0) AS expenses
            FROM farm_records
            WHERE user_id = ?
              AND date(record_date) BETWEEN date(?) AND date(?)
            """,
            (user_id, month_start, month_end)
        ).fetchone()

        monthly_eggs = monthly_records["eggs"] or 0
        monthly_mortality = monthly_records["mortality"] or 0
        monthly_feed = monthly_records["feed_consumption"] or 0

        # Keep feed quantities separated by unit (for example, kg and bags
        # must not be added together as if they were the same measurement).
        feed_by_unit_rows = connection.execute(
            """
            SELECT COALESCE(NULLIF(TRIM(unit), ''), 'Unspecified') AS unit,
                   COALESCE(SUM(quantity), 0) AS total
            FROM farm_records
            WHERE user_id = ?
              AND activity = 'Feed Consumption'
              AND date(record_date) BETWEEN date(?) AND date(?)
            GROUP BY COALESCE(NULLIF(TRIM(unit), ''), 'Unspecified')
            ORDER BY unit
            """,
            (user_id, month_start, month_end)
        ).fetchall()
        feed_consumption_by_unit = [
            {"unit": row["unit"], "quantity": row["total"] or 0}
            for row in feed_by_unit_rows
        ]

        monthly_sales = monthly_records["sales"] or 0
        monthly_expenses = monthly_records["expenses"] or 0
        recorded_balance = monthly_sales - monthly_expenses

        # --------------------------------------------------
        # Monthly health assessments
        # --------------------------------------------------
        assessment_date_column = get_assessment_date_column(connection)
        assessments_month = 0
        assessment_date_available = assessment_date_column is not None

        if assessment_date_column:
            # Column name is selected only from the fixed allow-list
            # above, so it is safe to interpolate into this query.
            assessments_row = connection.execute(
                f"""
                SELECT COUNT(*) AS count
                FROM disease_assessments
                WHERE user_id = ?
                  AND date("{assessment_date_column}")
                      BETWEEN date(?) AND date(?)
                """,
                (user_id, month_start, month_end)
            ).fetchone()
            assessments_month = assessments_row["count"] or 0

        # --------------------------------------------------
        # Recent flocks (for the overview table)
        # --------------------------------------------------
        flocks = connection.execute(
            """
            SELECT id, name, bird_count, age_weeks, purpose, status
            FROM flocks
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT 10
            """,
            (user_id,)
        ).fetchall()

        flock_list = [
            {
                "id": row["id"],
                "name": row["name"],
                "bird_count": row["bird_count"],
                "age_weeks": row["age_weeks"],
                "purpose": row["purpose"],
                "status": row["status"],
            }
            for row in flocks
        ]

        # --------------------------------------------------
        # Recent farm activities (last 5)
        # --------------------------------------------------
        activities = connection.execute(
            """
            SELECT id, record_date, activity, quantity, unit, description
            FROM farm_records
            WHERE user_id = ?
            ORDER BY record_date DESC, id DESC
            LIMIT 5
            """,
            (user_id,)
        ).fetchall()

        activity_list = [
            {
                "id": row["id"],
                "record_date": row["record_date"],
                "activity": row["activity"],
                "quantity": row["quantity"],
                "unit": row["unit"],
                "description": row["description"],
            }
            for row in activities
        ]

    return jsonify({
        "status": "success",
        "data": {
            # Current farm-wide figures
            "total_birds": total_birds,
            "active_flocks": active_flocks,

            # Selected monthly period
            "selected_month": selected_month,
            "month_start": month_start,
            "month_end": month_end,
            "monthly_overview": {
                "eggs": monthly_eggs,
                "mortality": monthly_mortality,
                "feed_consumption": monthly_feed,
                "feed_consumption_by_unit": feed_consumption_by_unit,
                "sales": monthly_sales,
                "expenses": monthly_expenses,
                "recorded_balance": recorded_balance,
                "health_assessments": assessments_month,
                "assessment_date_available": assessment_date_available,
            },

            # Existing dashboard sections
            "flocks": flock_list,
            "recent_activities": activity_list,
            "date": today.isoformat(),
        }
    }), 200
