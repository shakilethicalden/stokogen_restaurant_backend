from datetime import timedelta
import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


SECRET_KEY =os.getenv("SECRET_KEY")
DEBUG = os.getenv("DEBUG") == "True"
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS").split(",")



# Application definition

INSTALLED_APPS = [
    # Must come first: makes runserver serve WebSockets too.
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    
    #--Third party apps
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'drf_spectacular',
    
    #--Custom apps
    "users_auth",
    "branches",
    "menu_management",
    "staff_management",
    "order_management",
    "inventory_purchasing_management",
    "kitchen_management",
    "reports",
    "realtime",
    "billing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "stokogen_restaurant_backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "stokogen_restaurant_backend.wsgi.application"
ASGI_APPLICATION = "stokogen_restaurant_backend.asgi.application"

# Real-time updates (ws/updates/). Use Redis in production so every server process shares events;
# the in-memory layer only works within a single process.
REDIS_URL = os.getenv("REDIS_URL", "")
CHANNEL_LAYERS = {
    "default": (
        {"BACKEND": "channels_redis.core.RedisChannelLayer", "CONFIG": {"hosts": [REDIS_URL]}}
        if REDIS_URL else {"BACKEND": "channels.layers.InMemoryChannelLayer"}
    ),
}


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

# DB_ENGINE=postgresql or sqlite. By default SQLite in DEBUG and PostgreSQL otherwise, as before; set
# DB_ENGINE=postgresql locally to develop and run tests on the same database as the server.
DB_ENGINE = (os.getenv("DB_ENGINE") or ("sqlite" if DEBUG else "postgresql")).strip().lower()

if DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME"),
            "USER": os.getenv("DB_USER"),
            "PASSWORD": os.getenv("DB_PASSWORD"),
            "HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    }

# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = "en-us"

# Datetimes are stored in UTC. Local dates/times use each business's or branch's own time_zone.
TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = '/static/'
MEDIA_URL = '/media/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_ROOT = BASE_DIR / 'media'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedStaticFilesStorage'



# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True") == "True"
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "False") == "True"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER or "no-reply@stokogen.com")
# Seconds to wait on the SMTP server before giving up, so a slow server can't hang a worker.
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))
# Send OTP, receipt and notification emails in a background thread instead of inside the request.
EMAIL_ASYNC = os.getenv("EMAIL_ASYNC", "True") == "True"
ANNOUNCEMENT_EMAIL_BATCH_SIZE = int(os.getenv("ANNOUNCEMENT_EMAIL_BATCH_SIZE", "50"))

# Errors and warnings go to the console, so on the server `journalctl -u <service>` shows full tracebacks
# (without this, Django only emails 500 errors to ADMINS when DEBUG is off).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL", "WARNING")},
    "loggers": {
        "django": {"handlers": ["console"], "level": os.getenv("DJANGO_LOG_LEVEL", "WARNING"), "propagate": False},
    },
}

# Optional sign-in page link added to the login-details email sent to new accounts.
FRONTEND_LOGIN_URL = os.getenv("FRONTEND_LOGIN_URL", "")

# Email the business owner, branch manager and warehouse incharge when stock drops to the reorder level.
LOW_STOCK_EMAIL_ALERTS = os.getenv("LOW_STOCK_EMAIL_ALERTS", "True") == "True"

# Free trials a super admin grants with POST /api/businesses/{id}/grant-trial/.
TRIAL_DEFAULT_DAYS = int(os.getenv("TRIAL_DEFAULT_DAYS", "14"))
TRIAL_MAX_DAYS = int(os.getenv("TRIAL_MAX_DAYS", "90"))

# After a subscription ends, the business keeps full access for this many days, then becomes read-only.
SUBSCRIPTION_GRACE_DAYS = int(os.getenv("SUBSCRIPTION_GRACE_DAYS", "3"))
# Days before the end date when send_subscription_reminders emails the owner.
SUBSCRIPTION_REMINDER_DAYS = [int(day) for day in os.getenv("SUBSCRIPTION_REMINDER_DAYS", "7,3,1").split(",")]
# Local hour (0-23) in each business's own time zone when its reminder is sent. Run the command every hour.
SUBSCRIPTION_REMINDER_HOUR = int(os.getenv("SUBSCRIPTION_REMINDER_HOUR", "9"))

# Public order invoice links shared with guests (e.g. on WhatsApp). The frontend page that shows them;
# "{token}" is replaced by the order's share_token. Empty: orders return share_url null and only share_token.
PUBLIC_INVOICE_URL = os.getenv("PUBLIC_INVOICE_URL", "")
# Days a link works after it was created or rotated; 0 = no expiry.
PUBLIC_INVOICE_LINK_DAYS = int(os.getenv("PUBLIC_INVOICE_LINK_DAYS", "0"))

# Platform billing (what businesses pay Stokogen). Plan prices, invoices and income are in this currency.
PLATFORM_CURRENCY = os.getenv("PLATFORM_CURRENCY", "INR")
# Revenue and signup reports group days and months in this zone.
PLATFORM_TIME_ZONE = os.getenv("PLATFORM_TIME_ZONE", "Asia/Kolkata")
# Days a business has to pay an invoice. Super admins can change this and the next one in platform settings.
INVOICE_DUE_DAYS = int(os.getenv("INVOICE_DUE_DAYS", "7"))
# When send_invoice_reminders emails about an unpaid invoice: days before (+), on (0) and after (-) the due date.
INVOICE_REMINDER_DAYS = [int(day) for day in os.getenv("INVOICE_REMINDER_DAYS", "3,0,-3,-7").split(",")]

# Reservations hold their tables from this many minutes before the start time until the end.
RESERVATION_HOLD_MINUTES = int(os.getenv("RESERVATION_HOLD_MINUTES", "30"))

# A clock-in is linked to a shift that starts within this many minutes, or is already running.
CLOCK_IN_EARLY_MINUTES = int(os.getenv("CLOCK_IN_EARLY_MINUTES", "120"))

# Email OTP for password reset/change: lifetime in seconds of the OTP and of the verification token.
PASSWORD_OTP_TIMEOUT = int(os.getenv("PASSWORD_OTP_TIMEOUT", "600"))
PASSWORD_OTP_MAX_ATTEMPTS = int(os.getenv("PASSWORD_OTP_MAX_ATTEMPTS", "5"))


# REST Framework settings
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'users_auth.authentication.AccountJWTAuthentication',
    ),
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_THROTTLE_RATES': {
        'password_otp': os.getenv("PASSWORD_OTP_THROTTLE_RATE", "5/hour"),
        'password_otp_verify': os.getenv("PASSWORD_OTP_VERIFY_THROTTLE_RATE", "20/hour"),
        # Public invoice links (no login), per client IP.
        'public_invoice': os.getenv("PUBLIC_INVOICE_THROTTLE_RATE", "60/minute"),
    },
    # 'DEFAULT_PERMISSION_CLASSES': (
    #     'rest_framework.permissions.IsAuthenticated',
    # ),
}

# OpenAPI schema generated from the code: /api/schema/, Swagger UI at /api/docs/, ReDoc at /api/redoc/.
# Public by default only in DEBUG; set API_DOCS_PUBLIC=True to serve it in production.
API_DOCS_PUBLIC = os.getenv("API_DOCS_PUBLIC", str(DEBUG)) == "True"
SPECTACULAR_SETTINGS = {
    'TITLE': 'Stokogen Restaurant API',
    'DESCRIPTION': 'Restaurant management backend. Most responses are wrapped as {"success", "message", "data"}; '
                   'see API_DOCUMENTATION.md for business rules.',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SCHEMA_PATH_PREFIX': r'/api/',
    'SWAGGER_UI_SETTINGS': {'persistAuthorization': True},
    'POSTPROCESSING_HOOKS': ['drf_spectacular.hooks.postprocess_schema_enums', 'core.schema.uuid_path_ids'],
}

# JWT Settings
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=4),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY,
    'VERIFYING_KEY': None,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
    'TOKEN_TYPE_CLAIM': 'token_type',
}

# CORS settings
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5500",
    "http://localhost:3000",
    "https://stokgen-resturent-portal.vercel.app",
    "https://stokogenrestu.mrshakil.com"
]

CORS_ALLOW_HEADERS = [
    'content-type',
    'authorization',
    'x-requested-with',
    'x-timezone',
]

CORS_ALLOW_METHODS = [
    'GET',
    'POST',
    'PUT',
    'PATCH',
    'DELETE',
    'OPTIONS',
]

CORS_ALLOW_CREDENTIALS = True

AUTH_USER_MODEL = "users_auth.User"
