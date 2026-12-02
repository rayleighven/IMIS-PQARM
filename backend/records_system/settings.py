"""
Django settings for records_system project.
Office Document Records Management System.
"""

from pathlib import Path
from datetime import timedelta
import environ

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Initialize environment variables
env = environ.Env(
    DEBUG=(bool, False),
)

# Read backend/.env file if it exists
env_file = BASE_DIR / '.env'
if env_file.exists():
    environ.Env.read_env(env_file)

# Security settings
SECRET_KEY = env('SECRET_KEY')
DEBUG = env.bool('DEBUG', default=False)
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=['localhost', '127.0.0.1', 'testserver'])

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',

    # Security & Brute-force protection
    'axes',

    # Custom Office System Apps
    'accounts.apps.AccountsConfig',
    'documents.apps.DocumentsConfig',
    'announcements.apps.AnnouncementsConfig',
    'reminders.apps.RemindersConfig',
    'dashboard.apps.DashboardConfig',
    'reports.apps.ReportsConfig',
    'auditlog.apps.AuditlogConfig',
    'compliance.apps.ComplianceConfig',
    'backups.apps.BackupsConfig',
    'offices',
    'activities',
    'internalaudit',
    'officeprofile.apps.OfficeProfileConfig',
]

AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'accounts.middleware.TemporaryPasswordMiddleware',
    'accounts.middleware.PrivacyPolicyMiddleware',
    'accounts.middleware.SecurityHeadersMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'axes.middleware.AxesMiddleware',
]

ROOT_URLCONF = 'records_system.urls'

# Templates configuration pointing to frontend/templates
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR.parent / 'frontend' / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'reminders.context_processors.reminder_count',
                'workspace.navigation.sidebar_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'records_system.wsgi.application'

# Database configuration (PostgreSQL via psycopg)
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DB_NAME'),
        'USER': env('DB_USER'),
        'PASSWORD': env('DB_PASSWORD'),
        'HOST': env('DB_HOST', default='127.0.0.1'),
        'PORT': env('DB_PORT', default=5432),
        'OPTIONS': {
            # Enforce SSL on the database connection in production
            # 'sslmode': 'require',
            'connect_timeout': 10,
        },
        'CONN_MAX_AGE': 60,
    }
}

# Custom User Model
from django.core.exceptions import ImproperlyConfigured
if DATABASES['default']['NAME'] not in ('pqarm_imis_db', 'pqarm_imis_test'):
    raise ImproperlyConfigured('IMIS must use its dedicated pqarm_imis_db database.')
DATABASES['default']['TEST'] = {'NAME': 'pqarm_imis_test'}
PQARM_PORT = 8081
BACKUP_DIR = BASE_DIR.parent / '.runtime' / 'backups'

AUTH_USER_MODEL = 'accounts.User'

# Password validation — strengthened with complexity rules
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 10},  # Raised from 8 to 10 characters
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
    {
        # Enforce at least one uppercase, one lowercase, one digit, one special char
        'NAME': 'accounts.validators.PasswordComplexityValidator',
    },
]

# Axes Configuration (Lockout after 5 failed attempts for 15 minutes)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = 'accounts/lockout.html'
AXES_HANDLER = 'axes.handlers.database.AxesDatabaseHandler'
# Lock by username AND IP to thwart distributed brute-force from one IP
AXES_LOCKOUT_PARAMETERS = ['username', 'ip_address']

# ─── Session Security ────────────────────────────────────────────────────────
SESSION_COOKIE_AGE = env.int('SESSION_COOKIE_AGE', default=28800)   # 8 hours
SESSION_COOKIE_NAME = 'pqarm_imis_session'
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True       # Block JS from reading the session cookie
SESSION_COOKIE_SAMESITE = 'Lax'     # CSRF mitigation (keep Lax for intranet links)
SESSION_COOKIE_SECURE = env.bool('SESSION_COOKIE_SECURE', default=False)
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

# ─── CSRF Hardening ──────────────────────────────────────────────────────────
CSRF_COOKIE_HTTPONLY = False         # Must remain False so JS can read it for AJAX
CSRF_COOKIE_NAME = 'pqarm_imis_csrf'
CSRF_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = env.bool('CSRF_COOKIE_SECURE', default=False)
CSRF_FAILURE_VIEW = 'records_system.views.csrf_failure'

# ─── Clickjacking / XSS / Content Sniffing Headers ──────────────────────────
X_FRAME_OPTIONS = 'SAMEORIGIN'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True    # Retained for legacy IE; handled via CSP too

# ─── HTTPS / HSTS (enable when TLS is terminated at the server) ──────────────
SECURE_SSL_REDIRECT = env.bool('SECURE_SSL_REDIRECT', default=False)
if env.bool('PQARM_TRUST_PROXY_SSL_HEADER', default=False):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_HSTS_SECONDS = env.int('SECURE_HSTS_SECONDS', default=0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', default=False)
SECURE_HSTS_PRELOAD = env.bool('SECURE_HSTS_PRELOAD', default=False)

# Internationalization & Time Zone
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Manila'
USE_I18N = True
USE_TZ = True

# Date formats
DATE_FORMAT = 'Y-m-d'
DATETIME_FORMAT = 'Y-m-d H:i:s'

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [
    BASE_DIR.parent / 'frontend' / 'static',
]
STATIC_ROOT = BASE_DIR / 'staticfiles'

# WhiteNoise storage configuration
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}
WHITENOISE_MANIFEST_STRICT = False

# Media files (Uploaded records & attachments)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Authentication URLs
LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = 'accounts:login'

# Account credentials go directly to the user's mailbox. Never use console or
# file-based email backends: these would expose temporary passwords to operators.
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = env('EMAIL_HOST', default='')
EMAIL_PORT = env.int('EMAIL_PORT', default=587)
EMAIL_HOST_USER = env('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')
EMAIL_USE_TLS = env.bool('EMAIL_USE_TLS', default=True)
EMAIL_USE_SSL = env.bool('EMAIL_USE_SSL', default=False)
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL', default='')
IMIS_PUBLIC_URL = env('IMIS_PUBLIC_URL', default='http://127.0.0.1:8081').rstrip('/')
IMIS_TEMPORARY_PASSWORD_HOURS = 24

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ─── File Upload Security ────────────────────────────────────────────────────
# Hard-cap on request body / upload size (10 MB + overhead)
DATA_UPLOAD_MAX_MEMORY_SIZE = 11 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 200
