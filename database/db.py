from sqlalchemy import create_engine
import os
from dotenv import load_dotenv
from sqlalchemy.orm import sessionmaker, declarative_base
load_dotenv()
# Replace with your actual DB URL
# For Postgres: "postgresql+psycopg2://user:password@localhost/dbname"
# For MySQL:    "mysql+pymysql://user:password@localhost/dbname"
# For SQLite:   "sqlite:///./test.db"

DB_URL = os.getenv("DATABASE_URL")


engine = create_engine(DB_URL,echo=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependency for FastAPI
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
