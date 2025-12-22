from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app.models import User, TargetCompany, ICPScore, UserCompany, GuidanceRule, CaseStudy
from app.schemas import ICPScoreResponse, ICPScoreCreate, BulkScoreRequest, BulkScoreResponse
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
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Regenerate ICP score for an existing score record"""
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
    
    # Generate new score (pass is_regenerate=True to ensure fresh research)
    scorer = ICPScorer(db)
    score_result = scorer.score_company(
        current_user,
        target_company,
        user_company,
        guidance_rules,
        case_studies,
        is_regenerate=True
    )
    
    # Update existing score
    existing_score.score = score_result["score"]
    existing_score.confidence = score_result["confidence"]
    existing_score.positive_factors = score_result["positive_factors"]
    existing_score.negative_factors = score_result["negative_factors"]
    existing_score.reasoning = score_result["reasoning"]
    existing_score.ai_error = score_result.get("ai_error")
    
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

