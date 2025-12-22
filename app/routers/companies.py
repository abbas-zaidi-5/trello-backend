from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User, UserCompany
from app.schemas import UserCompanyResponse, UserCompanyCreate
from app.auth import get_current_active_user

router = APIRouter()

@router.post("/user-company", response_model=UserCompanyResponse)
def create_or_update_user_company(
    company: UserCompanyCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    # Check if user already has a company
    db_company = db.query(UserCompany).filter(
        UserCompany.user_id == current_user.id
    ).first()
    
    if db_company:
        # Update existing
        db_company.company_name = company.company_name
        db_company.company_website = company.company_website
        db_company.product_service = company.product_service
    else:
        # Create new
        db_company = UserCompany(
            user_id=current_user.id,
            **company.model_dump()
        )
        db.add(db_company)
    
    db.commit()
    db.refresh(db_company)
    return db_company

@router.get("/user-company", response_model=UserCompanyResponse)
def get_user_company(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    db_company = db.query(UserCompany).filter(
        UserCompany.user_id == current_user.id
    ).first()
    
    if not db_company:
        raise HTTPException(status_code=404, detail="User company not found")
    
    return db_company

