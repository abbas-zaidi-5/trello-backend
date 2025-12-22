from pydantic import BaseModel
from typing import List
from app.schemas.target_company import TargetCompanyCreate
from app.schemas.icp_score import ICPScoreResponse

class BulkScoreRequest(BaseModel):
    companies: List[TargetCompanyCreate]

class BulkScoreResponse(BaseModel):
    results: List[ICPScoreResponse]
