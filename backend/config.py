import os

# ─────────────────────────────────────────────────────────────────────────────
# Database Configuration
# ─────────────────────────────────────────────────────────────────────────────
DATABASE_CONNECTION_STRING = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=DESKTOP-E4OHDFT;"
    "DATABASE=Poultry_DB;"
    "Trusted_Connection=yes;"
    "TrustServerCertificate=yes;"
)

# ─────────────────────────────────────────────────────────────────────────────
# Local Development Connection (used only when USE_LOCAL_DB=1 is set)
# Production string above is NOT modified.
# ─────────────────────────────────────────────────────────────────────────────
LOCAL_DATABASE_CONNECTION_STRING = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=.\\MSSQLSERVER2;"
    "DATABASE=Poultry_DB;"
    "Trusted_Connection=yes;"
)

# ─────────────────────────────────────────────────────────────────────────────
# Flask App Configuration
# ─────────────────────────────────────────────────────────────────────────────
SECRET_KEY = os.environ.get('SECRET_KEY', 'your_secret_key')
SESSION_PERMANENT = False
UPLOAD_FOLDER_NAME = 'uploads'
