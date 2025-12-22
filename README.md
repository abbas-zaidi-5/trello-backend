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


# Google Drive Integration Setup

This guide will help you set up Google Drive integration for storing case study files.

## Option 1: Using Service Account (Recommended for Production)

1. **Create a Service Account:**
   - Go to [Google Cloud Console](https://console.cloud.google.com/)
   - Create a new project or select an existing one
   - Enable the Google Drive API
   - Go to "Credentials" → "Create Credentials" → "Service Account"
   - Create a service account and download the JSON key file

2. **Share Google Drive Folder with Service Account:**
   - Open your Google Drive folder
   - Right-click → Share
   - Add the service account email (found in the JSON key file, e.g., `your-service@project-id.iam.gserviceaccount.com`)
   - Give it "Editor" permissions

3. **Get Folder ID:**
   - Create or navigate to the folder where you want to store case studies in Google Drive
   - Open the folder in a web browser
   - The folder ID is in the URL: `https://drive.google.com/drive/folders/FOLDER_ID_HERE`
   - Copy the `FOLDER_ID_HERE` part (it's a long string of letters and numbers)

4. **Configure Environment Variables:**
   Add to your `.env` file:
   ```
   USE_GOOGLE_DRIVE=true
   GOOGLE_SERVICE_ACCOUNT_FILE=path/to/your-service-account-key.json
   GOOGLE_DRIVE_FOLDER_ID=your-folder-id-here
   ```

## Option 2: Using OAuth (For Development/Personal Use)

1. **Create OAuth Credentials:**
   - Go to [Google Cloud Console](https://console.cloud.google.com/)
   - Create a new project or select an existing one
   - Enable the Google Drive API
   - Go to "Credentials" → "Create Credentials" → "OAuth client ID"
   - Choose "Desktop app" as the application type
   - Download the credentials JSON file
   - Rename it to `credentials.json` and place it in the `trello-backend` directory

2. **Get Folder ID:**
   - Create or navigate to the folder where you want to store case studies in Google Drive
   - Open the folder in a web browser
   - The folder ID is in the URL: `https://drive.google.com/drive/folders/FOLDER_ID_HERE`
   - Copy the `FOLDER_ID_HERE` part (it's a long string of letters and numbers)

3. **Configure Environment Variables:**
   Add to your `.env` file:
   ```
   USE_GOOGLE_DRIVE=true
   GOOGLE_DRIVE_FOLDER_ID=your-folder-id-here
   ```

4. **First Run Authentication:**
   - When you first run the application, it will open a browser window
   - Sign in with your Google account
   - Grant permissions to access Google Drive
   - A `token.pickle` file will be created for future use

## Installation

Install the required Python packages:

```bash
pip install -r requirements.txt
```

Or install Google Drive packages separately:

```bash
pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib
```

## Database Migration

If you have an existing database, run the migration script to add the `google_drive_file_id` column:

```bash
python migrate_add_google_drive_column.py
```

This will add the new column without affecting existing data.

## Notes

- If `USE_GOOGLE_DRIVE` is not set or set to `false`, files will be stored locally as before
- The system will automatically fall back to local storage if Google Drive upload fails
- Files uploaded to Google Drive will have their `google_drive_file_id` stored in the database
- Local file path will be `None` for files stored only in Google Drive
