
from datetime import datetime, timedelta

from database import get_db_connection
from services.visitor_tracking_service import NIGERIA_TIMEZONE


# ============================================================
# DATE RANGE VALIDATION
# ============================================================

def resolve_date_range(start_date=None, end_date=None):
    """
    Resolve and validate an inclusive date range.

    Defaults to the most recent 30 days, including today.
    Maximum permitted range: 366 calendar days.
    """

    today = datetime.now(NIGERIA_TIMEZONE).date()

    if not start_date and not end_date:
        end = today
        start = end - timedelta(days=29)

    elif not start_date or not end_date:
        raise ValueError(
            "Both start_date and end_date must be provided."
        )

    else:
        try:
            start = datetime.strptime(
                start_date, "%Y-%m-%d"
            ).date()

            end = datetime.strptime(
                end_date, "%Y-%m-%d"
            ).date()

        except (TypeError, ValueError):
            raise ValueError(
                "Dates must use the YYYY-MM-DD format."
            )

        if start.isoformat() != start_date:
            raise ValueError(
                "Invalid start_date. Use YYYY-MM-DD."
            )

        if end.isoformat() != end_date:
            raise ValueError(
                "Invalid end_date. Use YYYY-MM-DD."
            )

    if start > end:
        raise ValueError(
            "start_date cannot be later than end_date."
        )

    if (end - start).days > 365:
        raise ValueError(
            "The selected date range cannot exceed 366 days."
        )

    return start, end


# ============================================================
# VISITOR ANALYTICS OVERVIEW
# ============================================================

def get_visitor_analytics_overview():
    """
    Return aggregate page-view totals and the most visited pages.

    No visitor identities or individual visit records are stored
    or retrieved.
    """

    today = datetime.now(NIGERIA_TIMEZONE).date()

    today_string = today.isoformat()

    week_start = (
        today - timedelta(days=today.weekday())
    ).isoformat()

    month_start = today.replace(day=1).isoformat()

    with get_db_connection() as connection:

        totals = connection.execute(
            """
            SELECT
                COALESCE(SUM(view_count), 0) AS total_page_views,

                COALESCE(
                    SUM(
                        CASE
                            WHEN view_date = ?
                            THEN view_count
                            ELSE 0
                        END
                    ),
                    0
                ) AS today_page_views,

                COALESCE(
                    SUM(
                        CASE
                            WHEN view_date BETWEEN ? AND ?
                            THEN view_count
                            ELSE 0
                        END
                    ),
                    0
                ) AS this_week_page_views,

                COALESCE(
                    SUM(
                        CASE
                            WHEN view_date BETWEEN ? AND ?
                            THEN view_count
                            ELSE 0
                        END
                    ),
                    0
                ) AS this_month_page_views

            FROM page_view_counts
            """,
            (
                today_string,
                week_start,
                today_string,
                month_start,
                today_string
            )
        ).fetchone()

        most_visited_pages = connection.execute(
            """
            SELECT
                page_path,
                SUM(view_count) AS total_views
            FROM page_view_counts
            GROUP BY page_path
            ORDER BY total_views DESC, page_path ASC
            LIMIT 10
            """
        ).fetchall()

    return {
        "total_page_views": totals["total_page_views"],
        "today_page_views": totals["today_page_views"],
        "this_week_page_views": totals["this_week_page_views"],
        "this_month_page_views": totals["this_month_page_views"],
        "most_visited_pages": [
            {
                "page_path": row["page_path"],
                "total_views": row["total_views"]
            }
            for row in most_visited_pages
        ],
        "date": today_string
    }

# ============================================================
# PAGE VIEW STATISTICS
# ============================================================

def get_visitor_page_statistics(
    start_date=None,
    end_date=None
):
    """
    Return aggregate page-view totals per page
    within the selected date range.
    """

    start, end = resolve_date_range(
        start_date,
        end_date
    )

    with get_db_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                page_path,
                SUM(view_count) AS total_views
            FROM page_view_counts
            WHERE view_date BETWEEN ? AND ?
            GROUP BY page_path
            ORDER BY total_views DESC, page_path ASC
            """,
            (
                start.isoformat(),
                end.isoformat()
            )
        ).fetchall()

    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "pages": [
            {
                "page_path": row["page_path"],
                "total_views": row["total_views"]
            }
            for row in rows
        ]
    }


# ============================================================
# DAILY PAGE VIEW TRENDS
# ============================================================

def get_visitor_daily_trends(
    start_date=None,
    end_date=None
):
    """
    Return daily aggregate page views.

    Dates without recorded page views are included with zero.
    """

    start, end = resolve_date_range(
        start_date,
        end_date
    )

    with get_db_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                view_date,
                SUM(view_count) AS total_views
            FROM page_view_counts
            WHERE view_date BETWEEN ? AND ?
            GROUP BY view_date
            ORDER BY view_date ASC
            """,
            (
                start.isoformat(),
                end.isoformat()
            )
        ).fetchall()

    recorded_views = {
        row["view_date"]: row["total_views"]
        for row in rows
    }

    daily_trends = []

    current_date = start

    while current_date <= end:

        date_string = current_date.isoformat()

        daily_trends.append({
            "date": date_string,
            "total_views": recorded_views.get(
                date_string,
                0
            )
        })

        current_date += timedelta(days=1)

    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "daily_trends": daily_trends
    }
