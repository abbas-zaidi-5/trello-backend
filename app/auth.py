# Re-export from helpers for backward compatibility
from app.helpers.auth import (
    verify_password,
    get_password_hash,
    create_access_token,
    get_user_by_email,
    authenticate_user,
    get_current_user,
    get_current_active_user,
)
import os

# Export constants
ACCESS_TOKEN_EXPIRE_MINUTES = 30 * 24 * 60  # 30 days
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-in-production")
ALGORITHM = "HS256"

