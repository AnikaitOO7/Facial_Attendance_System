"""
Database models and connection management.
Models: User (students), Attendance (logs), Admin (multi-admin accounts).
"""
from sqlalchemy import create_engine, Column, Integer, String, Text, ForeignKey, DateTime, Date
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from datetime import datetime, date
import hashlib
import json
import numpy as np
import logging

from server.app.config import DATABASE_URL, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD, DEFAULT_ADMIN_DISPLAY_NAME

logger = logging.getLogger(__name__)

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """Dependency generator for database sessions. Use with FastAPI Depends()."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def hash_password(password: str) -> str:
    """Hash a password using SHA-256 with a salt prefix."""
    salted = f"qantai:{password}:salt"
    return hashlib.sha256(salted.encode()).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against its hash."""
    return hash_password(password) == hashed


# ------------------------------------------------------------------
# Models
# ------------------------------------------------------------------

class User(Base):
    """Registered student/person with face encoding data."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    roll_number = Column(String(50), unique=True, nullable=False, index=True)
    student_class = Column(String(50), nullable=False, index=True)
    section = Column(String(20), nullable=False)
    face_encoding = Column(Text, nullable=True)

    attendances = relationship("Attendance", back_populates="user", cascade="all, delete-orphan")

    def set_encoding(self, encoding_array):
        """Serialize a numpy face encoding vector to JSON for storage."""
        if encoding_array is not None:
            self.face_encoding = json.dumps(encoding_array.tolist())

    def get_encoding(self):
        """Deserialize the stored JSON face encoding back to a numpy array."""
        if self.face_encoding:
            return np.array(json.loads(self.face_encoding))
        return None


class Attendance(Base):
    """Individual attendance log entry tied to a registered user."""
    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    timestamp = Column(DateTime, default=datetime.now)
    date = Column(Date, default=date.today)
    action = Column(String(10), default="IN")  # 'IN' or 'OUT'

    user = relationship("User", back_populates="attendances")


class Admin(Base):
    """Admin account for system management. Supports multi-admin with roles."""
    __tablename__ = "admins"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(80), unique=True, nullable=False, index=True)
    hashed_password = Column(String(256), nullable=False)
    display_name = Column(String(120), nullable=False)
    role = Column(String(20), nullable=False, default="admin")  # 'superadmin' or 'admin'
    created_at = Column(DateTime, default=datetime.now)


# ------------------------------------------------------------------
# Table creation + seed
# ------------------------------------------------------------------

Base.metadata.create_all(bind=engine)


def seed_default_admin():
    """Create the default superadmin account if no admins exist."""
    db = SessionLocal()
    try:
        if db.query(Admin).count() == 0:
            admin = Admin(
                username=DEFAULT_ADMIN_USERNAME,
                hashed_password=hash_password(DEFAULT_ADMIN_PASSWORD),
                display_name=DEFAULT_ADMIN_DISPLAY_NAME,
                role="superadmin",
            )
            db.add(admin)
            db.commit()
            logger.info("Default superadmin account created (admin / admin123)")
    finally:
        db.close()


seed_default_admin()
