
from datetime import timedelta

from database import get_db_connection
from services.admin_visitor_service import resolve_date_range


# ============================================================
# FINAL ASSESSMENT OUTCOME RULES
# ============================================================

def _is_inconclusive(value):
    """
    Identify an inconclusive final assessment outcome.
    """
    return (
        value is not None
        and str(value).strip().lower() == "inconclusive"
    )


# ============================================================
# ASSESSMENT ANALYTICS OVERVIEW
# ============================================================

def get_assessment_analytics_overview():
    """
    Return overall disease assessment statistics.

    The authoritative final outcome is stored in:

        assessment_answers.final_disease

    assessment_results is deliberately not used because
    it contains temporary preliminary assessment results.
    """

    with get_db_connection() as connection:

        summary = connection.execute(
            """
            SELECT

                (
                    SELECT COUNT(*)
                    FROM disease_assessments
                ) AS total_assessments,

                (
                    SELECT COUNT(*)
                    FROM disease_assessments
                    WHERE assessment_status = 'completed'
                ) AS completed_assessments,

                (
                    SELECT COUNT(*)
                    FROM disease_assessments da
                    JOIN assessment_answers aa
                        ON aa.assessment_id = da.id
                    WHERE da.assessment_status = 'completed'
                    AND LOWER(TRIM(aa.final_disease))
                        = 'inconclusive'
                ) AS inconclusive_assessments,

                (
                    SELECT COUNT(*)
                    FROM disease_assessments da
                    JOIN assessment_answers aa
                        ON aa.assessment_id = da.id
                    WHERE da.assessment_status = 'completed'
                    AND aa.final_disease IS NOT NULL
                    AND TRIM(aa.final_disease) != ''
                    AND LOWER(TRIM(aa.final_disease))
                        != 'inconclusive'
                ) AS suspected_assessments

            """
        ).fetchone()

    return dict(summary)


# ============================================================
# FINAL SUSPECTED DISEASE DISTRIBUTION
# ============================================================

def get_assessment_disease_distribution():
    """
    Return the distribution of finalized suspected diseases.

    Each completed assessment contributes exactly one final
    disease outcome.

    Disease distribution is calculated exclusively from
    assessment_answers.final_disease.
    """

    with get_db_connection() as connection:

        disease_rows = connection.execute(
            """
            SELECT
                id AS disease_id,
                disease_name,
                display_order
            FROM diseases
            ORDER BY display_order ASC
            """
        ).fetchall()

        outcome_rows = connection.execute(
            """
            SELECT
                LOWER(TRIM(aa.final_disease)) AS final_disease,
                COUNT(*) AS assessment_count
            FROM disease_assessments da
            JOIN assessment_answers aa
                ON aa.assessment_id = da.id
            WHERE da.assessment_status = 'completed'
            AND aa.final_disease IS NOT NULL
            AND TRIM(aa.final_disease) != ''
            AND LOWER(TRIM(aa.final_disease)) != 'inconclusive'
            GROUP BY LOWER(TRIM(aa.final_disease))
            """
        ).fetchall()

    # Normalize database disease names to their final disease codes.
    disease_lookup = {}

    for row in disease_rows:

        disease_name = row["disease_name"]

        disease_code = (
            disease_name
            .strip()
            .lower()
            .replace(" ", "_")
            .replace("-", "_")
        )

        disease_lookup[disease_code] = {
            "disease_id": row["disease_id"],
            "disease_name": disease_name,
            "display_order": row["display_order"]
        }

    diseases = []
    total_suspected = sum(
        row["assessment_count"]
        for row in outcome_rows
    )

    for row in outcome_rows:

        disease_code = row["final_disease"]
        count = row["assessment_count"]

        disease_info = disease_lookup.get(disease_code)

        if disease_info is None:
            # Preserve visibility of unexpected final disease codes
            # rather than silently excluding them from analytics.
            disease_name = disease_code.replace("_", " ").title()
            disease_id = None
            display_order = 999

        else:
            disease_name = disease_info["disease_name"]
            disease_id = disease_info["disease_id"]
            display_order = disease_info["display_order"]

        percentage = (
            round((count / total_suspected) * 100, 1)
            if total_suspected
            else 0
        )

        diseases.append({
            "disease_id": disease_id,
            "disease_name": disease_name,
            "assessment_count": count,
            "percentage": percentage,
            "_display_order": display_order
        })

    diseases.sort(
        key=lambda item: (
            -item["assessment_count"],
            item["_display_order"]
        )
    )

    # Keep the existing API response structure.
    for disease in diseases:
        disease.pop("_display_order")

    return {
        "total_suspected_assessments": total_suspected,
        "diseases": diseases
    }


# ============================================================
# DAILY ASSESSMENT TRENDS
# ============================================================

def get_assessment_daily_trends(
    start_date=None,
    end_date=None
):
    """
    Return daily finalized assessment trends.

    Final outcomes come exclusively from
    assessment_answers.final_disease.

    SQLite CURRENT_TIMESTAMP is stored in UTC.
    The +1 hour conversion aligns date grouping with Nigeria time.

    Dates without completed assessments are included with zero.
    """

    start, end = resolve_date_range(
        start_date,
        end_date
    )

    with get_db_connection() as connection:

        rows = connection.execute(
            """
            SELECT

                date(datetime(da.updated_at, '+1 hour'))
                    AS trend_date,

                COUNT(*) AS total_assessments,

                SUM(
                    CASE
                        WHEN aa.final_disease IS NOT NULL
                        AND TRIM(aa.final_disease) != ''
                        AND LOWER(TRIM(aa.final_disease))
                            != 'inconclusive'
                        THEN 1
                        ELSE 0
                    END
                ) AS suspected_assessments,

                SUM(
                    CASE
                        WHEN LOWER(TRIM(aa.final_disease))
                            = 'inconclusive'
                        THEN 1
                        ELSE 0
                    END
                ) AS inconclusive_assessments

            FROM disease_assessments da

            JOIN assessment_answers aa
                ON aa.assessment_id = da.id

            WHERE da.assessment_status = 'completed'
            AND da.updated_at IS NOT NULL

            AND date(datetime(da.updated_at, '+1 hour'))
                BETWEEN ? AND ?

            GROUP BY
                date(datetime(da.updated_at, '+1 hour'))

            ORDER BY trend_date ASC
            """,
            (
                start.isoformat(),
                end.isoformat()
            )
        ).fetchall()

    recorded_trends = {
        row["trend_date"]: {
            "total_assessments": row["total_assessments"],
            "suspected_assessments": (
                row["suspected_assessments"] or 0
            ),
            "inconclusive_assessments": (
                row["inconclusive_assessments"] or 0
            )
        }
        for row in rows
    }

    daily_trends = []

    current_date = start

    while current_date <= end:

        date_string = current_date.isoformat()

        values = recorded_trends.get(
            date_string,
            {
                "total_assessments": 0,
                "suspected_assessments": 0,
                "inconclusive_assessments": 0
            }
        )

        daily_trends.append({
            "date": date_string,
            **values
        })

        current_date += timedelta(days=1)

    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "daily_trends": daily_trends
    }
