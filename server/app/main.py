"""
FastAPI server application entry point.
Serves the Admin Panel and the Scanner API on port 8000.
"""
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from server.app.routes import admin, api
import os
import logging

# ------------------------------------------------------------------
# Logging
# ------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)

# ------------------------------------------------------------------
# App
# ------------------------------------------------------------------
app = FastAPI(
    title="QantAI — Attendance Server",
    description="Admin panel and face recognition API for the attendance system.",
    version="2.0.0",
)

# Ensure directories
os.makedirs("server/app/static", exist_ok=True)
os.makedirs("datasets/registered_faces", exist_ok=True)

app.mount("/static", StaticFiles(directory="server/app/static"), name="static")

# Register routers
app.include_router(api.router)
app.include_router(admin.router)
