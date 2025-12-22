import os
import PyPDF2
from docx import Document
from typing import Optional

class FileProcessor:
    @staticmethod
    def extract_text_from_pdf(file_path: str) -> Optional[str]:
        """Extract text from PDF file"""
        try:
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                text = ""
                for page in pdf_reader.pages:
                    text += page.extract_text() + "\n"
                return text
        except Exception as e:
            print(f"Error extracting text from PDF: {e}")
            return None
    
    @staticmethod
    def extract_text_from_docx(file_path: str) -> Optional[str]:
        """Extract text from DOCX file"""
        try:
            doc = Document(file_path)
            text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
            return text
        except Exception as e:
            print(f"Error extracting text from DOCX: {e}")
            return None
    
    @staticmethod
    def extract_text(file_path: str, file_type: str) -> Optional[str]:
        """Extract text based on file type"""
        if file_type.lower() == 'pdf':
            return FileProcessor.extract_text_from_pdf(file_path)
        elif file_type.lower() in ['docx', 'doc']:
            return FileProcessor.extract_text_from_docx(file_path)
        else:
            return None

