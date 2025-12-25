from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime
from app.schemas.target_company import TargetCompanyResponse

class ICPScoreBase(BaseModel):
    score: float
    confidence: Optional[float] = None
    confidence_breakdown: Optional[Dict[str, Any]] = None  # Breakdown of confidence components
    positive_factors: Optional[List[str]] = None
    negative_factors: Optional[List[str]] = None
    reasoning: Optional[str] = None
    ai_error: Optional[str] = None  # Error message if AI scoring failed

class ICPScoreCreate(BaseModel):
    target_company_name: str
    target_company_website: Optional[str] = None

class RegenerateScoreRequest(BaseModel):
    product_service: Optional[str] = None
    target_company_context: Optional[str] = None

class GuestScoreRequest(BaseModel):
    target_company_name: str
    target_company_website: Optional[str] = None
    user_company_name: Optional[str] = None
    user_company_website: Optional[str] = None
    product_service: Optional[str] = None
    target_company_context: Optional[str] = None

class GuestScoreResponse(ICPScoreBase):
    target_company_name: str
    target_company_website: Optional[str] = None
    target_company_context: Optional[str] = None

class ICPScoreResponse(ICPScoreBase):
    id: int
    user_id: int
    target_company_id: int
    target_company: TargetCompanyResponse
    target_company_context: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True
