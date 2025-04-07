# rizz/pages/tasks.py
import logging
from celery import shared_task
from django.utils import timezone
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.conf import settings
from rizz.pages.models import Contract, ExportedDocument
from rizz.pages.views.extraction import ContractExtractionView
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
import time
logger = logging.getLogger(__name__)

    
# Celery task for contract extraction
@shared_task
def async_contract_extraction(contract_id):
    """Process contract extraction as a background task with progress tracking."""
    
    logger.info(f"Starting async extraction for contract: {contract_id}")
    channel_layer = get_channel_layer()
    
    # Send initial progress update
    try:
        async_to_sync(channel_layer.group_send)(
            f"contract_{contract_id}",
            {
                "type": "extraction_progress",
                "message": {
                    "progress": 0,
                    "status": "started",
                    "msg": "Starting contract extraction process"
                }
            }
        )
    except Exception as e:
        logger.error(f"Error sending initial progress update: {str(e)}")
    
    try:
        # Get contract from database
        contract = Contract.objects.get(id=contract_id)
        
        # Create extraction view instance
        extraction_view = ContractExtractionView()
        
        # Step 1: Update progress to 10%
        async_to_sync(channel_layer.group_send)(
            f"contract_{contract_id}",
            {
                "type": "extraction_progress",
                "message": {
                    "progress": 10,
                    "status": "processing",
                    "msg": "Preparing contract content for analysis"
                }
            }
        )
        
        # Get the combined text
        combined_text = extraction_view.combine_inputs(contract)
        
        # Step 2: Update progress to 20%
        async_to_sync(channel_layer.group_send)(
            f"contract_{contract_id}",
            {
                "type": "extraction_progress",
                "message": {
                    "progress": 20,
                    "status": "processing",
                    "msg": "Analyzing contract content"
                }
            }
        )
        
        # Process the extraction
        extraction_result = extraction_view.extract_and_assess(combined_text, contract_id)
        
        # Step 3: Update progress to 90%
        async_to_sync(channel_layer.group_send)(
            f"contract_{contract_id}",
            {
                "type": "extraction_progress",
                "message": {
                    "progress": 90,
                    "status": "finalizing",
                    "msg": "Finalizing extraction results"
                }
            }
        )
        
        # Update contract status
        contract.status = 'completed'
        contract.save()
        
        # Step 4: Send completion message
        async_to_sync(channel_layer.group_send)(
            f"contract_{contract_id}",
            {
                "type": "extraction_complete",
                "message": {
                    "progress": 100,
                    "status": "completed",
                    "msg": "Contract extraction completed successfully",
                    "redirect_url": f"/pages/contracts/{contract_id}/extraction/?step=2"
                }
            }
        )
        
        logger.info(f"Completed async extraction for contract: {contract_id}")
        return {
            "status": "success",
            "contract_id": contract_id,
            "message": "Contract extraction completed successfully"
        }
        
    except Exception as e:
        logger.error(f"Error in async contract extraction: {str(e)}", exc_info=True)
        
        # Send error message
        try:
            async_to_sync(channel_layer.group_send)(
                f"contract_{contract_id}",
                {
                    "type": "extraction_error",
                    "message": {
                        "status": "error",
                        "msg": f"An error occurred during extraction: {str(e)}"
                    }
                }
            )
        except Exception as channel_error:
            logger.error(f"Error sending error notification: {str(channel_error)}")
        
        return {
            "status": "error",
            "contract_id": contract_id,
            "message": str(e)
        }

# additional task for managing extraction jobs
@shared_task
def cleanup_stalled_extractions():
    """Cleanup stalled extraction jobs."""
    stalled_timeout = timezone.now() - timezone.timedelta(hours=2)
    
    # Find contracts that have been processing for more than 2 hours
    stalled_contracts = Contract.objects.filter(
        status='processing',
        updated_at__lt=stalled_timeout
    )
    
    count = 0
    for contract in stalled_contracts:
        try:
            # Mark as failed
            contract.status = 'failed'
            contract.save()
            
            logger.info(f"Marked stalled contract {contract.id} as failed")
            count += 1
        except Exception as e:
            logger.error(f"Error cleaning up stalled contract {contract.id}: {str(e)}")
    
    return {
        "status": "success",
        "cleaned_count": count,
        "message": f"Cleaned up {count} stalled extraction jobs"
    }    

# Clean up exported documents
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
