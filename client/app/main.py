"""
Scanner Kiosk Client — FastAPI entry point.
Serves the kiosk scanner UI and proxies scan requests to the admin server.
"""
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi import Request
import httpx
import os
import logging

from client.app.config import SERVER_URL

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="QantAI — Scanner Kiosk",
    description="Standalone scanner client for face attendance.",
    version="2.0.0",
)

os.makedirs("client/app/static", exist_ok=True)
app.mount("/static", StaticFiles(directory="client/app/static"), name="static")
templates = Jinja2Templates(directory="client/app/templates")


@app.get("/", response_class=HTMLResponse)
async def scanner_page(request: Request):
    return templates.TemplateResponse(request, "scanner.html", {
        "server_url": SERVER_URL,
    })


@app.get("/api/health")
async def proxy_health():
    """Check connectivity to the admin server."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{SERVER_URL}/api/health")
            return r.json()
    except Exception as e:
        logger.warning("Server health check failed: %s", e)
        return JSONResponse(status_code=503, content={
            "status": "error",
            "message": f"Cannot reach server at {SERVER_URL}",
        })


@app.post("/api/proxy_scan")
async def proxy_scan(
    image: UploadFile = File(...),
    action: str = Form(default="IN"),
):
    """Forward a scan request to the admin server with action (IN/OUT)."""
    try:
        image_bytes = await image.read()
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(
                f"{SERVER_URL}/api/scan",
                files={"image": ("capture.jpg", image_bytes, "image/jpeg")},
                data={"action": action},
            )
            return JSONResponse(content=r.json(), status_code=r.status_code)
    except httpx.ConnectError:
        return JSONResponse(status_code=503, content={
            "status": "error",
            "message": "Server is not reachable. Check connection.",
        })
    except Exception as e:
        logger.exception("Proxy scan error")
        return JSONResponse(status_code=500, content={
            "status": "error",
            "message": "Scan request failed.",
        })
