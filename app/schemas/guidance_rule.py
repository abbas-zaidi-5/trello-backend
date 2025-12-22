from pydantic import BaseModel
from typing import Optional, Dict, Any
from datetime import datetime

class GuidanceRuleBase(BaseModel):
    rule_type: str
    rule_value: Dict[str, Any]
    description: Optional[str] = None

class GuidanceRuleCreate(GuidanceRuleBase):
    pass

class GuidanceRuleResponse(GuidanceRuleBase):
    id: int
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True
