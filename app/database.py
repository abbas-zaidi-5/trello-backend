from sqlalchemy import create_engine, event
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import os
from pathlib import Path
from dotenv import load_dotenv

env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./icp_scoring.db")

if SQLALCHEMY_DATABASE_URL.startswith("postgresql"):
    
    engine = create_engine(SQLALCHEMY_DATABASE_URL)
    
    @event.listens_for(engine, "connect", insert=True)
    def set_search_path(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
       
        cursor.execute("CREATE SCHEMA IF NOT EXISTS public")
        cursor.execute("SET search_path TO public")
        cursor.close()
else:
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

