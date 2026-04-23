"""
Session-based authentication for the admin panel.
Uses signed cookies via itsdangerous for tamper-proof sessions.
"""
from fastapi import Request, HTTPException
from fastapi.responses import RedirectResponse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from sqlalchemy.orm import Session
import logging

from server.app.config import SECRET_KEY, SESSION_COOKIE, SESSION_MAX_AGE
from server.app.database import SessionLocal, Admin, verify_password

logger = logging.getLogger(__name__)

serializer = URLSafeTimedSerializer(SECRET_KEY)


def create_session_token(admin_id: int, username: str, role: str) -> str:
    """Create a signed session token containing admin identity."""
    return serializer.dumps({
        "admin_id": admin_id,
        "username": username,
        "role": role,
    })


def decode_session_token(token: str) -> dict | None:
    """Decode and verify a session token. Returns payload dict or None."""
    try:
        return serializer.loads(token, max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None


def get_current_admin(request: Request) -> dict | None:
    """
    Extract the current admin from the session cookie.
    Returns dict with admin_id, username, role — or None if not authenticated.
    """
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return decode_session_token(token)


def login_required(request: Request) -> dict:
    """
    FastAPI dependency that enforces admin authentication.
    Redirects to /login if not authenticated.
    """
    admin = get_current_admin(request)
    if admin is None:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return admin


def superadmin_required(request: Request) -> dict:
    """
    FastAPI dependency that enforces superadmin role.
    Redirects to / if not superadmin.
    """
    admin = login_required(request)
    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=303, headers={"Location": "/"})
    return admin


def authenticate_admin(username: str, password: str) -> Admin | None:
    """
    Validate admin credentials.
    Returns the Admin ORM object if valid, else None.
    """
    db = SessionLocal()
    try:
        admin = db.query(Admin).filter(Admin.username == username).first()
        if admin and verify_password(password, admin.hashed_password):
            return admin
        return None
    finally:
        db.close()
