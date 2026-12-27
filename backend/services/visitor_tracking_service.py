
from datetime import datetime, timedelta, timezone

from database import get_db_connection


# ============================================================
# VISITOR ANALYTICS CONFIGURATION
# ============================================================

# Only these farmer-facing and public pages can be counted.
# Administrator pages are deliberately excluded.
ALLOWED_PAGE_PATHS = {
    "/",
    "/index.html",
    "/pages/about.html",
    "/pages/assessment-result.html",
    "/pages/change-password.html",
    "/pages/dashboard.html",
    "/pages/disease-continuation.html",
    "/pages/disease-detection.html",
    "/pages/edit-profile.html",
    "/pages/farm-records.html",
    "/pages/flock-management.html",
    "/pages/login.html",
    "/pages/register.html",
    "/pages/reports.html",
    "/pages/settings.html",
    "/pages/vaccination.html",
    "/pages/view-profile.html",
}

# Nigeria uses UTC+1 throughout the year.
NIGERIA_TIMEZONE = timezone(timedelta(hours=1))


# ============================================================
# PAGE PATH VALIDATION
# ============================================================

def validate_page_path(page_path):
    """
    Accept only known LayerCare public and farmer-facing pages.

    Query strings, fragments, unknown paths, and admin pages
    are not accepted.
    """
    if not isinstance(page_path, str):
        return None

    page_path = page_path.strip()

    if not page_path or len(page_path) > 200:
        return None

    if (
        "?" in page_path
        or "#" in page_path
        or "\\" in page_path
        or "\x00" in page_path
    ):
        return None

    if page_path not in ALLOWED_PAGE_PATHS:
        return None

    # Treat both homepage URLs as the same page.
    if page_path == "/index.html":
        return "/"

    return page_path


# ============================================================
# RECORD PAGE VIEW
# ============================================================

def record_page_view(page_path):
    """
    Increment the aggregate page-view count for a page and date.

    No visitor identifier, IP address, account ID, or personal
    information is stored.
    """
    validated_path = validate_page_path(page_path)

    if validated_path is None:
        raise ValueError("Invalid or unsupported page path.")

    now = datetime.now(NIGERIA_TIMEZONE)
    view_date = now.date().isoformat()
    updated_at = now.isoformat(timespec="seconds")

    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO page_view_counts (
                page_path,
                view_date,
                view_count,
                updated_at
            )
            VALUES (?, ?, 1, ?)

            ON CONFLICT(page_path, view_date)
            DO UPDATE SET
                view_count = page_view_counts.view_count + 1,
                updated_at = excluded.updated_at
            """,
            (
                validated_path,
                view_date,
                updated_at,
            ),
        )

    return {
        "page_path": validated_path,
        "view_date": view_date,
    }
