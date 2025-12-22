from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class CaseStudyBase(BaseModel):
    filename: str

class CaseStudyResponse(CaseStudyBase):
    id: int
    user_id: int
    file_type: Optional[str] = None
    file_size: Optional[int] = None
    created_at: datetime
    
    class Config:
        from_attributes = True
