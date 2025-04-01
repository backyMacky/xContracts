# Standard library imports
from datetime import timedelta
import logging

# Django imports
from django.shortcuts import render, redirect
from django.views import View
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.utils import timezone
from django.contrib import messages
from django.conf import settings

# Local models
from rizz.pages.models import ExportedDocument

# Celery
from celery import shared_task

# Set up logger
logger = logging.getLogger(__name__)

class ExportCleanupView(View):
    """Handle export cleanup operations and notifications"""
    
    @classmethod
    @shared_task
    def cleanup_expired_exports(cls):
        """Periodic task to clean up expired exports"""
        logger.info("Starting cleanup of expired exports")
        try:
            expired_exports = ExportedDocument.objects.filter(
                expiry_date__lt=timezone.now(),
                is_expired=False
            )
            
            cleanup_count = 0
            for export in expired_exports:
                try:
                    if export.file:
                        export.file.delete(save=False)
                    export.is_expired = True
                    export.save()
                    cleanup_count += 1
                    logger.info(f"Cleaned up expired export: {export.id}")
                except Exception as e:
                    logger.error(f"Error cleaning up export {export.id}: {str(e)}")
                    continue

            return {
                'status': 'success',
                'cleaned_count': cleanup_count,
                'message': f"Successfully cleaned up {cleanup_count} expired exports"
            }

        except Exception as e:
            logger.error(f"Error during export cleanup: {str(e)}")
            return {
                'status': 'error',
                'cleaned_count': 0,
                'message': str(e)
            }

    def get(self, request):
        """Get list of expiring exports"""
        expiring_exports = self.get_expiring_soon_exports()
        context = {
            'expiring_exports': expiring_exports,
            'expiry_hours': 24
        }
        return render(request, 'contracts/expiring_list.html', context)

    def post(self, request):
        """Handle manual cleanup or notification sending"""
        action = request.POST.get('action')
        
        if action == 'cleanup':
            result = self.cleanup_expired_exports()
            messages.success(request, result['message'])
        elif action == 'notify':
            self.notify_expiring_exports()
            messages.success(request, 'Expiry notifications sent')
            
        return redirect('export_cleanup')

    @classmethod
    def get_expiring_soon_exports(cls, hours_threshold=24):
        """Get exports that will expire soon"""
        expiry_threshold = timezone.now() + timedelta(hours=hours_threshold)
        return ExportedDocument.objects.filter(
            expiry_date__lt=expiry_threshold,
            expiry_date__gt=timezone.now(),
            is_expired=False
        )

    @classmethod
    def notify_expiring_exports(cls):
        """Notify users about exports expiring soon"""
        expiring_exports = cls.get_expiring_soon_exports()
        
        from django.core.mail import EmailMessage
        
        for export in expiring_exports:
            try:
                if export.email_recipient:
                    context = {
                        'contract_title': export.contract.title,
                        'expiry_date': export.expiry_date,
                        'download_url': export.shared_url,
                        'hours_remaining': (export.expiry_date - timezone.now()).hours
                    }
                    
                    email_html = render_to_string('contracts/export_expiring.html', context)
                    email_text = strip_tags(email_html)
                    
                    email_message = EmailMessage(
                        subject=f'Export Expiring Soon - {export.contract.title}',
                        body=email_text,
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        to=[export.email_recipient]
                    )
                    email_message.attach_alternative(email_html, "text/html")
                    email_message.send()
                    
                    logger.info(f"Sent expiry notification for export {export.id}")
            except Exception as e:
                logger.error(f"Error sending notification for export {export.id}: {str(e)}")