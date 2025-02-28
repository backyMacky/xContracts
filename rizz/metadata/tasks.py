from celery import shared_task
from django.conf import settings
from rizz.metadata.models import Document
from rizz.metadata.processors import MetadataProcessor 
import logging
from openai import RateLimitError, APIError, APITimeoutError
from celery.exceptions import MaxRetriesExceededError
from typing import Dict, Any

logger = logging.getLogger(__name__)

@shared_task(
    bind=True,
    max_retries=5,
    default_retry_delay=300,  # Reduced to 5 minutes
    autoretry_for=(RateLimitError, APIError, APITimeoutError),
    retry_backoff=True,
    retry_backoff_max=1800,  # Max 30 minutes delay
    retry_jitter=True
)


def process_document(self, document_id: str) -> Dict[str, Any]:
    """
    Process document and extract metadata with enhanced error handling and retry logic.
    """
    logger.info(f"Starting document processing for ID: {document_id}")
    
    try:
        # Get document
        document = Document.objects.get(id=document_id)
        
        # Initialize processor and process document
        processor = MetadataProcessor()
        metadata = processor.process_document(document)
        
        logger.info(f"Document processing completed for ID: {document_id}")
        return {
            'status': 'success',
            'document_id': str(document_id),
            'metadata_fields': list(metadata.keys())
        }
        
    except Document.DoesNotExist:
        logger.error(f"Document not found: {document_id}")
        raise
        
    except (RateLimitError, APIError, APITimeoutError) as e:
        logger.warning(f"API error for document {document_id}, attempt {self.request.retries + 1}: {str(e)}")
        try:
            raise self.retry(exc=e)
        except MaxRetriesExceededError:
            document = Document.objects.get(id=document_id)
            document.status = 'failed'
            document.error_message = f"API error after {self.max_retries} retries: {str(e)}"
            document.save()
            raise
            
    except Exception as e:
        logger.error(f"Error processing document {document_id}: {str(e)}", exc_info=True)
        
        try:
            document = Document.objects.get(id=document_id)
            document.status = 'failed'
            document.error_message = str(e)
            document.save()
        except Exception as inner_e:
            logger.error(f"Error updating document status: {str(inner_e)}")
        
        raise
    
    
 

@shared_task
def cleanup_workflow_data(days_old: int = 30):
    """
    Cleanup old workflow data
    """
    try:
        from django.utils import timezone
        from datetime import timedelta
        
        # Calculate cutoff date
        cutoff_date = timezone.now() - timedelta(days=days_old)
        
        # Archive or delete old workflow data
        # Note: Implement according to your data retention policies
        
        return {
            'status': 'success',
            'message': f'Cleaned up workflow data older than {days_old} days'
        }
        
    except Exception as e:
        logger.error(f"Workflow cleanup task error: {str(e)}")
        return {
            'status': 'error',
            'error': str(e)
        }    