from sqlalchemy import Column, Integer, String, DateTime, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class TargetCompany(Base):
    __tablename__ = "target_companies"
    
    id = Column(Integer, primary_key=True, index=True)
    company_name = Column(String, nullable=False, index=True)
    company_website = Column(String)
    employee_count = Column(Integer)
    number_of_offices = Column(Integer)
    industries = Column(JSON)  # List of industries
    geographic_presence = Column(JSON)  # List of countries/regions
    additional_data = Column(JSON)  # Store any additional company data
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    icp_scores = relationship("ICPScore", back_populates="target_company")
