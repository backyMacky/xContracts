# rizz/pages/tasks.py
import logging
from celery import shared_task
from django.utils import timezone
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.conf import settings
from rizz.pages.models import ExportedDocument

logger = logging.getLogger(__name__)

@shared_task
def cleanup_expired_exports():
    """Task to clean up expired export documents"""
    logger.info("Starting cleanup of expired exports")
    try:
        expired_exports = ExportedDocument.objects.filter(
            expiry_date__lt=timezone.now(),
            is_expired=False
        )
        
        cleanup_count = 0
        for export in expired_exports:
            try:
                # Delete the file
                if export.file:
                    export.file.delete(save=False)
                
                # Mark as expired and update
                export.is_expired = True
                export.save()
                
                cleanup_count += 1
                logger.info(f"Cleaned up expired export: {export.id}")
                
            except Exception as e:
                logger.error(f"Error cleaning up export {export.id}: {str(e)}")
                continue

        logger.info(f"Completed cleanup. Cleaned {cleanup_count} expired exports")
        return {
            'status': 'success',
            'cleaned_count': cleanup_count,
            'message': f"Successfully cleaned up {cleanup_count} expired exports"
        }

    except Exception as e:
        error_msg = f"Error during export cleanup: {str(e)}"
        logger.error(error_msg)
        return {
            'status': 'error',
            'cleaned_count': 0,
            'message': error_msg
        }

@shared_task
def notify_expiring_exports():
    """Task to notify users about exports that will expire soon"""
    logger.info("Starting expiring exports notification")
    try:
        expiry_threshold = timezone.now() + timezone.timedelta(hours=24)
        expiring_exports = ExportedDocument.objects.filter(
            expiry_date__lt=expiry_threshold,
            expiry_date__gt=timezone.now(),
            is_expired=False
        )
        
        notification_count = 0
        for export in expiring_exports:
            try:
                if export.email_recipient:
                    # Prepare email context
                    context = {
                        'contract_title': export.contract.title,
                        'expiry_date': export.expiry_date,
                        'download_url': export.shared_url,
                        'hours_remaining': (export.expiry_date - timezone.now()).hours
                    }
                    
                    # Render email templates
                    email_html = render_to_string('emails/export_expiring.html', context)
                    email_text = strip_tags(email_html)
                    
                    # Send email
                    email_message = EmailMessage(
                        subject=f'Export Expiring Soon - {export.contract.title}',
                        body=email_text,
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        to=[export.email_recipient]
                    )
                    email_message.attach_alternative(email_html, "text/html")
                    email_message.send()
                    
                    notification_count += 1
                    logger.info(f"Sent expiry notification for export {export.id}")
                    
            except Exception as e:
                logger.error(f"Error sending notification for export {export.id}: {str(e)}")
                continue

        return {
            'status': 'success',
            'notification_count': notification_count,
            'message': f"Successfully sent {notification_count} expiry notifications"
        }

    except Exception as e:
        error_msg = f"Error sending expiry notifications: {str(e)}"
        logger.error(error_msg)
        return {
            'status': 'error',
            'notification_count': 0,
            'message': error_msg
        }