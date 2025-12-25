from sqlalchemy import Column, Integer, Float, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class ICPScore(Base):
    __tablename__ = "icp_scores"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_company_id = Column(Integer, ForeignKey("target_companies.id"), nullable=False)
    score = Column(Float, nullable=False)  # Score from 0 to 5
    confidence = Column(Float)  # Confidence level from 0 to 1
    confidence_breakdown = Column(JSON)  # Breakdown of confidence score components
    positive_factors = Column(JSON)  # List of positive factors
    negative_factors = Column(JSON)  # List of negative factors
    reasoning = Column(Text)  # Detailed reasoning for the score
    ai_error = Column(Text)  # Error message if AI scoring failed
    target_company_context = Column(Text)  # Additional context about the target company provided during regeneration
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="icp_scores")
    target_company = relationship("TargetCompany", back_populates="icp_scores")
