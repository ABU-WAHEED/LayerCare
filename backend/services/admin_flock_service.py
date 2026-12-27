from datetime import date, datetime, timedelta, timezone

from database import get_db_connection


NIGERIA_TIMEZONE = timezone(timedelta(hours=1))


# ============================================================
# DATE HELPERS
# ============================================================

def _validate_date(value, field_name):
    """
    Validate an optional date in YYYY-MM-DD format.
    """

    if not value:
        return None

    try:
        return datetime.strptime(value, "%Y-%m-%d").date()

    except (TypeError, ValueError):
        raise ValueError(
            f"{field_name} must be a valid date in YYYY-MM-DD format."
        )


def _resolve_date_range(start_date=None, end_date=None):
    """
    Resolve the date range used for flock registration trends.

    Defaults to the most recent 30 calendar days, including today.
    """

    start = _validate_date(start_date, "Start date")
    end = _validate_date(end_date, "End date")

    today = datetime.now(NIGERIA_TIMEZONE).date()

    if start is None and end is None:
        end = today
        start = end - timedelta(days=29)

    elif start is None:
        start = end - timedelta(days=29)

    elif end is None:
        end = today

    if start > end:
        raise ValueError(
            "The start date cannot be later than the end date."
        )

    if (end - start).days > 3650:
        raise ValueError(
            "The selected date range cannot exceed 10 years."
        )

    return start, end


# ============================================================
# FLOCK ANALYTICS OVERVIEW
# ============================================================

def get_flock_analytics_overview():
    """
    Return the total number of registered flocks and their
    active/inactive status distribution.

    A flock is considered active when its status, after trimming
    whitespace and ignoring letter case, is 'active'.
    Other statuses are grouped as inactive for this overview.
    """
    with get_db_connection() as connection:

        row = connection.execute(
            """
            SELECT
                COUNT(*) AS total_flocks,

                SUM(
                    CASE
                        WHEN LOWER(TRIM(status)) = 'active'
                        THEN 1
                        ELSE 0
                    END
                ) AS active_flocks,

                SUM(
                    CASE
                        WHEN LOWER(TRIM(status)) = 'active'
                        THEN 0
                        ELSE 1
                    END
                ) AS inactive_flocks,

                COALESCE(
                    SUM(
                        CASE
                            WHEN LOWER(TRIM(status)) = 'active'
                            THEN bird_count
                            ELSE 0
                        END
                    ),
                    0
                ) AS total_birds

            FROM flocks
            """
        ).fetchone()

    return {
        "total_flocks": int(row["total_flocks"] or 0),
        "active_flocks": int(row["active_flocks"] or 0),
        "inactive_flocks": int(row["inactive_flocks"] or 0),
        "total_birds": int(row["total_birds"] or 0)
    }

# ============================================================
# FLOCK DISTRIBUTION BY PRODUCTION PURPOSE
# ============================================================

def get_flock_purpose_distribution():
    """
    Group registered flocks by production purpose.

    Empty or NULL purposes are grouped as 'Unspecified'.
    Grouping is case-insensitive and ignores surrounding spaces.
    """

    with get_db_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                CASE
                    WHEN purpose IS NULL
                         OR TRIM(purpose) = ''
                    THEN 'unspecified'

                    ELSE LOWER(TRIM(purpose))
                END AS purpose_key,

                COUNT(*) AS flock_count

            FROM flocks

            GROUP BY purpose_key

            ORDER BY flock_count DESC, purpose_key ASC
            """
        ).fetchall()

    total = sum(
        int(row["flock_count"] or 0)
        for row in rows
    )

    purposes = []

    for row in rows:

        key = row["purpose_key"]
        count = int(row["flock_count"] or 0)

        label = (
            "Unspecified"
            if key == "unspecified"
            else key.replace("_", " ").replace("-", " ").title()
        )

        percentage = (
            (count / total) * 100
            if total > 0
            else 0
        )

        purposes.append({
            "purpose": key,
            "purpose_name": label,
            "flock_count": count,
            "percentage": round(percentage, 1)
        })

    return {
        "total_flocks": total,
        "purposes": purposes
    }


# ============================================================
# FLOCK SIZE STATISTICS
# ============================================================

def get_flock_size_statistics():
    """
    Return descriptive statistics for registered flock sizes.

    All registered flocks are included, including flocks whose
    bird_count is zero.
    """

    with get_db_connection() as connection:

        row = connection.execute(
            """
            SELECT
                COUNT(*) AS total_flocks,

                COALESCE(SUM(bird_count), 0) AS total_birds,

                COALESCE(AVG(bird_count), 0) AS average_flock_size,

                COALESCE(MIN(bird_count), 0) AS smallest_flock,

                COALESCE(MAX(bird_count), 0) AS largest_flock

            FROM flocks
            """
        ).fetchone()

    return {
        "total_flocks": int(row["total_flocks"] or 0),
        "total_birds": int(row["total_birds"] or 0),
        "average_flock_size": round(
            float(row["average_flock_size"] or 0),
            2
        ),
        "smallest_flock": int(row["smallest_flock"] or 0),
        "largest_flock": int(row["largest_flock"] or 0)
    }


# ============================================================
# FLOCK REGISTRATION TRENDS
# ============================================================

def get_flock_registration_trends(start_date=None, end_date=None):
    """
    Return daily flock registration counts within a date range.

    SQLite timestamps are shifted by one hour when deriving
    the calendar date so that grouping follows Nigeria time.

    Days without registrations are included with a count of zero.
    """

    start, end = _resolve_date_range(
        start_date,
        end_date
    )

    with get_db_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                DATE(
                    DATETIME(created_at, '+1 hour')
                ) AS registration_date,

                COUNT(*) AS flock_count

            FROM flocks

            WHERE DATE(
                DATETIME(created_at, '+1 hour')
            ) BETWEEN ? AND ?

            GROUP BY registration_date

            ORDER BY registration_date ASC
            """,
            (
                start.isoformat(),
                end.isoformat()
            )
        ).fetchall()

    registrations_by_date = {
        row["registration_date"]: int(row["flock_count"] or 0)
        for row in rows
        if row["registration_date"]
    }

    daily_trends = []

    current_date = start

    while current_date <= end:

        date_key = current_date.isoformat()

        daily_trends.append({
            "date": date_key,
            "flock_count": registrations_by_date.get(
                date_key,
                0
            )
        })

        current_date += timedelta(days=1)

    total_registrations = sum(
        item["flock_count"]
        for item in daily_trends
    )

    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "total_registrations": total_registrations,
        "daily_trends": daily_trends
    }