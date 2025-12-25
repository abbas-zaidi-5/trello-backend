from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from typing import List
import os
import tempfile
from app.database import get_db
from app.models import User, CaseStudy
from app.schemas import CaseStudyResponse
from app.auth import get_current_active_user
from app.services.file_processor import FileProcessor
from app.services.s3_service import S3Service

router = APIRouter()

# Initialize S3 service
try:
    s3_service = S3Service()
except Exception as e:
    print(f"Warning: S3 service initialization failed: {e}")
    print("Falling back to local storage. Make sure AWS credentials are set in .env file.")
    s3_service = None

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
    
    # Read file content
    content = await file.read()
    file_size = len(content)
    
    # Determine content type
    content_type_map = {
        'pdf': 'application/pdf',
        'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'doc': 'application/msword'
    }
    content_type = content_type_map.get(file_ext)
    
    # Try to upload to S3, fallback to local storage if it fails
    s3_key = None
    file_path = None
    
    if s3_service:
        try:
            # Try to upload to S3
            s3_key = s3_service.generate_s3_key(current_user.id, file.filename)
            s3_service.upload_file(content, s3_key, content_type)
            file_path = s3_key  # Store S3 key in file_path field
            print(f"Successfully uploaded file to S3: {s3_key}")
        except Exception as s3_error:
            # S3 upload failed, fallback to local storage
            print(f"S3 upload failed: {str(s3_error)}")
            print("Falling back to local storage...")
            user_upload_dir = os.path.join("uploads/case_studies", str(current_user.id))
            os.makedirs(user_upload_dir, exist_ok=True)
            file_path = os.path.join(user_upload_dir, file.filename)
            with open(file_path, 'wb') as out_file:
                out_file.write(content)
            print(f"File saved locally: {file_path}")
    else:
        # No S3 service available, use local storage
        user_upload_dir = os.path.join("uploads/case_studies", str(current_user.id))
        os.makedirs(user_upload_dir, exist_ok=True)
        file_path = os.path.join(user_upload_dir, file.filename)
        with open(file_path, 'wb') as out_file:
            out_file.write(content)
    
    # Extract text - need to save to temp file for processing
    processor = FileProcessor()
    temp_file_path = None
    try:
        # Check if file_path is an S3 key (starts with case_studies/) or local path
        if s3_service and file_path and file_path.startswith("case_studies/"):
            # Download from S3 to temp file for text extraction
            temp_file_path = s3_service.download_to_temp_file(file_path, f".{file_ext}")
            extracted_text = processor.extract_text(temp_file_path, file_ext)
        else:
            # Use local file
            extracted_text = processor.extract_text(file_path, file_ext)
    finally:
        # Clean up temp file
        if temp_file_path and os.path.exists(temp_file_path):
            os.remove(temp_file_path)
    
    # Create case study record
    case_study = CaseStudy(
        user_id=current_user.id,
        filename=file.filename,
        file_path=file_path,  # This will be S3 key if using S3, or local path if not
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
    
    # Delete file from S3 or local storage
    if s3_service:
        # Check if file_path is an S3 key (starts with case_studies/)
        if case_study.file_path.startswith("case_studies/"):
            try:
                s3_service.delete_file(case_study.file_path)
            except Exception as s3_delete_error:
                print(f"Failed to delete file from S3: {s3_delete_error}")
                # Continue with database deletion even if S3 delete fails
        else:
            # Local file, try to delete
            if os.path.exists(case_study.file_path):
                try:
                    os.remove(case_study.file_path)
                except Exception as local_delete_error:
                    print(f"Failed to delete local file: {local_delete_error}")
    else:
        # Local storage only
        if os.path.exists(case_study.file_path):
            try:
                os.remove(case_study.file_path)
            except Exception as local_delete_error:
                print(f"Failed to delete local file: {local_delete_error}")
    
    db.delete(case_study)
    db.commit()
    
    return {"message": "Case study deleted successfully"}

