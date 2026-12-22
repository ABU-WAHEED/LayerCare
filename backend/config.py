
import os
from pathlib import Path


# ============================================================
# PROJECT PATHS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_DIR = BASE_DIR / "uploads"

DATABASE_PATH = INSTANCE_DIR / "layercare.db"


# Create required directories if they do not exist.
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# APPLICATION CONFIGURATION
# ============================================================

class Config:
    """Base configuration for the LayerCare application."""

    SECRET_KEY = os.environ.get(
        "LAYERCARE_SECRET_KEY",
        "development-key-change-before-production"
    )

    # SQLite database location.
    DATABASE_PATH = DATABASE_PATH

    # Maximum size of one incoming request: 10 MB.
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024

    # Uploaded image extensions accepted by the application.
    ALLOWED_IMAGE_EXTENSIONS = {
        "jpg",
        "jpeg",
        "png",
        "webp"
    }

    # Flask JSON responses.
    JSON_SORT_KEYS = False


class DevelopmentConfig(Config):
    """Settings for local development."""

    DEBUG = True
    TESTING = False


class TestingConfig(Config):
    """Settings for automated tests."""

    DEBUG = False
    TESTING = True


class ProductionConfig(Config):
    """Settings for deployment."""

    DEBUG = False
    TESTING = False


# Select configuration using an environment variable.
CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig
}


def get_config():
    """Return the selected configuration class."""
    environment = os.environ.get(
        "LAYERCARE_ENV",
        "development"
    ).lower()

    return CONFIGS.get(environment, DevelopmentConfig)
