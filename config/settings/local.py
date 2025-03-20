# ruff: noqa: E501
from .base import *  # noqa: F403
from .base import INSTALLED_APPS
from .base import MIDDLEWARE
from .base import env

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = True
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="PtAZAStcAwSaR4mlrepgM1sNiY3ik9SolFyXvL1AyhkBErgbJG1AaeC6N8yJPC9x",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
ALLOWED_HOSTS = ["localhost", "0.0.0.0", "127.0.0.1", "airweave.procureai.tech", "xcontract.procureai.tech", "host.docker.internal"]  # noqa: S104

# CSRF settings
# ------------------------------------------------------------------------------
# Allow HTTPS connections from domains in ALLOWED_HOSTS
CSRF_TRUSTED_ORIGINS = [
    "https://airweave.procureai.tech", 
    "https://xcontract.procureai.tech",
    "http://localhost", 
    "https://localhost",
    "http://192.168.50.165", 
    "https://192.168.50.165",
    "http://host.docker.internal:8808",
    "https://host.docker.internal:8808"
]
# For development, you can add specific IPs or use a wildcard in your code to handle the entire subnet
# Django doesn't support IP ranges directly in CSRF_TRUSTED_ORIGINS
# Use sessions for CSRF tokens to improve security
CSRF_USE_SESSIONS = True

# CACHES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#caches
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "",
    },
}

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend",
)



# WhiteNoise
# ------------------------------------------------------------------------------
# http://whitenoise.evans.io/en/latest/django.html#using-whitenoise-in-development
INSTALLED_APPS = ["whitenoise.runserver_nostatic", *INSTALLED_APPS]



# django-extensions
# ------------------------------------------------------------------------------
# https://django-extensions.readthedocs.io/en/latest/installation_instructions.html#configuration
INSTALLED_APPS += ["django_extensions"]

# Your stuff...
# ------------------------------------------------------------------------------

# AUTHENTICATION BYPASS FOR DEVELOPMENT
# ------------------------------------------------------------------------------
# Bypass authentication for development purposes
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]

# Create a custom middleware class to auto-authenticate users in development
class DevAuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Skip if user is already authenticated
        if not hasattr(request, 'user') or not request.user.is_authenticated:
            # Import User model
            from django.contrib.auth import get_user_model
            User = get_user_model()
            
            import uuid
            # Get or create a test user with a unique username
            temp_username = f"temp_user_{uuid.uuid4().hex[:8]}"
            user, created = User.objects.get_or_create(
                email='test@example.com',
                defaults={
                    'username': temp_username,
                    'is_active': True,
                    'is_staff': False,  # Changed to False - no admin access for test users
                    'is_superuser': False,  # Ensure not superuser
                }
            )
            
            # Set the user on the request
            from django.contrib.auth import login
            request.user = user
            
        response = self.get_response(request)
        return response

# Add our dev auth middleware at the beginning
MIDDLEWARE = ["config.settings.local.DevAuthMiddleware"] + MIDDLEWARE
