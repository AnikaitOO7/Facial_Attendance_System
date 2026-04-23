"""
Scanner Client configuration.
"""
import os

# The server URL to send scan requests to
SERVER_URL = os.environ.get("QANTAI_SERVER_URL", "http://127.0.0.1:8000")
