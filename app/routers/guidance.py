from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app.models import User, GuidanceRule
from app.schemas import GuidanceRuleResponse, GuidanceRuleCreate
from app.auth import get_current_active_user

router = APIRouter()

@router.post("/", response_model=GuidanceRuleResponse)
def create_guidance_rule(
    rule: GuidanceRuleCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    db_rule = GuidanceRule(
        user_id=current_user.id,
        **rule.model_dump()
    )
    db.add(db_rule)
    db.commit()
    db.refresh(db_rule)
    return db_rule

@router.get("/", response_model=List[GuidanceRuleResponse])
def get_guidance_rules(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    rules = db.query(GuidanceRule).filter(
        GuidanceRule.user_id == current_user.id
    ).order_by(GuidanceRule.created_at.desc()).all()
    return rules

@router.put("/{rule_id}", response_model=GuidanceRuleResponse)
def update_guidance_rule(
    rule_id: int,
    rule: GuidanceRuleCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    db_rule = db.query(GuidanceRule).filter(
        GuidanceRule.id == rule_id,
        GuidanceRule.user_id == current_user.id
    ).first()
    
    if not db_rule:
        raise HTTPException(status_code=404, detail="Guidance rule not found")
    
    db_rule.rule_type = rule.rule_type
    db_rule.rule_value = rule.rule_value
    db_rule.description = rule.description
    
    db.commit()
    db.refresh(db_rule)
    return db_rule

@router.delete("/{rule_id}")
def delete_guidance_rule(
    rule_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    db_rule = db.query(GuidanceRule).filter(
        GuidanceRule.id == rule_id,
        GuidanceRule.user_id == current_user.id
    ).first()
    
    if not db_rule:
        raise HTTPException(status_code=404, detail="Guidance rule not found")
    
    db.delete(db_rule)
    db.commit()
    
    return {"message": "Guidance rule deleted successfully"}

