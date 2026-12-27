
from flask import (
    Blueprint,
    jsonify,
    session,
    request,
    send_file
)
from functools import wraps
from datetime import datetime
from io import BytesIO
import re

from database import get_db_connection

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter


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


def get_report_filters():

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    flock_id = request.args.get("flock_id")
    activity = request.args.get("activity")

    if not valid_date(start_date) or not valid_date(end_date):
        return None, (
            jsonify({
                "status": "error",
                "message": "Invalid date format. Use YYYY-MM-DD."
            }),
            400
        )

    if start_date and end_date and start_date > end_date:
        return None, (
            jsonify({
                "status": "error",
                "message": "Start date cannot be later than end date."
            }),
            400
        )

    if flock_id and flock_id != "all":

        try:
            flock_id = int(flock_id)

            if flock_id < 1:
                raise ValueError

        except (TypeError, ValueError):
            return None, (
                jsonify({
                    "status": "error",
                    "message": "Invalid flock selected."
                }),
                400
            )

    else:
        flock_id = None

    return {
        "start_date": start_date,
        "end_date": end_date,
        "flock_id": flock_id,
        "activity": activity
    }, None


# ==========================================================
# REPORT DATA
# ==========================================================

def fetch_report_data(user_id, filters, apply_activity=True):

    start_date = filters["start_date"]
    end_date = filters["end_date"]
    flock_id = filters["flock_id"]
    activity = filters["activity"]

    with get_db_connection() as connection:

        # --------------------------------------------------
        # VERIFY FLOCK OWNERSHIP
        # --------------------------------------------------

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
                return None, (
                    jsonify({
                        "status": "error",
                        "message": "Selected flock was not found."
                    }),
                    404
                )

        # --------------------------------------------------
        # FARM RECORD HISTORY
        # --------------------------------------------------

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

        if apply_activity and activity and activity.lower() != "all":
            farm_query += " AND fr.activity = ?"
            farm_params.append(activity)

        farm_query += """
            ORDER BY
                COALESCE(f.name, 'Unassigned') COLLATE NOCASE,
                fr.flock_id,
                fr.record_date ASC,
                fr.id ASC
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
                "amount": unit_amount,
                "total_amount": quantity * unit_amount,
                "description": record["description"] or "",
                "notes": record["notes"] or "",
                "flock_id": record["flock_id"],
                "flock_name": record["flock_name"] or "Unassigned"

            })

        # --------------------------------------------------
        # VACCINATION HISTORY
        # --------------------------------------------------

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
            ORDER BY
                COALESCE(f.name, 'Unassigned') COLLATE NOCASE,
                v.flock_id,
                v.administration_date ASC,
                v.id ASC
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

        # --------------------------------------------------
        # DISEASE ASSESSMENT HISTORY
        # --------------------------------------------------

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
            ORDER BY
                COALESCE(f.name, 'Unassigned') COLLATE NOCASE,
                a.flock_id,
                a.assessment_date ASC,
                a.id ASC
        """

        assessments = connection.execute(
            assessment_query,
            assessment_params
        ).fetchall()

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
                disease_names.get(final_disease, final_disease)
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

        # --------------------------------------------------
        # FLOCK FILTER OPTIONS
        # --------------------------------------------------

        flocks = connection.execute(
            """
            SELECT id, name
            FROM flocks
            WHERE user_id = ?
            ORDER BY name COLLATE NOCASE, id
            """,
            (user_id,)
        ).fetchall()

        flock_list = [
            {
                "id": f["id"],
                "name": f["name"] or "Unnamed flock"
            }
            for f in flocks
        ]

    return {
        "farm_records": farm_records,
        "vaccinations": vaccination_list,
        "assessments": assessment_list,
        "flocks": flock_list
    }, None


# ==========================================================
# JSON REPORT ENDPOINT
# ==========================================================

@report_bp.get("")
@login_required
def get_report_data():

    user_id = int(session["user_id"])

    filters, error = get_report_filters()

    if error:
        return error

    data, error = fetch_report_data(
        user_id,
        filters,
        apply_activity=True
    )

    if error:
        return error

    return jsonify({
        "status": "success",
        "data": data
    }), 200


# ==========================================================
# EXCEL WORKBOOK HELPERS
# ==========================================================

def safe_sheet_title(value):

    title = re.sub(r'[\[\]:*?/\\]', "-", str(value))
    return title[:31] or "Report"


def excel_date(value):

    if not value:
        return ""

    text_value = str(value)

    try:
        return datetime.fromisoformat(
            text_value.replace("Z", "+00:00")
        ).replace(tzinfo=None)

    except ValueError:
        try:
            return datetime.strptime(
                text_value[:10],
                "%Y-%m-%d"
            )
        except ValueError:
            return text_value


def add_report_sheet(workbook, title, headers, rows):

    worksheet = workbook.create_sheet(
        safe_sheet_title(title)
    )

    worksheet.append(headers)

    for row in rows:
        worksheet.append(row)

    # Header formatting
    for cell in worksheet[1]:

        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )

        cell.fill = PatternFill(
            fill_type="solid",
            fgColor="2E7D32"
        )

        cell.alignment = Alignment(
            horizontal="center",
            vertical="center"
        )

    worksheet.row_dimensions[1].height = 25

    worksheet.freeze_panes = "A2"

    worksheet.sheet_view.showGridLines = False

    # Column widths based on content
    for column_cells in worksheet.columns:

        column_letter = get_column_letter(
            column_cells[0].column
        )

        maximum = 0

        for cell in column_cells:

            value = str(cell.value or "")

            maximum = max(
                maximum,
                len(value)
            )

        worksheet.column_dimensions[column_letter].width = min(
            max(maximum + 3, 13),
            42
        )

    # Add an Excel table when there is data.
    if rows:

        last_column = get_column_letter(len(headers))
        last_row = len(rows) + 1

        table_name = re.sub(
            r"[^A-Za-z0-9_]",
            "",
            f"Table_{len(workbook.worksheets)}_{title}"
        )

        if not table_name or table_name[0].isdigit():
            table_name = f"Table_{table_name}"

        table = Table(
            displayName=table_name[:200],
            ref=f"A1:{last_column}{last_row}"
        )

        style = TableStyleInfo(
            name="TableStyleMedium4",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False
        )

        table.tableStyleInfo = style

        worksheet.add_table(table)

    else:

        worksheet["A2"] = "No records found for the selected filters."
        worksheet["A2"].font = Font(
            italic=True,
            color="718096"
        )

    return worksheet


# ==========================================================
# EXCEL EXPORT
# ==========================================================

@report_bp.get("/export.xlsx")
@login_required
def export_report_excel():

    user_id = int(session["user_id"])

    filters, error = get_report_filters()

    if error:
        return error

    category = (
        request.args.get("category", "all")
        .strip()
        .lower()
    )

    allowed_categories = {
        "all",
        "farm_activities",
        "financial",
        "vaccinations",
        "assessments"
    }

    if category not in allowed_categories:
        return jsonify({
            "status": "error",
            "message": "Invalid Excel report category."
        }), 400

    # Excel exports the complete matching farm history.
    # The activity dropdown is a table-view filter, not a
    # reason to remove other categories from the workbook.
    data, error = fetch_report_data(
        user_id,
        filters,
        apply_activity=False
    )

    if error:
        return error

    farm_records = data["farm_records"]
    vaccinations = data["vaccinations"]
    assessments = data["assessments"]
    flocks = data["flocks"]

    # ------------------------------------------------------
    # GROUPING AND ORDERING
    # ------------------------------------------------------

    def flock_sort_key(record):

        name = str(
            record.get("flock_name") or "Unassigned"
        ).casefold()

        flock_id = record.get("flock_id")

        return (
            name,
            flock_id if flock_id is not None else 0,
            str(record.get("date") or ""),
            record.get("id") or 0
        )

    farm_records.sort(key=flock_sort_key)
    vaccinations.sort(key=flock_sort_key)
    assessments.sort(key=flock_sort_key)

    financial_records = [
        record for record in farm_records
        if record["activity"] in ("Expense", "Sales")
    ]

    # ------------------------------------------------------
    # WORKBOOK
    # ------------------------------------------------------

    workbook = Workbook()

    overview = workbook.active
    overview.title = "Flock Overview"

    overview.sheet_view.showGridLines = False

    overview.merge_cells("A1:H1")

    overview["A1"] = "LAYERCARE - FARM REPORT"

    overview["A1"].font = Font(
        size=16,
        bold=True,
        color="FFFFFF"
    )

    overview["A1"].fill = PatternFill(
        fill_type="solid",
        fgColor="1B5E20"
    )

    overview["A1"].alignment = Alignment(
        horizontal="center",
        vertical="center"
    )

    overview.row_dimensions[1].height = 32

    start_date = filters["start_date"] or "Earliest available"
    end_date = filters["end_date"] or "Latest available"

    selected_flock = filters["flock_id"]

    if selected_flock is None:
        scope_label = "All flocks"
    else:
        selected = next(
            (
                flock for flock in flocks
                if flock["id"] == selected_flock
            ),
            None
        )

        scope_label = (
            selected["name"]
            if selected
            else f"Flock #{selected_flock}"
        )

    overview["A3"] = "Report scope"
    overview["B3"] = scope_label

    overview["A4"] = "Start date"
    overview["B4"] = start_date

    overview["A5"] = "End date"
    overview["B5"] = end_date

    overview["A6"] = "Generated"
    overview["B6"] = datetime.now().strftime(
        "%Y-%m-%d %H:%M"
    )

    for cell in ("A3", "A4", "A5", "A6"):
        overview[cell].font = Font(bold=True)

    overview["A8"] = "FLOCK SUMMARY"

    overview["A8"].font = Font(
        bold=True,
        color="FFFFFF"
    )

    overview["A8"].fill = PatternFill(
        fill_type="solid",
        fgColor="2E7D32"
    )

    overview.merge_cells("A8:H8")

    overview_headers = [
        "Flock ID",
        "Flock Name",
        "Farm Records",
        "Vaccinations",
        "Assessments",
        "Egg Production",
        "Mortality",
        "Financial Records (NGN)"
    ]

    overview.append(overview_headers)

    for cell in overview[9]:

        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )

        cell.fill = PatternFill(
            fill_type="solid",
            fgColor="2E7D32"
        )

        cell.alignment = Alignment(
            horizontal="center",
            wrap_text=True
        )

    for flock in flocks:

        if selected_flock is not None:
            if flock["id"] != selected_flock:
                continue

        flock_records = [
            r for r in farm_records
            if r["flock_id"] == flock["id"]
        ]

        flock_vaccinations = [
            v for v in vaccinations
            if v["flock_id"] == flock["id"]
        ]

        flock_assessments = [
            a for a in assessments
            if a["flock_id"] == flock["id"]
        ]

        eggs = sum(
            r["quantity"]
            for r in flock_records
            if r["activity"] == "Egg Production"
        )

        mortality = sum(
            r["quantity"]
            for r in flock_records
            if r["activity"] == "Mortality"
        )

        financial_total = sum(
            r["total_amount"]
            for r in flock_records
            if r["activity"] in ("Expense", "Sales")
        )

        overview.append([
            flock["id"],
            flock["name"],
            len(flock_records),
            len(flock_vaccinations),
            len(flock_assessments),
            eggs,
            mortality,
            financial_total
        ])

    overview.freeze_panes = "A10"

    overview.column_dimensions["A"].width = 13
    overview.column_dimensions["B"].width = 28

    for column in ("C", "D", "E", "F", "G", "H"):
        overview.column_dimensions[column].width = 22

    # ------------------------------------------------------
    # FARM ACTIVITIES
    # ------------------------------------------------------

    if category in ("all", "farm_activities"):

        activity_rows = [

            [
                r["date"],
                r["flock_name"],
                r["flock_id"],
                r["activity"],
                r["quantity"],
                r["unit"],
                r["amount"],
                r["total_amount"],
                r["description"] or r["notes"]
            ]

            for r in farm_records
        ]

        activity_sheet = add_report_sheet(
            workbook,
            "Farm Activities",
            [
                "Date",
                "Flock",
                "Flock ID",
                "Activity",
                "Quantity",
                "Unit",
                "Amount per Unit (NGN)",
                "Total Amount (NGN)",
                "Description"
            ],
            activity_rows
        )

    # ------------------------------------------------------
    # FINANCIAL RECORDS
    # ------------------------------------------------------

    if category in ("all", "financial"):

        financial_rows = [

            [
                r["date"],
                r["flock_name"],
                r["flock_id"],
                r["activity"],
                r["quantity"],
                r["unit"],
                r["amount"],
                r["total_amount"],
                r["description"] or r["notes"]
            ]

            for r in financial_records
        ]

        financial_sheet = add_report_sheet(
            workbook,
            "Financial Records",
            [
                "Date",
                "Flock",
                "Flock ID",
                "Type",
                "Quantity",
                "Unit",
                "Amount per Unit (NGN)",
                "Total Amount (NGN)",
                "Description"
            ],
            financial_rows
        )

    # ------------------------------------------------------
    # VACCINATIONS
    # ------------------------------------------------------

    if category in ("all", "vaccinations"):

        vaccination_rows = [

            [
                v["date"],
                v["flock_name"],
                v["flock_id"],
                v["disease"],
                v["vaccine_name"],
                v["birds_vaccinated"],
                v["administration_method"],
                v["batch_number"]
            ]

            for v in vaccinations
        ]

        vaccination_sheet = add_report_sheet(
            workbook,
            "Vaccination Records",
            [
                "Date",
                "Flock",
                "Flock ID",
                "Disease",
                "Vaccine",
                "Birds Vaccinated",
                "Administration Method",
                "Batch Number"
            ],
            vaccination_rows
        )

    # ------------------------------------------------------
    # DISEASE ASSESSMENTS
    # ------------------------------------------------------

    if category in ("all", "assessments"):

        assessment_rows = [

            [
                a["date"],
                a["flock_name"],
                a["flock_id"],
                a["suspected_disease"] or "Inconclusive",
                a["assessment_status"],
                a["bird_age_weeks"],
                a["total_birds"],
                a["affected_birds"],
                a["deaths"],
                a["urgent_attention"],
                a["overall_conclusion"],
                a["assessment_notes"]
            ]

            for a in assessments
        ]

        assessment_sheet = add_report_sheet(
            workbook,
            "Disease Assessments",
            [
                "Date",
                "Flock",
                "Flock ID",
                "Assessment Result",
                "Status",
                "Bird Age (Weeks)",
                "Total Birds",
                "Affected Birds",
                "Deaths",
                "Urgent Attention",
                "Conclusion",
                "Notes"
            ],
            assessment_rows
        )

    # ------------------------------------------------------
    # COMBINED ACTIVITY TIMELINE
    # ------------------------------------------------------

    if category == "all":

        timeline = []

        for r in farm_records:

            timeline.append({
                "date": r["date"],
                "flock_name": r["flock_name"],
                "flock_id": r["flock_id"],
                "type": "Farm Activity",
                "description": r["activity"],
                "details": (
                    f'{r["quantity"]} {r["unit"]}'
                    if r["unit"]
                    else str(r["quantity"])
                ),
                "record_id": r["id"]
            })

        for v in vaccinations:

            timeline.append({
                "date": v["date"],
                "flock_name": v["flock_name"],
                "flock_id": v["flock_id"],
                "type": "Vaccination",
                "description": v["disease"],
                "details": v["vaccine_name"],
                "record_id": v["id"]
            })

        for a in assessments:

            timeline.append({
                "date": a["date"],
                "flock_name": a["flock_name"],
                "flock_id": a["flock_id"],
                "type": "Disease Assessment",
                "description": (
                    a["suspected_disease"] or "Inconclusive"
                ),
                "details": a["assessment_status"] or "",
                "record_id": a["id"]
            })

        timeline.sort(
            key=lambda item: (
                str(item["flock_name"]).casefold(),
                item["flock_id"] or 0,
                str(item["date"] or ""),
                item["record_id"] or 0
            )
        )

        timeline_rows = [

            [
                item["date"],
                item["flock_name"],
                item["flock_id"],
                item["type"],
                item["description"],
                item["details"],
                item["record_id"]
            ]

            for item in timeline
        ]

        add_report_sheet(
            workbook,
            "Activity Timeline",
            [
                "Date",
                "Flock",
                "Flock ID",
                "Record Type",
                "Description",
                "Details",
                "Record ID"
            ],
            timeline_rows
        )

    # ------------------------------------------------------
    # DATE AND CURRENCY FORMATTING
    # ------------------------------------------------------

    for worksheet in workbook.worksheets:

        for row in worksheet.iter_rows(min_row=2):

            for cell in row:

                if isinstance(cell.value, datetime):
                    cell.number_format = "dd-mmm-yyyy"

        # Format NGN amounts on relevant sheets.
        for row in worksheet.iter_rows(min_row=2):

            for cell in row:

                if (
                    isinstance(cell.value, (int, float))
                    and cell.column > 0
                ):
                    cell.alignment = Alignment(
                        vertical="center"
                    )

    # ------------------------------------------------------
    # SAVE TO MEMORY AND SEND
    # ------------------------------------------------------

    output = BytesIO()

    workbook.save(output)

    output.seek(0)

    if category == "all":
        filename = "layercare-complete-farm-report.xlsx"
    else:
        filename = f"layercare-{category.replace('_', '-')}-report.xlsx"

    return send_file(
        output,
        mimetype=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        as_attachment=True,
        download_name=filename
    )
