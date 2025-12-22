"""
Manual script to create database tables.
Run this if tables aren't created automatically on startup.
"""
import os
from app.database import engine, Base
from app import models  # Import all models
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def create_tables():
    """Create all database tables."""
    try:
        logger.info("Starting table creation...")
        logger.info(f"Database URL: {os.getenv('DATABASE_URL', 'sqlite:///./icp_scoring.db')}")
        
        # Import all models to register them
        from app.models import (
            User, UserCompany, TargetCompany, 
            ICPScore, CaseStudy, GuidanceRule
        )
        
        logger.info("Models imported successfully")
        logger.info(f"Tables to create: {list(Base.metadata.tables.keys())}")
        
        # Create all tables
        Base.metadata.create_all(bind=engine)
        
        logger.info("✅ All tables created successfully!")
        logger.info(f"Created tables: {list(Base.metadata.tables.keys())}")
        
    except Exception as e:
        logger.error(f"❌ Error creating tables: {e}")
        import traceback
        traceback.print_exc()
        raise

if __name__ == "__main__":
    create_tables()

