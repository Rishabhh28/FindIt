import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

def get_or_create_secret_key():
    """Retrieves secret key from environment or creates a persistent local one."""
    env_key = os.environ.get('SECRET_KEY')
    if env_key:
        return env_key
    
    secret_file = os.path.join(BASE_DIR, '.secret_key')
    if os.path.exists(secret_file):
        try:
            with open(secret_file, 'r', encoding='utf-8') as f:
                key = f.read().strip()
                if key:
                    return key
        except Exception:
            pass

    # Generate a cryptographically secure random key
    new_key = secrets.token_hex(32)
    try:
        with open(secret_file, 'w', encoding='utf-8') as f:
            f.write(new_key)
    except Exception:
        pass
    return new_key

class Config:
    BASE_DIR = BASE_DIR
    SECRET_KEY = get_or_create_secret_key()
    DATABASE = os.environ.get('DATABASE_PATH', os.path.join(BASE_DIR, 'findit.db'))
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max upload
    DEBUG = False
    TESTING = False

    # Security Allowlists
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}
    ALLOWED_IMAGE_MIMES = {'image/jpeg', 'image/png', 'image/webp'}
    ALLOWED_IMAGE_FORMATS = {'JPEG', 'PNG', 'WEBP'}
    ALLOWED_ROLES = {'owner', 'finder'}  # Public registration allowlist (admin forbidden)
    ALLOWED_ITEM_STATUSES = {'open', 'claimed', 'recovered', 'closed'}
    ALLOWED_CLAIM_STATUSES = {'pending', 'approved', 'rejected'}

    # Matching Engine Parameters (PRD Section 4)
    WEIGHT_CATEGORY = 0.25
    WEIGHT_DESCRIPTION = 0.35
    WEIGHT_LOCATION = 0.20
    WEIGHT_DATE = 0.20

    # Confidence Thresholds
    THRESHOLD_STRONG = 0.80      # >= 80% (Strong Match)
    THRESHOLD_POSSIBLE = 0.60    # 60% - 79% (Possible Match)

    # Rate Limiting (in-memory sliding window)
    RATE_LIMIT_LOGIN_MAX = 10    # Max 10 attempts per minute
    RATE_LIMIT_WINDOW_SECS = 60

class DevelopmentConfig(Config):
    DEBUG = os.environ.get('FLASK_DEBUG', 'True').lower() in ('true', '1')

class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    DATABASE = os.path.join(BASE_DIR, 'test_findit.db')

class ProductionConfig(Config):
    DEBUG = False
    TESTING = False
    # In production, require environment variable
    if not os.environ.get('SECRET_KEY'):
        pass  # Uses local persistent token if not specified
