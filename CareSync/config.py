import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.getenv('FLASK_SECRET_KEY', 'caresync-dev-secret-2024')

    # Cloud DB — falls back to SQLite for development
    SQLALCHEMY_DATABASE_URI = os.getenv(
        'MYSQL_URI',
        'sqlite:///local_db/caresync_local.db'
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Local SQLite for offline sync
    LOCAL_DB_PATH = os.path.join(os.path.dirname(__file__),
                                 'local_db', 'caresync_local.db')

    # MSG91 SMS (recommended for India)
    MSG91_API_KEY  = os.getenv('MSG91_API_KEY', '')
    MSG91_SENDER   = os.getenv('MSG91_SENDER', 'CRSYNC')

    # Twilio SMS (alternative)
    TWILIO_SID   = os.getenv('TWILIO_SID', '')
    TWILIO_AUTH  = os.getenv('TWILIO_AUTH', '')
    TWILIO_PHONE = os.getenv('TWILIO_PHONE', '')

    # Gmail SMTP
    SMTP_EMAIL    = os.getenv('SMTP_EMAIL', '')
    SMTP_PASSWORD = os.getenv('SMTP_PASSWORD', '')
    SMTP_HOST     = 'smtp.gmail.com'
    SMTP_PORT     = 587

    # SMS provider: 'msg91' or 'twilio'
    SMS_PROVIDER = os.getenv('SMS_PROVIDER', 'msg91')

    # Hospital info (shown in SMS/emails)
    HOSPITAL_NAME  = os.getenv('HOSPITAL_NAME', 'CareSync+ Health System')
    HOSPITAL_PHONE = os.getenv('HOSPITAL_PHONE', '+91 98765 00000')
    APP_URL        = os.getenv('APP_URL', 'http://localhost:5000')
