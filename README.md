# QantAI — Corporate Employee Attendance System

A professional, real-time facial recognition attendance system with a separated Client/Server architecture, multi-session tracking, and detailed employee analytics.

## Architecture

| Component | Port | Purpose |
|-----------|------|---------|
| **Admin Server** | `8000` | Dashboard, analytics, employee management, face recognition API |
| **Scanner Client** | `5000` | Full-screen kiosk webcam scanner (sends frames to server) |

```
Scanner Kiosk (port 5000)  ──POST /api/scan──►  Admin Server (port 8000)
                                                      │
                                                 SQLite DB
```

## Quick Start Guide

### Prerequisites
- [Anaconda](https://www.anaconda.com/download) or Miniconda installed
- Webcam connected (for scanner client and live registration)

### 1. Initialize the Environment (First Time Only)

Open **Anaconda Prompt** in the project directory and create the environment. This installs all necessary libraries including FastAPI, OpenCV, and face_recognition.
```bash
conda env create -f environment.yml
```

### 2. Run the Application (Parallel Terminals)

To run the application, you need to start the Admin Server and Scanner Client simultaneously. Open **two separate** Anaconda Prompt windows in the project directory.

**Terminal 1: Admin Server**
```bash
conda activate attendance_env
python -m uvicorn server.app.main:app --host 0.0.0.0 --port 8000 --reload
```
*Open http://localhost:8000 in your browser to access the Admin Dashboard.*

**Terminal 2: Scanner Kiosk**
```bash
conda activate attendance_env
python -m uvicorn client.app.main:app --host 0.0.0.0 --port 5000 --reload
```
*Open http://localhost:5000 in your browser to run the Scanner.*

*(Alternatively, you can double-click `server/run_server.bat` and `client/run_scanner.bat` if on Windows).*

## Default Admin Credentials

| Username | Password | Role |
|----------|----------|------|
| `admin` | `admin123` | superadmin |

> **Security Note:** Change this immediately from the Admins page after your first login.

## Key Features

- **Multi-Session & Break Tracking**: Employees can log in and out multiple times a day. The system automatically calculates total Working Hours and Break Time dynamically.
- **Detailed Employee Analytics**: Click on any employee in the Profiles tab to see a complete breakdown of their activity, including a Weekly Hours chart, monthly attendance rate, continuous working streaks, and late arrival flags.
- **Consolidated Attendance Logs**: The main attendance log and CSV exports provide a clean, single-row summary per employee per day.
- **Live Webcam Registration**: Administrators can capture photos directly from their webcam to register new employees instantly.
- **Secure Architecture**: The scanner client has no direct database access; it communicates strictly via REST APIs with the admin server. Password hashing and signed cookies secure the admin panel.

## Project Structure

```
attendence_system/
├── server/                    # Admin Panel & Recognition API
│   ├── app/
│   │   ├── main.py            # FastAPI entry (port 8000)
│   │   ├── config.py          # Settings
│   │   ├── auth.py            # Session authentication
│   │   ├── database.py        # Employee, Attendance, Admin models
│   │   ├── recognition.py     # Face encoding & matching
│   │   ├── routes/
│   │   │   ├── admin.py       # Dashboard, Profiles, Analytics, Export
│   │   │   └── api.py         # REST API for scanner
│   │   ├── templates/         # Jinja2 HTML templates
│   │   └── static/style.css   # Premium glassmorphism UI
│   └── run_server.bat
│
├── client/                    # Scanner Kiosk
│   ├── app/
│   │   ├── main.py            # FastAPI entry (port 5000)
│   │   ├── config.py          # Server URL config
│   │   ├── templates/scanner.html
│   │   └── static/scanner.css
│   └── run_scanner.bat
│
├── datasets/registered_faces/ # Encrypted face image storage
├── attendance.db              # SQLite database
└── environment.yml            # Conda environment definition
```

## Git & Data Privacy

This project includes a `.gitignore` file to ensure that sensitive data and large binary files are not uploaded to your repository.

### What is ignored:
- `attendance.db`: Your local SQLite database containing employee logs.
- `datasets/registered_faces/*.jpg`: All registered employee face images.
- `__pycache__/`: Python bytecode and system artifacts.

### How to manage this:
If you want to keep the directory structure for images but exclude the images themselves, the `datasets/registered_faces/` folder contains a `.gitkeep` file. This ensures the folder is created when someone else clones your repo, but remains empty until they register new employees.
