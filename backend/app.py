from routes.disease_routes import disease_bp
from routes.dashboard_routes import dashboard_bp
from routes.vaccination_routes import vaccination_bp
from routes.farm_record_routes import farm_record_bp
from routes.report_routes import report_bp
from routes.settings_routes import settings_bp
from routes.auth_routes import auth_bp
from routes.assessment_workflow_routes import assessment_workflow_bp
from routes.admin_routes import admin_bp
from routes.visitor_routes import visitor_bp

from config import get_config, UPLOAD_DIR
from database import init_db
from pathlib import Path
from routes.flock_routes import flock_bp

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge


# ============================================================
# PATHS AND APPLICATION CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

# Actual location of your frontend files
FRONTEND_DIR = PROJECT_DIR / "frontend" / "User interface"
PAGES_DIR = FRONTEND_DIR / "pages"
CSS_DIR = FRONTEND_DIR / "css"
JS_DIR = FRONTEND_DIR / "js"
ASSETS_DIR = FRONTEND_DIR / "assets"

print("Frontend directory:", FRONTEND_DIR)
print("Frontend exists:", FRONTEND_DIR.exists())
print("Homepage exists:", (FRONTEND_DIR / "index.html").is_file())
print("Pages directory exists:", PAGES_DIR.is_dir())
print("Dashboard exists:", (PAGES_DIR / "dashboard.html").is_file())
print("Flock page exists:", (PAGES_DIR / "flock-management.html").is_file())

app = Flask(__name__)

app.config.from_object(get_config())
app.config["JSON_SORT_KEYS"] = False


# Keep the existing database and flock API
init_db(app.config["DATABASE_PATH"])

app.register_blueprint(settings_bp)
app.register_blueprint(flock_bp)
app.register_blueprint(farm_record_bp)
app.register_blueprint(vaccination_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(disease_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(report_bp)
app.register_blueprint(assessment_workflow_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(visitor_bp)

# ============================================================
# FRONTEND PAGES
# ============================================================

@app.get("/")
def home():
    """Serve the LayerCare homepage."""
    return send_from_directory(FRONTEND_DIR, "index.html")

@app.get("/index.html")
def home_index():
    """Also serve the homepage when requested as /index.html."""
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.get("/pages/<path:page>")
def frontend_pages(page):
    """Serve HTML pages from frontend/User interface/pages."""
    requested_file = (PAGES_DIR / page).resolve()

    if not requested_file.is_relative_to(PAGES_DIR.resolve()):
        return jsonify({
            "status": "error",
            "message": "Invalid page path."
        }), 400

    if not requested_file.is_file():
        return jsonify({
            "status": "error",
            "message": f"Page not found: {page}"
        }), 404

    return send_from_directory(PAGES_DIR, page)


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)

# ============================================================
# FRONTEND CSS, JAVASCRIPT AND ASSETS
# ============================================================

@app.get("/css/<path:filename>")
def frontend_css(filename):
    return send_from_directory(CSS_DIR, filename)


@app.get("/js/<path:filename>")
def frontend_js(filename):
    return send_from_directory(JS_DIR, filename)


@app.get("/assets/<path:filename>")
def frontend_assets(filename):
    return send_from_directory(ASSETS_DIR, filename)


# ============================================================
# API: HEALTH CHECK
# ============================================================

@app.get("/api/health")
def health_check():
    return jsonify({
        "status": "ok",
        "application": "LayerCare",
        "version": "1.0.0",
        "message": "LayerCare backend is running."
    }), 200


# ============================================================
# API: GENERAL INFORMATION
# ============================================================

@app.get("/api")
def api_information():
    return jsonify({
        "application": "LayerCare",
        "version": "1.0.0",
        "api_prefix": "/api",
        "endpoints": {
            "health": "/api/health",
            "dashboard": "/api/dashboard",
            "flocks": "/api/flocks",
            "farm_records": "/api/farm-records",
            "vaccinations": "/api/vaccinations",
            "visitor_tracking": "/api/visitors/page-view",
            "disease_assessment": "/api/assess"
        },
        "note": "Some endpoints are planned and are not implemented yet."
    }), 200



# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({
            "status": "error",
            "message": "API endpoint not found."
        }), 404

    return error


@app.errorhandler(405)
def method_not_allowed(error):
    if request.path.startswith("/api/"):
        return jsonify({
            "status": "error",
            "message": "HTTP method not allowed for this endpoint."
        }), 405

    return error


@app.errorhandler(RequestEntityTooLarge)
def file_too_large(error):
    return jsonify({
        "status": "error",
        "message": "Request is too large. Maximum size is 10 MB."
    }), 413


# ============================================================
# RUN THE DEVELOPMENT SERVER
# ============================================================

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
