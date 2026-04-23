"""
Core facial recognition engine.
Handles face detection, encoding extraction, and matching against known faces.
Uses dlib via the face_recognition library.
"""
import face_recognition
import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)


def extract_face_encoding(image_bytes: bytes):
    """
    Detect and encode the first face found in an image.

    Args:
        image_bytes: Raw bytes of a JPEG/PNG image.

    Returns:
        numpy.ndarray (128-d vector) if a face was found, else None.
    """
    try:
        nparr = np.frombuffer(image_bytes, np.uint8)
        image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if image is None:
            logger.warning("cv2.imdecode returned None — corrupt or unsupported image data.")
            return None

        # face_recognition expects RGB; OpenCV loads as BGR
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        # HOG-based detection (fast on CPU, good enough for single-face registration)
        face_locations = face_recognition.face_locations(rgb_image, model="hog")
        if not face_locations:
            logger.info("No face detected in the provided image.")
            return None

        face_encodings = face_recognition.face_encodings(rgb_image, face_locations)
        if not face_encodings:
            logger.warning("Face located but encoding extraction failed.")
            return None

        # Return only the first (dominant) face
        return face_encodings[0]

    except Exception:
        logger.exception("Unexpected error during face encoding extraction.")
        return None


def match_face(unknown_encoding, known_encodings: dict, tolerance: float = 0.48):
    """
    Match an unknown face encoding against a dictionary of known encodings.

    Args:
        unknown_encoding: 128-d numpy array of the face to identify.
        known_encodings:  Dict mapping user_id → 128-d numpy array.
        tolerance:        Maximum L2 distance to consider a match.
                          Lower = stricter. Default 0.48 for reduced false positives.

    Returns:
        (user_id, confidence) tuple if matched, else (None, None).
        confidence is 1 - distance, so higher = better match (0–1 scale).
    """
    if not known_encodings or unknown_encoding is None:
        return None, None

    user_ids = list(known_encodings.keys())
    encodings_list = list(known_encodings.values())

    face_distances = face_recognition.face_distance(encodings_list, unknown_encoding)
    if len(face_distances) == 0:
        return None, None

    best_idx = np.argmin(face_distances)
    best_distance = face_distances[best_idx]

    if best_distance <= tolerance:
        confidence = round(1.0 - best_distance, 3)
        return user_ids[best_idx], confidence

    return None, None
