"""
REST API endpoints consumed by the Scanner Client.
These are public (no admin auth) since the scanner kiosk uses them directly.
"""
from fastapi import APIRouter, UploadFile, File, Form
from fastapi.responses import JSONResponse
from datetime import date
import logging

from server.app.database import SessionLocal, User, Attendance
from server.app.recognition import extract_face_encoding, match_face

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Scanner API"])


@router.get("/health")
async def health_check():
    """Health check for the scanner client to verify server connectivity."""
    return {"status": "ok", "message": "Server is running."}


@router.post("/scan")
async def scan_face(
    image: UploadFile = File(...),
    action: str = Form(default="IN"),
):
    """
    Accept a JPEG image, run face recognition, and log attendance if matched.
    action: 'IN' for login, 'OUT' for logout.
    Returns JSON with status, name, and confidence.
    """
    action = action.upper()
    if action not in ("IN", "OUT"):
        action = "IN"

    db = SessionLocal()
    try:
        image_bytes = await image.read()
        unknown_encoding = extract_face_encoding(image_bytes)

        if unknown_encoding is None:
            return JSONResponse(content={
                "status": "no_face",
                "message": "No face detected — look at the camera.",
            })

        # Load all known encodings
        users = db.query(User).all()
        known_encodings = {}
        user_lookup = {}
        for user in users:
            enc = user.get_encoding()
            if enc is not None:
                known_encodings[user.id] = enc
                user_lookup[user.id] = user

        matched_id, confidence = match_face(unknown_encoding, known_encodings)

        if matched_id is None:
            return JSONResponse(content={
                "status": "unknown",
                "message": "Face not recognized.",
            })

        user = user_lookup.get(matched_id)
        if user is None:
            return JSONResponse(content={
                "status": "error",
                "message": "User lookup failed.",
            })

        # Check the most recent scan for this user today
        today = date.today()
        last_scan = (
            db.query(Attendance)
            .filter(
                Attendance.user_id == matched_id,
                Attendance.date == today,
            )
            .order_by(Attendance.timestamp.desc())
            .first()
        )

        if last_scan and last_scan.action == action:
            label = "logged in" if action == "IN" else "logged out"
            next_action = "OUT" if action == "IN" else "IN"
            return JSONResponse(content={
                "status": "info",
                "message": f"{user.name} already {label}. Please scan {next_action}.",
                "name": user.name,
                "roll_number": user.roll_number,
                "confidence": confidence,
                "action": action,
            })
        elif not last_scan and action == "OUT":
            return JSONResponse(content={
                "status": "info",
                "message": f"{user.name} has no IN record today. Please scan IN first.",
                "name": user.name,
                "roll_number": user.roll_number,
                "confidence": confidence,
                "action": action,
            })

        db.add(Attendance(user_id=matched_id, action=action))
        db.commit()
        verb = "Log In" if action == "IN" else "Log Out"
        logger.info("Attendance %s marked for %s (%s) via API", action, user.name, user.roll_number)

        return JSONResponse(content={
            "status": "success",
            "message": f"{verb} — {user.name} ({user.roll_number})",
            "name": user.name,
            "roll_number": user.roll_number,
            "confidence": confidence,
            "action": action,
        })

    except Exception:
        logger.exception("Error in /api/scan")
        return JSONResponse(status_code=500, content={
            "status": "error",
            "message": "Internal server error.",
        })
    finally:
        db.close()
