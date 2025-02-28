# In pages/services.py
from django.utils import timezone
from django.db.models import F
from rizz.pages.models import Contract, ContractGlossaryTerm
import logging

logger = logging.getLogger(__name__)

class DataHandlingService:
    @staticmethod
    def process_and_anonymize_contract(contract):
        """Process contract data and create anonymized metadata."""
        try:
            # Extract metadata before anonymization
            metadata = contract.anonymize_and_store_metadata()
            
            # Update glossary terms
            terms = contract.extracted_items.values_list('term', flat=True)
            DataHandlingService.update_glossary_terms(terms)
            
            # Schedule contract deletion
            contract.schedule_deletion()
            
            return metadata
        except Exception as e:
            logger.error(f"Error processing contract {contract.id}: {str(e)}")
            raise

    @staticmethod
    def update_glossary_terms(terms):
        """Update glossary with new terms or increase usage count."""
        for term in terms:
            ContractGlossaryTerm.objects.update_or_create(
                term=term,
                defaults={
                    'usage_count': F('usage_count') + 1,
                    'last_used': timezone.now()
                }
            )

    @staticmethod
    def cleanup_expired_contracts():
        """Remove contracts that have exceeded their retention period."""
        expired_contracts = Contract.objects.filter(
            scheduled_deletion_date__lte=timezone.now()
        )
        
        for contract in expired_contracts:
            try:
                # Ensure metadata is anonymized before deletion
                if not contract.anonymized_metadata:
                    contract.anonymize_and_store_metadata()
                
                # Delete the file
                if contract.file:
                    contract.file.delete()
                
                # Delete the contract
                contract.delete()
                
                logger.info(f"Successfully deleted expired contract {contract.id}")
            except Exception as e:
                logger.error(f"Error deleting contract {contract.id}: {str(e)}")