from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class UserCompanyBase(BaseModel):
    company_name: str
    company_website: Optional[str] = None
    product_service: Optional[str] = None

class UserCompanyCreate(UserCompanyBase):
    pass

class UserCompanyResponse(UserCompanyBase):
    id: int
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True
