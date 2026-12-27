
from database import get_db_connection


def get_dashboard_overview():
    """
    Retrieve the data required by the administrator dashboard.

    This function is read-only. It does not create or modify
    database tables or records.
    """

    with get_db_connection() as connection:

        # ----------------------------------------------------
        # SUMMARY STATISTICS
        # ----------------------------------------------------

        summary = connection.execute(
            """
            SELECT
                (
                    SELECT COUNT(*)
                    FROM users
                    WHERE role = 'owner'
                ) AS registered_farmers,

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
                    WHERE da.assessment_status = 'completed'
                    AND EXISTS (
                        SELECT 1
                        FROM assessment_results ar
                        WHERE ar.assessment_id = da.id
                        AND ar.result_status = 'suspected'
                    )
                ) AS completed_assessments_with_suspected_disease,

                (
                    SELECT COUNT(*)
                    FROM disease_assessments da
                    WHERE da.assessment_status = 'completed'
                    AND NOT EXISTS (
                        SELECT 1
                        FROM assessment_results ar
                        WHERE ar.assessment_id = da.id
                        AND ar.result_status = 'suspected'
                    )
                ) AS completed_assessments_without_suspected_disease,

                (
                    SELECT COUNT(*)
                    FROM flocks
                    WHERE LOWER(TRIM(status)) = 'active'
                ) AS active_flocks,

                (
                    SELECT COUNT(*)
                    FROM flocks
                ) AS total_flocks
            """
        ).fetchone()

        # ----------------------------------------------------
        # RECENT FARMER REGISTRATIONS
        # ----------------------------------------------------

        recent_registrations = connection.execute(
            """
            SELECT
                id,
                full_name,
                farm_name,
                created_at
            FROM users
            WHERE role = 'owner'
            ORDER BY created_at DESC, id DESC
            LIMIT 5
            """
        ).fetchall()

        # ----------------------------------------------------
        # RECENT DISEASE ASSESSMENTS
        # ----------------------------------------------------

        recent_assessments = connection.execute(
            """
            SELECT
                da.id AS assessment_id,
                da.user_id,
                u.full_name AS farmer_name,
                da.assessment_date,
                da.assessment_status,
                da.overall_conclusion,

                (
                    SELECT d.disease_name
                    FROM assessment_results ar
                    JOIN diseases d
                        ON d.id = ar.disease_id
                    WHERE ar.assessment_id = da.id
                    AND ar.result_status = 'suspected'
                    ORDER BY
                        ar.display_rank ASC,
                        ar.id ASC
                    LIMIT 1
                ) AS suspected_disease

            FROM disease_assessments da

            LEFT JOIN users u
                ON u.id = da.user_id

            ORDER BY
                COALESCE(
                    da.assessment_date,
                    da.created_at
                ) DESC,
                da.id DESC

            LIMIT 5
            """
        ).fetchall()

        # ----------------------------------------------------
        # FINAL SUSPECTED DISEASE DISTRIBUTION
        # ----------------------------------------------------

        disease_distribution = connection.execute(
            """
            SELECT
                d.id AS disease_id,
                d.disease_name,
                COUNT(DISTINCT ar.assessment_id) AS assessment_count

            FROM assessment_results ar

            JOIN diseases d
                ON d.id = ar.disease_id

            WHERE ar.result_status = 'suspected'

            GROUP BY
                d.id,
                d.disease_name

            ORDER BY
                assessment_count DESC,
                d.display_order ASC
            """
        ).fetchall()

        # ----------------------------------------------------
        # MONTHLY ACTIVITY — LAST SIX MONTHS
        # ----------------------------------------------------

        monthly_activity = connection.execute(
            """
            WITH RECURSIVE months(month_start, month_number) AS (

                SELECT
                    date('now', 'start of month', '-5 months'),
                    0

                UNION ALL

                SELECT
                    date(month_start, '+1 month'),
                    month_number + 1

                FROM months
                WHERE month_number < 5
            )

            SELECT
                strftime('%Y-%m', months.month_start) AS month,

                CASE strftime('%m', months.month_start)
                    WHEN '01' THEN 'Jan'
                    WHEN '02' THEN 'Feb'
                    WHEN '03' THEN 'Mar'
                    WHEN '04' THEN 'Apr'
                    WHEN '05' THEN 'May'
                    WHEN '06' THEN 'Jun'
                    WHEN '07' THEN 'Jul'
                    WHEN '08' THEN 'Aug'
                    WHEN '09' THEN 'Sep'
                    WHEN '10' THEN 'Oct'
                    WHEN '11' THEN 'Nov'
                    WHEN '12' THEN 'Dec'
                END AS month_label,

                (
                    SELECT COUNT(*)
                    FROM users u
                    WHERE u.role = 'owner'
                    AND strftime('%Y-%m', u.created_at)
                        = strftime('%Y-%m', months.month_start)
                ) AS registrations,

                (
                    SELECT COUNT(*)
                    FROM disease_assessments da
                    WHERE strftime(
                        '%Y-%m',
                        da.assessment_date
                    ) = strftime('%Y-%m', months.month_start)
                ) AS assessments,

                (
                    SELECT COUNT(*)
                    FROM farm_records fr
                    WHERE strftime(
                        '%Y-%m',
                        fr.record_date
                    ) = strftime('%Y-%m', months.month_start)
                ) AS farm_records

            FROM months

            ORDER BY months.month_start ASC
            """
        ).fetchall()

        # ----------------------------------------------------
        # VISITOR TRACKING STATUS
        # ----------------------------------------------------

        # The current database has no visitor-tracking table.
        # Do not represent unavailable visitor data as zero.
        visitor_tracking = {
            "available": False,
            "message": "Visitor tracking has not been implemented."
        }

        return {
            "summary": dict(summary),

            "visitor_tracking": visitor_tracking,

            "recent_registrations": [
                dict(row)
                for row in recent_registrations
            ],

            "recent_assessments": [
                dict(row)
                for row in recent_assessments
            ],

            "disease_distribution": [
                dict(row)
                for row in disease_distribution
            ],

            "monthly_activity": [
                dict(row)
                for row in monthly_activity
            ]
        }
