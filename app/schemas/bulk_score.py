from pydantic import BaseModel
from typing import List, Optional
from app.schemas.target_company import TargetCompanyCreate
from app.schemas.icp_score import ICPScoreResponse, GuestScoreResponse

class BulkScoreRequest(BaseModel):
    companies: List[TargetCompanyCreate]

class BulkScoreResponse(BaseModel):
    results: List[ICPScoreResponse]

class GuestBulkScoreRequest(BaseModel):
    companies: List[TargetCompanyCreate]
    user_company_name: Optional[str] = None
    user_company_website: Optional[str] = None
    product_service: Optional[str] = None

class GuestBulkScoreResponse(BaseModel):
    results: List[GuestScoreResponse]
