# ICP Scoring Backend

FastAPI backend for the ICP Scoring application.

## Setup

1. Create a virtual environment (if not already created):
```bash
python -m venv venv
```

2. Activate the virtual environment:
```bash
# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Create a `.env` file in the `trello-backend` directory:
```bash
cp .env.example .env
```

5. Update the `.env` file with your configuration:
- `SECRET_KEY`: A random secret key for JWT token signing
- `DATABASE_URL`: Database connection string (default: SQLite)
- `OPENAI_API_KEY`: Your OpenAI API key (optional, will use mock scoring if not provided)
- `AWS_ACCESS_KEY_ID`: AWS access key for S3 storage
- `AWS_SECRET_ACCESS_KEY`: AWS secret access key for S3 storage
- `AWS_S3_BUCKET_NAME`: S3 bucket name for storing case studies (default: icp-scoring-case-studies)
- `AWS_REGION`: AWS region (default: us-east-1)

6. Run the server:
```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

The API will be available at `http://localhost:8000`

API documentation will be available at `http://localhost:8000/docs`

## Database

The application uses SQLite by default. The database file will be created automatically at `icp_scoring.db` in the backend directory.

To use PostgreSQL or another database, update the `DATABASE_URL` in your `.env` file.

## API Endpoints

- `/api/auth/register` - User registration
- `/api/auth/login` - User login
- `/api/auth/me` - Get current user
- `/api/companies/user-company` - Create/update user company info
- `/api/icp-scores/` - Create/get ICP scores
- `/api/icp-scores/bulk` - Bulk score companies
- `/api/case-studies/` - Upload/manage case studies
- `/api/guidance/` - Manage guidance rules
