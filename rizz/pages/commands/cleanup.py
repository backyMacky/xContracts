# In pages/commands/cleanup.py
from django.core.management.base import BaseCommand
from pages.models import Contract

class Command(BaseCommand):
    help = 'Cleanup expired contracts'

    def handle(self, *args, **kwargs):
        success = Contract.cleanup_expired()
        if success:
            self.stdout.write(self.style.SUCCESS('Cleanup completed successfully'))
        else:
            self.stdout.write(self.style.ERROR('Cleanup failed'))