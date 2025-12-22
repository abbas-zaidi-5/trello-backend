from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database import engine, Base
from app.routers import auth, users, companies, icp_scores, case_studies, guidance
from app.models import User, UserCompany, TargetCompany, ICPScore, CaseStudy, GuidanceRule  # Import models so SQLAlchemy knows about them
import os
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create database tables (import models first so they're registered)
try:
    logger.info("Creating database tables...")
    logger.info(f"Database URL: {os.getenv('DATABASE_URL', 'sqlite:///./icp_scoring.db')}")
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables created successfully!")
except Exception as e:
    logger.error(f"Error creating database tables: {e}")
    raise

# Create uploads directory if it doesn't exist
os.makedirs("uploads/case_studies", exist_ok=True)

app = FastAPI(title="ICP Scoring API", version="1.0.0")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(users.router, prefix="/api/users", tags=["users"])
app.include_router(companies.router, prefix="/api/companies", tags=["companies"])
app.include_router(icp_scores.router, prefix="/api/icp-scores", tags=["icp-scores"])
app.include_router(case_studies.router, prefix="/api/case-studies", tags=["case-studies"])
app.include_router(guidance.router, prefix="/api/guidance", tags=["guidance"])

@app.get("/")
def root():
    return {"message": "ICP Scoring API is running"}

@app.get("/health")
def health_check():
    return {"status": "healthy"}

