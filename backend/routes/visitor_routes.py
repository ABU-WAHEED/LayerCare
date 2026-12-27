
from flask import Blueprint, jsonify, request

from services.visitor_tracking_service import record_page_view


visitor_bp = Blueprint(
    "visitor",
    __name__,
    url_prefix="/api/visitors",
)


# ============================================================
# PUBLIC PAGE-VIEW TRACKING
# ============================================================

@visitor_bp.post("/page-view")
def track_page_view():
    """
    Record one aggregate page view.

    The endpoint accepts only:
        {"page_path": "/pages/dashboard.html"}

    It does not accept visitor identities or personal information.
    """
    if not request.is_json:
        return jsonify({
            "status": "error",
            "message": "A JSON request is required.",
        }), 400

    payload = request.get_json(silent=True)

    if (
        not isinstance(payload, dict)
        or set(payload.keys()) != {"page_path"}
    ):
        return jsonify({
            "status": "error",
            "message": "Invalid tracking request.",
        }), 400

    try:
        result = record_page_view(payload["page_path"])

        return jsonify({
            "status": "success",
            "message": "Page view recorded.",
            "data": result,
        }), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error),
        }), 400

    except Exception:
        # Do not expose database or internal error details publicly.
        return jsonify({
            "status": "error",
            "message": "Page view could not be recorded.",
        }), 500
