
# config/__init__.py

# This will make sure the app is always imported when
# Django starts so that shared_task will use this app.
from celery import Celery

app = Celery('config')

# Load task modules from all registered Django apps
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

@app.task(bind=True)
def debug_task(self):
    print(f'Request: {self.request!r}')