"""
Server configuration.
Central place for all configurable settings.
"""
import os

# Base paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BASE_DIR)

# Database
DATABASE_URL = f"sqlite:///{os.path.join(PROJECT_ROOT, 'attendance.db')}"

# Datasets
DATASETS_DIR = os.path.join(PROJECT_ROOT, "datasets", "registered_faces")

# Session security
SECRET_KEY = os.environ.get("QANTAI_SECRET_KEY", "qantai-attendance-secret-key-change-in-production")

# Session cookie name
SESSION_COOKIE = "qantai_session"

# Session expiry in seconds (24 hours)
SESSION_MAX_AGE = 86400

# Default superadmin credentials (seeded on first run)
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"
DEFAULT_ADMIN_DISPLAY_NAME = "Super Admin"
