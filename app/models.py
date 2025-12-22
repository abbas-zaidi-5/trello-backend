# Re-export from models folder for backward compatibility
from app.models import (
    User,
    UserCompany,
    TargetCompany,
    ICPScore,
    CaseStudy,
    GuidanceRule,
)

__all__ = [
    "User",
    "UserCompany",
    "TargetCompany",
    "ICPScore",
    "CaseStudy",
    "GuidanceRule",
]
