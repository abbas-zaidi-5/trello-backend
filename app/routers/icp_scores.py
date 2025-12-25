from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from typing import List, Optional
from app.database import get_db
from app.models import User, TargetCompany, ICPScore, UserCompany, GuidanceRule, CaseStudy
from app.schemas import (
    ICPScoreResponse, ICPScoreCreate, BulkScoreRequest, BulkScoreResponse,
    GuestScoreRequest, GuestScoreResponse, GuestBulkScoreRequest, GuestBulkScoreResponse,
    RegenerateScoreRequest
)
from app.auth import get_current_active_user
from app.services.icp_scorer import ICPScorer

router = APIRouter()

@router.post("/", response_model=ICPScoreResponse)
def create_icp_score(
    score_request: ICPScoreCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    # Get or create target company
    target_company = db.query(TargetCompany).filter(
        TargetCompany.company_name == score_request.target_company_name
    ).first()
    
    if not target_company:
        target_company = TargetCompany(
            company_name=score_request.target_company_name,
            company_website=score_request.target_company_website
        )
        db.add(target_company)
        db.commit()
        db.refresh(target_company)
    
    # Get user company
    user_company = db.query(UserCompany).filter(
        UserCompany.user_id == current_user.id
    ).first()
    
    # Get guidance rules
    guidance_rules = db.query(GuidanceRule).filter(
        GuidanceRule.user_id == current_user.id
    ).all()
    
    # Get case studies
    case_studies = db.query(CaseStudy).filter(
        CaseStudy.user_id == current_user.id
    ).all()
    
    # Generate score
    scorer = ICPScorer(db)
    score_result = scorer.score_company(
        current_user,
        target_company,
        user_company,
        guidance_rules,
        case_studies
    )
    
    # Create or update ICP score
    existing_score = db.query(ICPScore).filter(
        ICPScore.user_id == current_user.id,
        ICPScore.target_company_id == target_company.id
    ).first()
    
    if existing_score:
        existing_score.score = score_result["score"]
        existing_score.confidence = score_result["confidence"]
        existing_score.confidence_breakdown = score_result.get("confidence_breakdown")
        existing_score.positive_factors = score_result["positive_factors"]
        existing_score.negative_factors = score_result["negative_factors"]
        existing_score.reasoning = score_result["reasoning"]
        existing_score.ai_error = score_result.get("ai_error")
        db.commit()
        db.refresh(existing_score)
        return existing_score
    else:
        new_score = ICPScore(
            user_id=current_user.id,
            target_company_id=target_company.id,
            score=score_result["score"],
            confidence=score_result["confidence"],
            confidence_breakdown=score_result.get("confidence_breakdown"),
            positive_factors=score_result["positive_factors"],
            negative_factors=score_result["negative_factors"],
            reasoning=score_result["reasoning"],
            ai_error=score_result.get("ai_error")
        )
        db.add(new_score)
        db.commit()
        db.refresh(new_score)
        return new_score

@router.get("/", response_model=List[ICPScoreResponse])
def get_icp_scores(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    scores = db.query(ICPScore).filter(
        ICPScore.user_id == current_user.id
    ).order_by(ICPScore.created_at.desc()).all()
    return scores

@router.get("/{score_id}", response_model=ICPScoreResponse)
def get_icp_score(
    score_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    score = db.query(ICPScore).filter(
        ICPScore.id == score_id,
        ICPScore.user_id == current_user.id
    ).first()
    
    if not score:
        raise HTTPException(status_code=404, detail="ICP score not found")
    
    return score

@router.put("/{score_id}/regenerate", response_model=ICPScoreResponse)
def regenerate_icp_score(
    score_id: int,
    regenerate_request: Optional[RegenerateScoreRequest] = Body(default=None),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Regenerate ICP score for an existing score record.
    Optionally accepts product_service to update user company context before regenerating.
    """
    # Get existing score
    existing_score = db.query(ICPScore).filter(
        ICPScore.id == score_id,
        ICPScore.user_id == current_user.id
    ).first()
    
    if not existing_score:
        raise HTTPException(status_code=404, detail="ICP score not found")
    
    # Get target company
    target_company = db.query(TargetCompany).filter(
        TargetCompany.id == existing_score.target_company_id
    ).first()
    
    if not target_company:
        raise HTTPException(status_code=404, detail="Target company not found")
    
    # Get or create user company
    user_company = db.query(UserCompany).filter(
        UserCompany.user_id == current_user.id
    ).first()
    
    # Update user company with new product/service context if provided
    if regenerate_request and regenerate_request.product_service is not None:
        if user_company:
            # Update existing user company (preserve existing company_name and company_website)
            user_company.product_service = regenerate_request.product_service
        else:
            # Create new user company if it doesn't exist
            user_company = UserCompany(
                user_id=current_user.id,
                company_name="",
                company_website=None,
                product_service=regenerate_request.product_service
            )
            db.add(user_company)
        db.commit()
        db.refresh(user_company)
    
    # Get guidance rules
    guidance_rules = db.query(GuidanceRule).filter(
        GuidanceRule.user_id == current_user.id
    ).all()
    
    # Get case studies
    case_studies = db.query(CaseStudy).filter(
        CaseStudy.user_id == current_user.id
    ).all()
    
    # Generate new score (pass is_regenerate=True to ensure fresh research)
    # Pass target company context if provided
    target_company_context = regenerate_request.target_company_context if regenerate_request else None
    scorer = ICPScorer(db)
    score_result = scorer.score_company(
        current_user,
        target_company,
        user_company,
        guidance_rules,
        case_studies,
        is_regenerate=True,
        target_company_context=target_company_context
    )
    
    # Update existing score
    existing_score.score = score_result["score"]
    existing_score.confidence = score_result["confidence"]
    existing_score.confidence_breakdown = score_result.get("confidence_breakdown")
    existing_score.positive_factors = score_result["positive_factors"]
    existing_score.negative_factors = score_result["negative_factors"]
    existing_score.reasoning = score_result["reasoning"]
    existing_score.ai_error = score_result.get("ai_error")
    
    # Save target company context if provided
    if regenerate_request and regenerate_request.target_company_context is not None:
        existing_score.target_company_context = regenerate_request.target_company_context
    
    db.commit()
    db.refresh(existing_score)
    
    return existing_score

@router.delete("/{score_id}")
def delete_icp_score(
    score_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Delete an ICP score"""
    score = db.query(ICPScore).filter(
        ICPScore.id == score_id,
        ICPScore.user_id == current_user.id
    ).first()
    
    if not score:
        raise HTTPException(status_code=404, detail="ICP score not found")
    
    db.delete(score)
    db.commit()
    
    return {"message": "ICP score deleted successfully"}

@router.post("/bulk", response_model=BulkScoreResponse)
def bulk_score_companies(
    bulk_request: BulkScoreRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    results = []
    
    for company_data in bulk_request.companies:
        # Get or create target company
        target_company = db.query(TargetCompany).filter(
            TargetCompany.company_name == company_data.company_name
        ).first()
        
        if not target_company:
            target_company = TargetCompany(
                company_name=company_data.company_name,
                company_website=company_data.company_website
            )
            db.add(target_company)
            db.commit()
            db.refresh(target_company)
        
        # Get user company, guidance, case studies
        user_company = db.query(UserCompany).filter(
            UserCompany.user_id == current_user.id
        ).first()
        
        guidance_rules = db.query(GuidanceRule).filter(
            GuidanceRule.user_id == current_user.id
        ).all()
        
        case_studies = db.query(CaseStudy).filter(
            CaseStudy.user_id == current_user.id
        ).all()
        
        # Generate score
        scorer = ICPScorer(db)
        score_result = scorer.score_company(
            current_user,
            target_company,
            user_company,
            guidance_rules,
            case_studies
        )
        
        # Create score record
        new_score = ICPScore(
            user_id=current_user.id,
            target_company_id=target_company.id,
            score=score_result["score"],
            confidence=score_result["confidence"],
            confidence_breakdown=score_result.get("confidence_breakdown"),
            positive_factors=score_result["positive_factors"],
            negative_factors=score_result["negative_factors"],
            reasoning=score_result["reasoning"],
            ai_error=score_result.get("ai_error")
        )
        db.add(new_score)
        db.commit()
        db.refresh(new_score)
        results.append(new_score)
    
    return {"results": results}

@router.post("/guest", response_model=GuestScoreResponse)
def guest_score_company(
    score_request: GuestScoreRequest,
    db: Session = Depends(get_db)
):
    """
    Generate ICP score for unauthenticated users (guest scoring).
    Does not save any data to the database.
    """
    # Create a temporary TargetCompany object (not saved to DB)
    from app.models.target_company import TargetCompany
    target_company = TargetCompany(
        company_name=score_request.target_company_name,
        company_website=score_request.target_company_website
    )
    
    # Create a temporary UserCompany object if user company info is provided (not saved to DB)
    user_company = None
    if score_request.user_company_name or score_request.product_service:
        from app.models.user_company import UserCompany
        user_company = UserCompany(
            company_name=score_request.user_company_name or '',
            company_website=score_request.user_company_website,
            product_service=score_request.product_service
        )
    
    # Create a temporary User object (not saved to DB)
    # This is needed for the scorer but won't be persisted
    temp_user = User(
        id=0,  # Temporary ID
        email="guest@temp.com",
        hashed_password="",
        full_name="Guest User"
    )
    
    # No guidance rules or case studies for guest users
    guidance_rules = []
    case_studies = []
    
    # Generate score (without saving to DB)
    # Pass target_company_context if provided
    scorer = ICPScorer(db)
    score_result = scorer.score_company(
        temp_user,
        target_company,
        user_company,
        guidance_rules,
        case_studies,
        is_regenerate=False,
        target_company_context=score_request.target_company_context
    )
    
    # Return score result without saving to database
    return GuestScoreResponse(
        score=score_result["score"],
        confidence=score_result["confidence"],
        confidence_breakdown=score_result.get("confidence_breakdown"),
        positive_factors=score_result["positive_factors"],
        negative_factors=score_result["negative_factors"],
        reasoning=score_result["reasoning"],
        ai_error=score_result.get("ai_error"),
        target_company_name=score_request.target_company_name,
        target_company_website=score_request.target_company_website,
        target_company_context=score_request.target_company_context
    )

@router.post("/guest/bulk", response_model=GuestBulkScoreResponse)
def guest_bulk_score_companies(
    bulk_request: GuestBulkScoreRequest,
    db: Session = Depends(get_db)
):
    """
    Generate ICP scores for multiple companies for unauthenticated users (guest bulk scoring).
    Does not save any data to the database.
    """
    results = []
    
    # Create a temporary User object (not saved to DB)
    temp_user = User(
        id=0,  # Temporary ID
        email="guest@temp.com",
        hashed_password="",
        full_name="Guest User"
    )
    
    # Create a temporary UserCompany object if user company info is provided (not saved to DB)
    user_company = None
    if bulk_request.user_company_name or bulk_request.product_service:
        from app.models.user_company import UserCompany
        user_company = UserCompany(
            company_name=bulk_request.user_company_name or '',
            company_website=bulk_request.user_company_website,
            product_service=bulk_request.product_service
        )
    
    # No guidance rules or case studies for guest users
    guidance_rules = []
    case_studies = []
    
    scorer = ICPScorer(db)
    
    for company_data in bulk_request.companies:
        # Create a temporary TargetCompany object (not saved to DB)
        from app.models.target_company import TargetCompany
        target_company = TargetCompany(
            company_name=company_data.company_name,
            company_website=company_data.company_website
        )
        
        # Generate score (without saving to DB)
        score_result = scorer.score_company(
            temp_user,
            target_company,
            user_company,
            guidance_rules,
            case_studies
        )
        
        # Return score result without saving to database
        results.append(GuestScoreResponse(
            score=score_result["score"],
            confidence=score_result["confidence"],
            confidence_breakdown=score_result.get("confidence_breakdown"),
            positive_factors=score_result["positive_factors"],
            negative_factors=score_result["negative_factors"],
            reasoning=score_result["reasoning"],
            ai_error=score_result.get("ai_error"),
            target_company_name=company_data.company_name,
            target_company_website=company_data.company_website
        ))
    
    return {"results": results}

@router.post("/guest/regenerate", response_model=GuestScoreResponse)
def guest_regenerate_score(
    score_request: GuestScoreRequest,
    db: Session = Depends(get_db)
):
    """
    Regenerate ICP score for unauthenticated users (guest regeneration).
    Does not save any data to the database.
    """
    # Create a temporary TargetCompany object (not saved to DB)
    from app.models.target_company import TargetCompany
    target_company = TargetCompany(
        company_name=score_request.target_company_name,
        company_website=score_request.target_company_website
    )
    
    # Create a temporary UserCompany object if user company info is provided (not saved to DB)
    user_company = None
    if score_request.user_company_name or score_request.product_service:
        from app.models.user_company import UserCompany
        user_company = UserCompany(
            company_name=score_request.user_company_name or '',
            company_website=score_request.user_company_website,
            product_service=score_request.product_service
        )
    
    # Create a temporary User object (not saved to DB)
    temp_user = User(
        id=0,  # Temporary ID
        email="guest@temp.com",
        hashed_password="",
        full_name="Guest User"
    )
    
    # No guidance rules or case studies for guest users
    guidance_rules = []
    case_studies = []
    
    # Generate score with is_regenerate=True (without saving to DB)
    # Pass target_company_context if provided
    scorer = ICPScorer(db)
    score_result = scorer.score_company(
        temp_user,
        target_company,
        user_company,
        guidance_rules,
        case_studies,
        is_regenerate=True,
        target_company_context=score_request.target_company_context
    )
    
    # Return score result without saving to database
    return GuestScoreResponse(
        score=score_result["score"],
        confidence=score_result["confidence"],
        confidence_breakdown=score_result.get("confidence_breakdown"),
        positive_factors=score_result["positive_factors"],
        negative_factors=score_result["negative_factors"],
        reasoning=score_result["reasoning"],
        ai_error=score_result.get("ai_error"),
        target_company_name=score_request.target_company_name,
        target_company_website=score_request.target_company_website,
        target_company_context=score_request.target_company_context
    )

