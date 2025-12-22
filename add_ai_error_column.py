"""
Script to add ai_error column to icp_scores table.
Run this once to update your database schema.
"""
import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Load environment variables
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Get database URL
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./icp_scoring.db")

# Create engine
if DATABASE_URL.startswith("postgresql"):
    engine = create_engine(DATABASE_URL)
else:
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

def add_ai_error_column():
    """Add ai_error column to icp_scores table."""
    try:
        with engine.connect() as conn:
            # Check if column already exists (PostgreSQL)
            if DATABASE_URL.startswith("postgresql"):
                result = conn.execute(text("""
                    SELECT column_name 
                    FROM information_schema.columns 
                    WHERE table_name = 'icp_scores' AND column_name = 'ai_error'
                """))
                if result.fetchone():
                    print("Column 'ai_error' already exists. Skipping.")
                    conn.commit()
                    return
            
            # Add the column
            conn.execute(text("ALTER TABLE icp_scores ADD COLUMN ai_error TEXT"))
            conn.commit()
            print("Successfully added 'ai_error' column to icp_scores table!")
            
    except Exception as e:
        if "already exists" in str(e).lower() or "duplicate column" in str(e).lower():
            print("Column 'ai_error' already exists. Skipping.")
        else:
            print(f"Error adding column: {e}")
            raise

if __name__ == "__main__":
    add_ai_error_column()

