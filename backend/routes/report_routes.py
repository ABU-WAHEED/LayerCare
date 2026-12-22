
from flask import Blueprint, jsonify, session, request
from functools import wraps
from datetime import datetime

from database import get_db_connection


report_bp = Blueprint(
    "reports",
    __name__,
    url_prefix="/api/reports"
)


# ==========================================================
# AUTHENTICATION
# ==========================================================

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({
                "status": "error",
                "message": "Authentication required."
            }), 401

        return f(*args, **kwargs)

    return decorated


# ==========================================================
# VALIDATION
# ==========================================================

def valid_date(value):
    if not value:
        return True

    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


# ==========================================================
# REPORT DATA
# ==========================================================

@report_bp.get("")
@login_required
def get_report_data():

    user_id = int(session["user_id"])

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    flock_id = request.args.get("flock_id")
    activity = request.args.get("activity")

    # ------------------------------------------------------
    # VALIDATE DATE FILTERS
    # ------------------------------------------------------

    if not valid_date(start_date) or not valid_date(end_date):
        return jsonify({
            "status": "error",
            "message": "Invalid date format. Use YYYY-MM-DD."
        }), 400

    if start_date and end_date and start_date > end_date:
        return jsonify({
            "status": "error",
            "message": "Start date cannot be later than end date."
        }), 400

    # ------------------------------------------------------
    # VALIDATE FLOCK FILTER
    # ------------------------------------------------------

    if flock_id and flock_id != "all":

        try:
            flock_id = int(flock_id)

            if flock_id < 1:
                raise ValueError

        except (TypeError, ValueError):
            return jsonify({
                "status": "error",
                "message": "Invalid flock selected."
            }), 400

    else:
        flock_id = None

    with get_db_connection() as connection:

        # ==================================================
        # VERIFY FLOCK OWNERSHIP
        # ==================================================

        if flock_id is not None:

            flock = connection.execute(
                """
                SELECT id
                FROM flocks
                WHERE id = ?
                  AND user_id = ?
                """,
                (flock_id, user_id)
            ).fetchone()

            if flock is None:
                return jsonify({
                    "status": "error",
                    "message": "Selected flock was not found."
                }), 404

        # ==================================================
        # FARM RECORD HISTORY
        # ==================================================

        farm_query = """
            SELECT
                fr.id,
                fr.record_date,
                fr.activity,
                fr.quantity,
                fr.unit,
                fr.amount_ngn,
                fr.description,
                fr.notes,
                fr.flock_id,
                f.name AS flock_name

            FROM farm_records fr

            LEFT JOIN flocks f
                ON f.id = fr.flock_id
                AND f.user_id = fr.user_id

            WHERE fr.user_id = ?
        """

        farm_params = [user_id]

        if start_date:
            farm_query += " AND fr.record_date >= ?"
            farm_params.append(start_date)

        if end_date:
            farm_query += " AND fr.record_date <= ?"
            farm_params.append(end_date)

        if flock_id is not None:
            farm_query += " AND fr.flock_id = ?"
            farm_params.append(flock_id)

        # Activity filter applies only to farm records.
        if activity and activity.lower() != "all":
            farm_query += " AND fr.activity = ?"
            farm_params.append(activity)

        farm_query += """
            ORDER BY fr.record_date DESC, fr.id DESC
        """

        records = connection.execute(
            farm_query,
            farm_params
        ).fetchall()

        farm_records = []

        for record in records:

            quantity = float(record["quantity"] or 0)
            unit_amount = float(record["amount_ngn"] or 0)

            farm_records.append({

                "id": record["id"],

                "date": record["record_date"],

                "activity": record["activity"],

                "quantity": quantity,

                "unit": record["unit"] or "",

                # Amount per unit.
                "amount": unit_amount,

                # Total financial value.
                "total_amount": quantity * unit_amount,

                "description": record["description"] or "",

                "notes": record["notes"] or "",

                "flock_id": record["flock_id"],

                "flock_name": record["flock_name"] or "Unassigned"

            })

        # ==================================================
        # VACCINATION HISTORY
        # ==================================================

        vaccination_query = """
            SELECT
                v.id,
                v.administration_date,
                v.disease,
                v.vaccine_name,
                v.birds_vaccinated,
                v.administration_method,
                v.batch_number,
                v.flock_id,
                f.name AS flock_name

            FROM vaccinations v

            LEFT JOIN flocks f
                ON f.id = v.flock_id
                AND f.user_id = v.user_id

            WHERE v.user_id = ?
        """

        vaccination_params = [user_id]

        if start_date:
            vaccination_query += """
                AND v.administration_date >= ?
            """
            vaccination_params.append(start_date)

        if end_date:
            vaccination_query += """
                AND v.administration_date <= ?
            """
            vaccination_params.append(end_date)

        if flock_id is not None:
            vaccination_query += """
                AND v.flock_id = ?
            """
            vaccination_params.append(flock_id)

        vaccination_query += """
            ORDER BY v.administration_date DESC, v.id DESC
        """

        vaccinations = connection.execute(
            vaccination_query,
            vaccination_params
        ).fetchall()

        vaccination_list = [

            {
                "id": v["id"],

                "date": v["administration_date"],

                "disease": v["disease"],

                "vaccine_name": v["vaccine_name"],

                "birds_vaccinated": v["birds_vaccinated"],

                "administration_method": v["administration_method"],

                "batch_number": v["batch_number"],

                "flock_id": v["flock_id"],

                "flock_name": v["flock_name"] or "Unassigned"

            }

            for v in vaccinations
        ]

        # ==================================================
        # DISEASE ASSESSMENT HISTORY
        # ==================================================
        #
        # assessment_answers.final_disease is the authoritative
        # final disease selected during evaluation.
        #
        # Only completed assessments expose a final disease.
        # Incomplete assessments remain visible in the history,
        # but their suspected_disease is returned as None.
        #
        # ==================================================

        assessment_query = """
            SELECT

                a.id,
                a.assessment_date,
                a.flock_id,

                a.bird_age_weeks,
                a.total_birds,
                a.affected_birds,
                a.deaths,

                a.model_prediction,
                a.model_confidence,

                a.assessment_status,
                a.overall_conclusion,
                a.urgent_attention,
                a.assessment_notes,

                f.name AS flock_name,

                CASE
                    WHEN a.assessment_status = 'completed'
                    THEN aa.final_disease
                    ELSE NULL
                END AS final_disease

            FROM disease_assessments a

            LEFT JOIN assessment_answers aa
                ON aa.assessment_id = a.id

            LEFT JOIN flocks f
                ON f.id = a.flock_id
                AND f.user_id = a.user_id

            WHERE a.user_id = ?
        """

        assessment_params = [user_id]

        if start_date:
            assessment_query += """
                AND date(a.assessment_date) >= date(?)
            """
            assessment_params.append(start_date)

        if end_date:
            assessment_query += """
                AND date(a.assessment_date) <= date(?)
            """
            assessment_params.append(end_date)

        if flock_id is not None:
            assessment_query += """
                AND a.flock_id = ?
            """
            assessment_params.append(flock_id)

        assessment_query += """
            ORDER BY a.assessment_date DESC, a.id DESC
        """

        assessments = connection.execute(
            assessment_query,
            assessment_params
        ).fetchall()

        # Stable disease codes are converted into readable names.
        disease_names = {
            "newcastle_disease": "Newcastle Disease",
            "gumboro": "Gumboro",
            "salmonellosis": "Salmonellosis",
            "fowl_cholera": "Fowl Cholera",
            "coccidiosis": "Coccidiosis",
            "Inconclusive": "Inconclusive"
        }

        assessment_list = []

        for a in assessments:

            final_disease = a["final_disease"]

            suspected_disease = (
                disease_names.get(
                    final_disease,
                    final_disease
                )
                if final_disease
                else None
            )

            assessment_list.append({

                "id": a["id"],

                "date": a["assessment_date"],

                "flock_id": a["flock_id"],

                "flock_name": a["flock_name"] or "Unassigned",

                "bird_age_weeks": a["bird_age_weeks"],

                "total_birds": a["total_birds"] or 0,

                "affected_birds": a["affected_birds"] or 0,

                "deaths": a["deaths"] or 0,

                "model_prediction": a["model_prediction"],

                "model_confidence": a["model_confidence"],

                "suspected_disease": suspected_disease,

                "assessment_status": a["assessment_status"],

                "overall_conclusion": a["overall_conclusion"],

                "urgent_attention": bool(a["urgent_attention"]),

                "assessment_notes": a["assessment_notes"] or ""

            })

        # ==================================================
        # FLOCK FILTER OPTIONS
        # ==================================================

        flocks = connection.execute(
            """
            SELECT id, name
            FROM flocks
            WHERE user_id = ?
            ORDER BY name
            """,
            (user_id,)
        ).fetchall()

        flock_list = [

            {
                "id": f["id"],
                "name": f["name"]
            }

            for f in flocks
        ]

    # ======================================================
    # RESPONSE
    # ======================================================

    return jsonify({

        "status": "success",

        "data": {

            "farm_records": farm_records,

            "vaccinations": vaccination_list,

            "assessments": assessment_list,

            "flocks": flock_list

        }

    }), 200
