# rizz/core/tasks.py

import os
from datetime import datetime, timedelta
from celery import shared_task
from django.conf import settings

@shared_task
def cleanup_old_logs():
    log_dir = settings.LOG_DIR
    cutoff = datetime.now() - timedelta(hours=48)
    
    for filename in os.listdir(log_dir):
        if filename.startswith('app_'):  # Only process our app logs
            filepath = os.path.join(log_dir, filename)
            file_time = datetime.fromtimestamp(os.path.getctime(filepath))
            
            if file_time < cutoff:
                try:
                    os.remove(filepath)
                except Exception as e:
                    print(f"Error deleting log file {filepath}: {e}")