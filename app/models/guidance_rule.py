from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class GuidanceRule(Base):
    __tablename__ = "guidance_rules"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    rule_type = Column(String, nullable=False)  # 'description', 'employee_threshold', 'office_threshold', 'industry', etc.
    rule_value = Column(JSON)  # Flexible storage for different rule types
    description = Column(Text)  # Human-readable description
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="guidance_rules")
