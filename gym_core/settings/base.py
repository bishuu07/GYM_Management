"""Base settings shared by dev and prod."""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _load_env(path):
    """Tiny .env loader (KEY=VALUE per line) so we need no extra package."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(BASE_DIR / ".env")


def env(key, default=None):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    return str(env(key, default)).lower() in ("1", "true", "yes", "on")


SECRET_KEY = env("SECRET_KEY", "dev-insecure-change-me")
DEBUG = env_bool("DEBUG", False)
ALLOWED_HOSTS = [h.strip() for h in env("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "widget_tweaks",
    "rest_framework",
    "rest_framework.authtoken",
    # project apps
    "accounts",
    "gymsettings",
    "branches",
    "members",
    "plans",
    "payments",
    "attendance",
    "trainers",
    "expenses",
    "notifications",
    "reports",
    "website",
    "workouts",
    "classes",
    "inventory",
    "challenges",
    "api",
    "tenants",
]

MIDDLEWARE = [
    "tenants.middleware.TenantMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "accounts.middleware.ForcePasswordChangeMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "gymsettings.middleware.SetupWizardMiddleware",
    "branches.middleware.BranchMiddleware",
]

ROOT_URLCONF = "gym_core.urls"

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
                "django.template.context_processors.i18n",
                "gymsettings.context_processors.gym",
            ],
        },
    },
]

WSGI_APPLICATION = "gym_core.wsgi.application"

DB_PATH = env("DB_PATH", str(BASE_DIR / "db.sqlite3"))
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DB_PATH,
    },
    # Same file as default; used only for the SaaS tenant registry so it never follows a tenant switch.
    "registry": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DB_PATH,
        "TEST": {"MIRROR": "default"},
    },
}
DATABASE_ROUTERS = ["tenants.db.TenantRouter"]

# ---- SaaS (multi-gym) mode ----
SAAS_MODE = env_bool("SAAS_MODE", False)
SAAS_BASE_DOMAIN = env("SAAS_BASE_DOMAIN", "localhost")
SAAS_MONTHLY_FEE = float(env("SAAS_MONTHLY_FEE", 1500))
SAAS_TRIAL_DAYS = int(env("SAAS_TRIAL_DAYS", 14))
SAAS_PUBLIC_SIGNUP = env_bool("SAAS_PUBLIC_SIGNUP", False)  # on = gyms may register, but stay pending until approved
# How a gym is reached: "subdomain" (powerhouse.gymapp.com) or "path" (gymapp.com/g/powerhouse/).
# Use "path" on hosts that give you a single address, e.g. PythonAnywhere free.
SAAS_ROUTING = env("SAAS_ROUTING", "subdomain")
if sys.argv[1:2] == ["test"]:
    # Tests describe a single-gym install; the SaaS tests switch it on themselves with override_settings.
    SAAS_MODE, SAAS_PUBLIC_SIGNUP, SAAS_ROUTING = False, False, "subdomain"
TENANTS_DIR = BASE_DIR / "tenants_data"

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.UsernameEmailPhoneBackend"]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "reports:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ne", "नेपाली")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Kathmandu"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = env("MEDIA_ROOT", str(BASE_DIR / "media"))
STORAGES = {
    "default": {"BACKEND": "tenants.storage.TenantFileSystemStorage"},  # media/t/<gym>/... per SaaS gym
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Uploads: limit to 5 MB
MAX_UPLOAD_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_SIZE

# Email
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(env("EMAIL_PORT", 587))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "gym@localhost")

# SMS (Sparrow SMS) - leave empty to only log messages
SPARROW_SMS_TOKEN = env("SPARROW_SMS_TOKEN", "")
SPARROW_SMS_FROM = env("SPARROW_SMS_FROM", "")

# Online payments (test mode by default)
ESEWA_PRODUCT_CODE = env("ESEWA_PRODUCT_CODE", "EPAYTEST")
ESEWA_SECRET_KEY = env("ESEWA_SECRET_KEY", "8gBm/:&EnhH.1/q")
ESEWA_FORM_URL = env("ESEWA_FORM_URL", "https://rc-epay.esewa.com.np/api/epay/main/v2/form")
KHALTI_SECRET_KEY = env("KHALTI_SECRET_KEY", "")
KHALTI_API_URL = env("KHALTI_API_URL", "https://dev.khalti.com/api/v2/")

# Login rate limit (simple built-in, see accounts.views)
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_MINUTES = 15

BACKUP_DIR = BASE_DIR / "backups"

# WhatsApp Cloud API (optional - otherwise WhatsApp/Viber are click-to-chat buttons)
WHATSAPP_TOKEN = env("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_ID = env("WHATSAPP_PHONE_ID", "")

# Use downloaded copies of Bootstrap/Chart.js/... from static/vendor when present (python manage.py fetch_assets)
OFFLINE_ASSETS = env_bool("OFFLINE_ASSETS", True)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
}
