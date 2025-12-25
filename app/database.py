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
    # Configure engine with connection pooling for PostgreSQL
    # pool_size: number of connections to maintain
    # max_overflow: additional connections that can be created
    # pool_pre_ping: verify connections before using them
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,  # Verify connections before using (important for Neon)
        echo=False  # Set to True for SQL query logging
    )
    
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

