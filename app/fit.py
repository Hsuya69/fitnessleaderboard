import os
from dotenv import load_dotenv
import requests
from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI, Request, Depends
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from database.models import Base, User, DailySteps
from database.db import engine, get_db
load_dotenv()


# FastAPI app
app = FastAPI()

# Database setup
Base.metadata.create_all(bind=engine)

# Templates & static files
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


# ===============================
# Google OAuth Config
# ===============================
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REDIRECT_URI = "http://localhost:8000/auth/callback"

SCOPES = [
    "https://www.googleapis.com/auth/fitness.activity.read",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]


# ===============================
# Routes
# ===============================

@app.get("/")
def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/auth/google")
def auth_google():
    """Redirect user to Google OAuth consent screen"""
    oauth_url = (
        "https://accounts.google.com/o/oauth2/v2/auth"
        f"?client_id={CLIENT_ID}"
        f"&response_type=code"
        f"&redirect_uri={REDIRECT_URI}"
        f"&scope={' '.join(SCOPES)}"
        f"&access_type=offline"
        f"&prompt=consent"
    )
    return RedirectResponse(oauth_url)


@app.get("/auth/callback")
def auth_callback(code: str, db: Session = Depends(get_db)):
    """Exchange code for tokens and save user"""
    token_url = "https://oauth2.googleapis.com/token"
    data = {
        "code": code,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    }
    r = requests.post(token_url, data=data)
    token_response = r.json()

    access_token = token_response.get("access_token")
    refresh_token = token_response.get("refresh_token")

    # Fetch user info
    user_info = requests.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {access_token}"}
    ).json()

    google_id = user_info["id"]
    email = user_info["email"]
    name = user_info["name"]

    # Check if user exists
    user = db.query(User).filter(User.google_id == google_id).first()
    if not user:
        user = User(
            google_id=google_id,
            email=email,
            name=name,
            access_token=access_token,
            refresh_token=refresh_token,
        )
        db.add(user)
    else:
        user.access_token = access_token
        if refresh_token:  # only updates if new refresh token
            user.refresh_token = refresh_token
    db.commit()

    # Fetch steps immediately
    save_today_steps(db, user, access_token)

    return RedirectResponse("/leaderboard")


@app.get("/leaderboard")
def leaderboard(request: Request, db: Session = Depends(get_db)):
    results = (
        db.query(User.name, DailySteps.step_count)
        .join(DailySteps, User.id == DailySteps.user_id)
        .filter(DailySteps.date == date.today())
        .order_by(DailySteps.step_count.desc())
        .limit(10)
        .all()
    )
    return templates.TemplateResponse(
        "leaderboard.html",
        {"request": request, "leaderboard": results}
    )


# ===============================
# Helper function
# ===============================
def save_today_steps(db: Session, user: User, access_token: str):
    """Fetch today’s step count from Google Fit and save to DB"""
    now = datetime.now(timezone.utc)
    start_of_day = datetime(now.year, now.month, now.day)
    end_of_day = start_of_day + timedelta(days=1)

    dataset = f"{int(start_of_day.timestamp()*1e9)}-{int(end_of_day.timestamp()*1e9)}"
    url = f"https://www.googleapis.com/fitness/v1/users/me/dataset:aggregate"

    body = {
        "aggregateBy": [{"dataTypeName": "com.google.step_count.delta"}],
        "bucketByTime": {"durationMillis": 86400000},  # 1 day
        "startTimeMillis": int(start_of_day.timestamp() * 1000),
        "endTimeMillis": int(end_of_day.timestamp() * 1000),
    }

    headers = {"Authorization": f"Bearer {access_token}"}
    r = requests.post(url, headers=headers, json=body)
    data = r.json()

    steps = 0
    try:
        buckets = data.get("bucket", [])
        if buckets and "dataset" in buckets[0]:
            dataset = buckets[0]["dataset"][0]
            if "point" in dataset and dataset["point"]:
                for point in dataset["point"]:
                    steps += point["value"][0].get("intVal", 0)
    except Exception as e:
        print("Error parsing steps:", e)

    # Save to DB
    existing = (
        db.query(DailySteps)
        .filter(DailySteps.user_id == user.id, DailySteps.date == date.today())
        .first()
    )
    if existing:
        existing.step_count = steps
    else:
        record = DailySteps(user_id=user.id, date=date.today(), step_count=steps)
        db.add(record)

    db.commit()
