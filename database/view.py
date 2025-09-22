from sqlalchemy.orm import Session
from models import DailySteps, User
from datetime import date

def get_today_leaderboard(db: Session, limit: int = 10):
    return (
        db.query(User.name, DailySteps.step_count)
        .join(DailySteps, User.id == DailySteps.user_id)
        .filter(DailySteps.date == date.today())
        .order_by(DailySteps.step_count.desc())
        .limit(limit)
        .all()
    )
