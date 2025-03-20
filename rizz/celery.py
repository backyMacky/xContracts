# rizz/celery.py
from __future__ import absolute_import
import os
from celery import Celery
from celery.schedules import crontab

# Set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.local')

# Create celery app
app = Celery('rizz')

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django app configs.
app.autodiscover_tasks()

# Configure periodic tasks
app.conf.beat_schedule = {
    'cleanup-expired-exports': {
        'task': 'rizz.pages.tasks.cleanup_expired_exports',
        'schedule': crontab(hour='*/1'),  # Run every hour
    },
    'notify-expiring-exports': {
        'task': 'rizz.pages.tasks.notify_expiring_exports',
        'schedule': crontab(hour='*/6'),  # Run every 6 hours
    },
}

# Optional: Configure task routes
app.conf.task_routes = {
    'rizz.pages.tasks.cleanup_expired_exports': {'queue': 'housekeeping'},
    'rizz.pages.tasks.notify_expiring_exports': {'queue': 'notifications'},
}

@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}')