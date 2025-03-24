# rizz/pages/apps.py
from django.apps import AppConfig

class PagesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'rizz.pages'
    label = 'pages'  # This is important

    def ready(self):
        try:
            import rizz.pages.signals  # noqa
        except ImportError:
            pass