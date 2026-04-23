"""
Admin panel routes: Login, Dashboard, Employees, Profiles, Attendance, Admin Management.
All routes except /login require authentication via session cookies.
"""
from fastapi import APIRouter, Request, Depends, Form, UploadFile, File, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse, FileResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import date, datetime, timedelta
import os
import csv
import io
import logging

from server.app.database import get_db, User, Attendance, Admin, hash_password
from server.app.recognition import extract_face_encoding
from server.app.auth import (
    get_current_admin,
    login_required,
    superadmin_required,
    authenticate_admin,
    create_session_token,
)
from server.app.config import SESSION_COOKIE, DATASETS_DIR

logger = logging.getLogger(__name__)

def process_daily_scans(records, include_ongoing=True):
    """
    Given a chronological list of Attendance records for a single user on a single day,
    calculates first IN, last OUT, total work duration, total break duration, and status.
    """
    first_in = None
    last_out = None
    total_work_secs = 0
    total_break_secs = 0
    
    current_in = None
    last_processed_out = None
    
    for att in records:
        action = getattr(att, "action", "IN")
        if action == "IN":
            if current_in is None:
                current_in = att.timestamp
                if first_in is None:
                    first_in = current_in
                if last_processed_out is not None:
                    total_break_secs += int((current_in - last_processed_out).total_seconds())
        elif action == "OUT":
            if current_in is not None:
                total_work_secs += int((att.timestamp - current_in).total_seconds())
                current_in = None
                last_processed_out = att.timestamp
                last_out = att.timestamp
                
    status = "absent"
    if current_in is not None:
        status = "active"
        if include_ongoing and records and records[0].date == date.today():
            now = datetime.now()
            total_work_secs += int((now - current_in).total_seconds())
    elif first_in is not None:
        status = "completed"
        
    return {
        "first_in": first_in,
        "last_out": last_out,
        "total_work_secs": total_work_secs,
        "total_break_secs": total_break_secs,
        "status": status,
        "current_in": current_in,
    }

router = APIRouter(tags=["Admin"])
templates = Jinja2Templates(directory="server/app/templates")


# ------------------------------------------------------------------
# Auth Pages
# ------------------------------------------------------------------

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    admin = get_current_admin(request)
    if admin:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"error": None})


@router.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    admin = authenticate_admin(username.strip(), password)
    if not admin:
        return templates.TemplateResponse(request, "login.html", {
            "error": "Invalid username or password.",
        })

    token = create_session_token(admin.id, admin.username, admin.role)
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=86400,
    )
    logger.info("Admin '%s' logged in.", admin.username)
    return response


@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


# ------------------------------------------------------------------
# Dashboard
# ------------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    today = date.today()
    total_users = db.query(User).count()

    # Count DISTINCT users who have any attendance today
    today_present = (
        db.query(func.count(func.distinct(Attendance.user_id)))
        .filter(Attendance.date == today, Attendance.action == "IN")
        .scalar()
    )
    absent_count = total_users - today_present
    rate = round((today_present / total_users * 100), 1) if total_users > 0 else 0

    # Recent activity (last 15 entries today)
    recent = (
        db.query(Attendance)
        .filter(Attendance.date == today)
        .order_by(Attendance.timestamp.desc())
        .limit(15)
        .all()
    )

    # Department-wise breakdown for today
    class_stats = (
        db.query(
            User.student_class,
            func.count(func.distinct(Attendance.user_id)).label("present"),
        )
        .outerjoin(
            Attendance,
            (User.id == Attendance.user_id) & (Attendance.date == today) & (Attendance.action == "IN"),
        )
        .group_by(User.student_class)
        .all()
    )

    # Total per department
    class_totals = {}
    for row in db.query(User.student_class, func.count(User.id)).group_by(User.student_class).all():
        class_totals[row[0]] = row[1]

    class_breakdown = []
    for cls_name, present in class_stats:
        total = class_totals.get(cls_name, 0)
        class_breakdown.append({
            "name": cls_name,
            "present": present,
            "total": total,
            "rate": round(present / total * 100, 1) if total > 0 else 0,
        })

    return templates.TemplateResponse(request, "dashboard.html", {
        "admin": admin,
        "today": today.isoformat(),
        "total_users": total_users,
        "today_count": today_present,
        "absent_count": absent_count,
        "rate": rate,
        "recent": recent,
        "class_breakdown": class_breakdown,
    })


# ------------------------------------------------------------------
# Employees (formerly Users)
# ------------------------------------------------------------------

@router.get("/employees", response_class=HTMLResponse)
@router.get("/users", response_class=HTMLResponse)
async def employees_page(
    request: Request,
    search: str = Query(default=""),
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    query = db.query(User).order_by(User.student_class, User.section, User.name)

    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            (User.name.ilike(s)) | (User.roll_number.ilike(s))
        )

    users = query.all()

    # Group by department
    grouped = {}
    for u in users:
        key = f"{u.student_class}"
        grouped.setdefault(key, []).append(u)

    return templates.TemplateResponse(request, "users.html", {
        "admin": admin,
        "grouped_users": grouped,
        "search": search,
        "total": len(users),
    })


@router.get("/employees/add", response_class=HTMLResponse)
@router.get("/users/add", response_class=HTMLResponse)
async def add_employee_page(
    request: Request,
    admin: dict = Depends(login_required),
):
    return templates.TemplateResponse(request, "add_user.html", {"admin": admin})


@router.post("/api/add_user")
async def api_add_user(
    request: Request,
    name: str = Form(...),
    roll_number: str = Form(...),
    student_class: str = Form(...),
    section: str = Form(...),
    image: UploadFile = File(...),
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    if db.query(User).filter(User.roll_number == roll_number.strip()).first():
        return JSONResponse(status_code=400, content={"message": "Employee ID already registered."})

    image_bytes = await image.read()
    encoding = extract_face_encoding(image_bytes)

    if encoding is None:
        return JSONResponse(status_code=400, content={"message": "No face detected in the uploaded image."})

    os.makedirs(DATASETS_DIR, exist_ok=True)
    filepath = os.path.join(DATASETS_DIR, f"{roll_number.strip()}.jpg")
    with open(filepath, "wb") as f:
        f.write(image_bytes)

    new_user = User(
        name=name.strip(),
        roll_number=roll_number.strip(),
        student_class=student_class.strip(),
        section=section.strip(),
    )
    new_user.set_encoding(encoding)

    db.add(new_user)
    db.commit()
    logger.info("Admin '%s' registered employee: %s (%s)", admin["username"], name, roll_number)

    return {"message": f"Employee '{name.strip()}' registered successfully."}


@router.post("/api/delete_user/{user_id}")
async def api_delete_user(
    user_id: int,
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return JSONResponse(status_code=404, content={"message": "Employee not found."})

    filepath = os.path.join(DATASETS_DIR, f"{user.roll_number}.jpg")
    if os.path.exists(filepath):
        os.remove(filepath)

    db.delete(user)
    db.commit()
    logger.info("Admin '%s' deleted employee: %s (%s)", admin["username"], user.name, user.roll_number)

    return {"message": f"Employee '{user.name}' deleted."}


# ------------------------------------------------------------------
# Face Image Serving
# ------------------------------------------------------------------

@router.get("/api/face/{employee_id}")
async def get_face_image(employee_id: str):
    """Serve the registered face image for an employee."""
    filepath = os.path.join(DATASETS_DIR, f"{employee_id}.jpg")
    if os.path.exists(filepath):
        return FileResponse(filepath, media_type="image/jpeg")
    # Return a transparent 1px placeholder
    return JSONResponse(status_code=404, content={"message": "No face image found."})


# ------------------------------------------------------------------
# Employee Profiles
# ------------------------------------------------------------------

@router.get("/profiles", response_class=HTMLResponse)
async def profiles_page(
    request: Request,
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    today = date.today()
    users = db.query(User).order_by(User.student_class, User.name).all()

    profiles = []
    for user in users:
        # Get all of today's records for user chronologically
        daily_records = (
            db.query(Attendance)
            .filter(Attendance.user_id == user.id, Attendance.date == today)
            .order_by(Attendance.timestamp.asc())
            .all()
        )
        
        stats = process_daily_scans(daily_records, include_ongoing=True)
        
        login_time = stats["first_in"].strftime("%I:%M %p") if stats["first_in"] else None
        logout_time = stats["last_out"].strftime("%I:%M %p") if stats["last_out"] else None
        
        duration = None
        if stats["total_work_secs"] > 0:
            h, rem = divmod(stats["total_work_secs"], 3600)
            m = rem // 60
            duration = f"{h}h {m}m"

        has_face = os.path.exists(os.path.join(DATASETS_DIR, f"{user.roll_number}.jpg"))

        profiles.append({
            "user": user,
            "login_time": login_time,
            "logout_time": logout_time,
            "duration": duration,
            "status": stats["status"],
            "has_face": has_face,
        })

    return templates.TemplateResponse(request, "profiles.html", {
        "admin": admin,
        "profiles": profiles,
        "today": today.isoformat(),
        "total": len(profiles),
    })


@router.get("/profiles/{user_id}", response_class=HTMLResponse)
async def employee_detail(
    user_id: int,
    request: Request,
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    """Full analytics page for an individual employee."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return RedirectResponse(url="/profiles", status_code=303)

    today = date.today()
    has_face = os.path.exists(os.path.join(DATASETS_DIR, f"{user.roll_number}.jpg"))

    # All attendance records for this employee
    all_records = (
        db.query(Attendance)
        .filter(Attendance.user_id == user_id)
        .order_by(Attendance.date.desc(), Attendance.timestamp.asc())
        .all()
    )

    # Group by date and maintain chronological order within the date
    daily = {}
    for att in all_records:
        d = att.date
        if d not in daily:
            daily[d] = []
        daily[d].append(att)

    # Build history entries + calculate stats
    history = []
    total_working_seconds = 0
    total_days_present = 0
    late_arrivals = 0
    on_time_arrivals = 0
    early_departures = 0
    streak = 0
    max_streak = 0
    current_streak = 0
    week_hours = {}  # ISO week number -> total hours

    LATE_THRESHOLD_HOUR = 9  # 9:30 AM
    LATE_THRESHOLD_MIN = 30
    EARLY_DEPART_HOUR = 17  # 5:00 PM

    # Calculate business days in current month
    first_of_month = today.replace(day=1)
    month_business_days = 0
    month_present = 0
    check = first_of_month
    while check <= today:
        if check.weekday() < 5:  # Mon-Fri
            month_business_days += 1
        check += timedelta(days=1)

    # Last 30 days for recent history
    last_30 = today - timedelta(days=30)

    # Process all daily entries
    sorted_dates = sorted(daily.keys(), reverse=True)
    processed_daily = {}
    
    for d in sorted_dates:
        # Records are already chronological because we fetched with timestamp.asc()
        stats = process_daily_scans(daily[d], include_ongoing=True)
        processed_daily[d] = stats
        
        login_time = stats["first_in"].strftime("%I:%M %p") if stats["first_in"] else None
        logout_time = stats["last_out"].strftime("%I:%M %p") if stats["last_out"] else None
        
        duration = None
        duration_seconds = stats["total_work_secs"]
        if duration_seconds > 0:
            h, rem = divmod(duration_seconds, 3600)
            m = rem // 60
            duration = f"{h}h {m}m"
            
        break_duration = None
        if stats["total_break_secs"] > 0:
            h, rem = divmod(stats["total_break_secs"], 3600)
            m = rem // 60
            if h > 0:
                break_duration = f"{h}h {m}m"
            else:
                break_duration = f"{m}m"

        status = stats["status"]

        # Stats
        if stats["first_in"]:
            total_days_present += 1
            total_working_seconds += duration_seconds
            if d >= first_of_month:
                month_present += 1

            # Late arrival check
            if stats["first_in"].hour > LATE_THRESHOLD_HOUR or (
                stats["first_in"].hour == LATE_THRESHOLD_HOUR and stats["first_in"].minute > LATE_THRESHOLD_MIN
            ):
                late_arrivals += 1
            else:
                on_time_arrivals += 1

            # Early departure check
            if stats["last_out"] and stats["last_out"].hour < EARLY_DEPART_HOUR:
                early_departures += 1

            # Weekly hours
            iso_week = d.isocalendar()[1]
            week_key = f"{d.year}-W{iso_week:02d}"
            week_hours[week_key] = week_hours.get(week_key, 0) + (duration_seconds / 3600)

        # Build history (last 30 days only)
        if d >= last_30:
            is_late = False
            if stats["first_in"]:
                if stats["first_in"].hour > LATE_THRESHOLD_HOUR or (
                    stats["first_in"].hour == LATE_THRESHOLD_HOUR and stats["first_in"].minute > LATE_THRESHOLD_MIN
                ):
                    is_late = True

            history.append({
                "date": d,
                "day_name": d.strftime("%a"),
                "login_time": login_time,
                "logout_time": logout_time,
                "duration": duration,
                "break_duration": break_duration,
                "status": status,
                "is_late": is_late,
            })

    # Streak calculation (consecutive present days)
    all_dates_asc = sorted(daily.keys())
    for d in all_dates_asc:
        if processed_daily[d]["first_in"]:
            current_streak += 1
            max_streak = max(max_streak, current_streak)
        else:
            current_streak = 0
    streak = current_streak  # Current active streak

    # Average working hours
    avg_hours = (total_working_seconds / 3600 / total_days_present) if total_days_present > 0 else 0

    # Attendance rate (business days this month)
    month_rate = round((month_present / month_business_days * 100), 1) if month_business_days > 0 else 0

    # Overall attendance rate
    total_business_days = total_days_present + late_arrivals  # Approximate
    overall_rate = round((total_days_present / max(total_days_present + 1, 1) * 100), 1)

    # Calendar heatmap data (current month)
    calendar_data = []
    check = first_of_month
    while check <= today:
        if check.weekday() < 5:
            if check in processed_daily and processed_daily[check]["first_in"]:
                cal_status = "present"
            else:
                cal_status = "absent"
        else:
            cal_status = "weekend"
        calendar_data.append({"date": check.isoformat(), "day": check.day, "status": cal_status, "weekday": check.strftime("%a")})
        check += timedelta(days=1)

    # Weekly hours chart (last 8 weeks)
    sorted_weeks = sorted(week_hours.keys(), reverse=True)[:8]
    sorted_weeks.reverse()
    weekly_chart = [{"week": w, "hours": round(week_hours[w], 1)} for w in sorted_weeks]

    # Today's status
    today_login = None
    today_logout = None
    if today in processed_daily:
        today_login = processed_daily[today]["first_in"].strftime("%I:%M %p") if processed_daily[today]["first_in"] else None
        today_logout = processed_daily[today]["last_out"].strftime("%I:%M %p") if processed_daily[today]["last_out"] else None

    return templates.TemplateResponse(request, "profile_detail.html", {
        "admin": admin,
        "user": user,
        "has_face": has_face,
        "history": history,
        "total_days_present": total_days_present,
        "late_arrivals": late_arrivals,
        "on_time_arrivals": on_time_arrivals,
        "early_departures": early_departures,
        "avg_hours": round(avg_hours, 1),
        "streak": streak,
        "max_streak": max_streak,
        "month_rate": month_rate,
        "month_present": month_present,
        "month_business_days": month_business_days,
        "calendar_data": calendar_data,
        "weekly_chart": weekly_chart,
        "today_login": today_login,
        "today_logout": today_logout,
        "today": today.isoformat(),
        "month_name": today.strftime("%B %Y"),
    })

@router.get("/attendance", response_class=HTMLResponse)
async def attendance_page(
    request: Request,
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    filter_class: str = Query(default=""),
    filter_section: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    per_page = 50

    # Build base query for all attendance records
    att_query = db.query(Attendance)

    # Date range filter
    if date_from:
        try:
            att_query = att_query.filter(Attendance.date >= date.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            att_query = att_query.filter(Attendance.date <= date.fromisoformat(date_to))
        except ValueError:
            pass

    # Department/Designation filter
    if filter_class or filter_section:
        att_query = att_query.join(User)
        if filter_class:
            att_query = att_query.filter(User.student_class == filter_class)
        if filter_section:
            att_query = att_query.filter(User.section == filter_section)

    raw_records = att_query.order_by(Attendance.date.desc(), Attendance.timestamp.desc()).all()

    # Consolidate: group by user_id and date
    daily = {}
    for att in raw_records:
        key = (att.user_id, att.date)
        if key not in daily:
            daily[key] = []
        daily[key].append(att)

    # Build sorted list and calculate duration
    records = []
    for key, records_list in daily.items():
        # raw_records was sorted timestamp.desc(), so reverse to get asc
        records_list.reverse()
        stats = process_daily_scans(records_list, include_ongoing=True)
        
        login_time = stats["first_in"].strftime("%I:%M %p") if stats["first_in"] else None
        logout_time = stats["last_out"].strftime("%I:%M %p") if stats["last_out"] else None
        
        duration = None
        duration_seconds = stats["total_work_secs"]
        if duration_seconds > 0:
            h, rem = divmod(duration_seconds, 3600)
            m = rem // 60
            duration = f"{h}h {m}m"

        break_duration = None
        if stats["total_break_secs"] > 0:
            h, rem = divmod(stats["total_break_secs"], 3600)
            m = rem // 60
            if h > 0:
                break_duration = f"{h}h {m}m"
            else:
                break_duration = f"{m}m"

        records.append({
            "user": records_list[0].user,
            "date": key[1],
            "login_time": login_time,
            "logout_time": logout_time,
            "duration": duration,
            "break_duration": break_duration,
            "status": stats["status"],
        })

    # Sort by date desc, then user name
    records.sort(key=lambda r: (r["date"], r["user"].name), reverse=True)

    total = len(records)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)
    page_records = records[(page - 1) * per_page : page * per_page]

    # Get distinct departments/designations for dropdowns
    classes = sorted(set(u.student_class for u in db.query(User).all()))
    sections = sorted(set(u.section for u in db.query(User).all()))

    return templates.TemplateResponse(request, "attendance.html", {
        "admin": admin,
        "records": page_records,
        "classes": classes,
        "sections": sections,
        "date_from": date_from,
        "date_to": date_to,
        "filter_class": filter_class,
        "filter_section": filter_section,
        "page": page,
        "total_pages": total_pages,
        "total": total,
        "today": date.today().isoformat(),
    })


@router.get("/export")
async def export_attendance(
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    filter_class: str = Query(default=""),
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    att_query = db.query(Attendance)

    if date_from:
        try:
            att_query = att_query.filter(Attendance.date >= date.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            att_query = att_query.filter(Attendance.date <= date.fromisoformat(date_to))
        except ValueError:
            pass
    if filter_class:
        att_query = att_query.join(User).filter(User.student_class == filter_class)

    raw_records = att_query.all()

    # Consolidate into one row per employee per day
    daily = {}
    for att in raw_records:
        key = (att.user_id, att.date)
        if key not in daily:
            daily[key] = []
        daily[key].append(att)

    rows = []
    for key, records_list in daily.items():
        # Ensure chronological order
        records_list.sort(key=lambda r: r.timestamp)
        stats = process_daily_scans(records_list, include_ongoing=True)
        rows.append({
            "user": records_list[0].user,
            "date": key[1],
            "stats": stats
        })

    rows.sort(key=lambda r: (r["date"], r["user"].name), reverse=True)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Name", "Employee ID", "Department", "Designation", "Date", "First Login", "Last Logout", "Total Work", "Total Break", "Status"])

    for r in rows:
        stats = r["stats"]
        login_str = stats["first_in"].strftime("%I:%M %p") if stats["first_in"] else ""
        logout_str = stats["last_out"].strftime("%I:%M %p") if stats["last_out"] else ""
        
        duration = ""
        duration_seconds = stats["total_work_secs"]
        if duration_seconds > 0:
            h, rem = divmod(duration_seconds, 3600)
            m = rem // 60
            duration = f"{h}h {m}m"

        break_duration = ""
        break_seconds = stats["total_break_secs"]
        if break_seconds > 0:
            h, rem = divmod(break_seconds, 3600)
            m = rem // 60
            break_duration = f"{h}h {m}m"

        status_map = {
            "completed": "Completed",
            "active": "Active (Not Logged Out)",
            "absent": "Absent"
        }
        status = status_map.get(stats["status"], "Absent")

        writer.writerow([
            r["user"].name,
            r["user"].roll_number,
            r["user"].student_class,
            r["user"].section,
            r["date"].isoformat(),
            login_str,
            logout_str,
            duration,
            break_duration,
            status
        ])

    response = StreamingResponse(iter([output.getvalue()]), media_type="text/csv")
    fname = f"attendance_{date_from or 'all'}_{date_to or 'all'}.csv"
    response.headers["Content-Disposition"] = f"attachment; filename={fname}"
    return response


# ------------------------------------------------------------------
# Admin Management (Superadmin only)
# ------------------------------------------------------------------

@router.get("/admins", response_class=HTMLResponse)
async def admins_page(
    request: Request,
    admin: dict = Depends(superadmin_required),
    db: Session = Depends(get_db),
):
    admins = db.query(Admin).order_by(Admin.created_at.desc()).all()
    return templates.TemplateResponse(request, "admins.html", {
        "admin": admin,
        "admins": admins,
    })


@router.post("/api/add_admin")
async def api_add_admin(
    request: Request,
    username: str = Form(...),
    display_name: str = Form(...),
    password: str = Form(...),
    role: str = Form(default="admin"),
    admin: dict = Depends(superadmin_required),
    db: Session = Depends(get_db),
):
    if db.query(Admin).filter(Admin.username == username.strip()).first():
        return JSONResponse(status_code=400, content={"message": "Username already exists."})

    if role not in ("admin", "superadmin"):
        role = "admin"

    new_admin = Admin(
        username=username.strip(),
        hashed_password=hash_password(password),
        display_name=display_name.strip(),
        role=role,
    )
    db.add(new_admin)
    db.commit()
    logger.info("Superadmin '%s' created admin: %s (role: %s)", admin["username"], username, role)

    return {"message": f"Admin '{display_name.strip()}' created successfully."}


@router.post("/api/delete_admin/{admin_id}")
async def api_delete_admin(
    admin_id: int,
    admin: dict = Depends(superadmin_required),
    db: Session = Depends(get_db),
):
    target = db.query(Admin).filter(Admin.id == admin_id).first()
    if not target:
        return JSONResponse(status_code=404, content={"message": "Admin not found."})

    # Prevent deleting yourself
    if target.id == admin["admin_id"]:
        return JSONResponse(status_code=400, content={"message": "Cannot delete your own account."})

    # Prevent deleting the last superadmin
    if target.role == "superadmin":
        superadmin_count = db.query(Admin).filter(Admin.role == "superadmin").count()
        if superadmin_count <= 1:
            return JSONResponse(status_code=400, content={"message": "Cannot delete the last superadmin."})

    db.delete(target)
    db.commit()
    logger.info("Superadmin '%s' deleted admin: %s", admin["username"], target.username)

    return {"message": f"Admin '{target.display_name}' deleted."}


@router.post("/api/change_password")
async def api_change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    admin: dict = Depends(login_required),
    db: Session = Depends(get_db),
):
    admin_obj = db.query(Admin).filter(Admin.id == admin["admin_id"]).first()
    if not admin_obj:
        return JSONResponse(status_code=404, content={"message": "Admin not found."})

    from server.app.database import verify_password
    if not verify_password(current_password, admin_obj.hashed_password):
        return JSONResponse(status_code=400, content={"message": "Current password is incorrect."})

    admin_obj.hashed_password = hash_password(new_password)
    db.commit()
    logger.info("Admin '%s' changed their password.", admin["username"])

    return {"message": "Password changed successfully."}
