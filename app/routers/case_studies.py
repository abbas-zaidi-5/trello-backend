from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from typing import List
import os
import aiofiles
from app.database import get_db
from app.models import User, CaseStudy
from app.schemas import CaseStudyResponse
from app.auth import get_current_active_user
from app.services.file_processor import FileProcessor

router = APIRouter()

UPLOAD_DIR = "uploads/case_studies"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@router.post("/", response_model=CaseStudyResponse)
async def upload_case_study(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    # Validate file type
    file_ext = file.filename.split('.')[-1].lower() if '.' in file.filename else ''
    if file_ext not in ['pdf', 'docx', 'doc']:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are supported")
    
    # Save file
    user_upload_dir = os.path.join(UPLOAD_DIR, str(current_user.id))
    os.makedirs(user_upload_dir, exist_ok=True)
    
    file_path = os.path.join(user_upload_dir, file.filename)
    async with aiofiles.open(file_path, 'wb') as out_file:
        content = await file.read()
        await out_file.write(content)
    
    file_size = len(content)
    
    # Extract text
    processor = FileProcessor()
    extracted_text = processor.extract_text(file_path, file_ext)
    
    # Create case study record
    case_study = CaseStudy(
        user_id=current_user.id,
        filename=file.filename,
        file_path=file_path,
        file_type=file_ext,
        extracted_text=extracted_text,
        file_size=file_size
    )
    db.add(case_study)
    db.commit()
    db.refresh(case_study)
    
    return case_study

@router.get("/", response_model=List[CaseStudyResponse])
def get_case_studies(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    case_studies = db.query(CaseStudy).filter(
        CaseStudy.user_id == current_user.id
    ).order_by(CaseStudy.created_at.desc()).all()
    return case_studies

@router.delete("/{case_study_id}")
def delete_case_study(
    case_study_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    case_study = db.query(CaseStudy).filter(
        CaseStudy.id == case_study_id,
        CaseStudy.user_id == current_user.id
    ).first()
    
    if not case_study:
        raise HTTPException(status_code=404, detail="Case study not found")
    
    # Delete file
    if os.path.exists(case_study.file_path):
        os.remove(case_study.file_path)
    
    db.delete(case_study)
    db.commit()
    
    return {"message": "Case study deleted successfully"}

