from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime

class TargetCompanyBase(BaseModel):
    company_name: str
    company_website: Optional[str] = None

class TargetCompanyCreate(TargetCompanyBase):
    pass

class TargetCompanyResponse(TargetCompanyBase):
    id: int
    employee_count: Optional[int] = None
    number_of_offices: Optional[int] = None
    industries: Optional[List[str]] = None
    geographic_presence: Optional[List[str]] = None
    additional_data: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True
