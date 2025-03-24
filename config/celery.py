# config/celery.py

from celery.schedules import crontab

CELERYBEAT_SCHEDULE = {
    'cleanup-old-logs': {
        'task': 'rizz.core.tasks.cleanup_old_logs',
        'schedule': crontab(hour='*/1'),  # Run every hour
    },
}