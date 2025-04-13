# rizz/pages/models.py
import os
from venv import logger
from django.db import models
from django.urls import reverse
from django.utils import timezone
import uuid
from rizz.users.models import User
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db.models import Count, Q
from django.db import transaction, IntegrityError


CATEGORY_CHOICES = [
    ('document_identification', 'Document Identification'),
    ('commercial_details', 'Commercial Details'),
    ('duration_renewals', 'Duration and Renewals'),
    ('supplier_compliance', 'Supplier and Compliance'),
    ('risk_liability', 'Risk and Liability'),
    ('operational_technical', 'Operational and Technical'),
    ('special_considerations', 'Special Considerations'),
    ('general_terms', 'General Terms'),
    ('financial_terms', 'Financial Terms'),
    ('termination_clauses', 'Termination Clauses'),
]


class AnonymizedContractMetadata(models.Model):
    """Model for storing anonymized contract metadata for knowledge enhancement."""
    identifier = models.UUIDField(default=uuid.uuid4, editable=False)
    contract_type = models.CharField(max_length=100)
    industry_sector = models.CharField(max_length=100)
    language = models.CharField(max_length=50)
    total_clauses = models.IntegerField()
    risk_profile = models.JSONField()  # Stores anonymized risk statistics
    processing_metadata = models.JSONField()  # Stores processing statistics
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'pages'  # Add this line
        indexes = [models.Index(fields=['contract_type', 'industry_sector'])]


class ContractGlossaryTerm(models.Model):
    """Model for storing and updating contract terminology."""
    term = models.CharField(max_length=255, unique=True)
    definition = models.TextField()
    usage_count = models.IntegerField(default=0)
    last_used = models.DateTimeField(auto_now=True)
    source_type = models.CharField(max_length=100)  # e.g., 'user_feedback', 'auto_extracted'
    confidence_score = models.FloatField(default=1.0)

    class Meta:
        app_label = 'pages'  # Add this line
        indexes = [models.Index(fields=['term', 'usage_count'])]
        
    def __str__(self):
        return self.term
    

#Handle file statistics
class FileStatistics(models.Model):
    """Model to track file metadata, processing status, and statistics."""
    
    contract = models.OneToOneField('Contract', on_delete=models.CASCADE, related_name='file_stats')
    file_name = models.CharField(max_length=255)
    file_size = models.IntegerField(help_text="File size in bytes")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=[
            ('pending', 'Pending'),
            ('processing', 'Processing'),
            ('completed', 'Completed'),
            ('failed', 'Failed')
        ],
        default='pending'
    )
    completion_percentage = models.FloatField(default=0)
    total_downloads = models.IntegerField(default=0)
    last_downloaded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    extraction_duration = models.DurationField(null=True, blank=True)
    model_name = models.CharField(max_length=50, default='gpt-3.5-turbo')
    model_version = models.CharField(max_length=50, null=True, blank=True)
    total_tokens = models.IntegerField(default=0)
    total_requests = models.IntegerField(default=0)
    average_response_time = models.FloatField(null=True, blank=True)

    class Meta:
        app_label = 'pages'
        ordering = ['-uploaded_at']
        indexes = [
            models.Index(fields=['status', 'uploaded_at']),
            models.Index(fields=['completion_percentage']),
        ]

    def __str__(self):
        return f"File Stats: {self.file_name} ({self.status})"

    def update_completion_stats(self):
        """Update completion statistics"""
        try:
            extracted_items = self.contract.extracted_items.count()
            completed_items = self.contract.extracted_items.filter(compliance='COMPLIANT').count()

            
            if extracted_items > 0:
                self.completion_percentage = (completed_items / extracted_items) * 100
            else:
                self.completion_percentage = 0
                
            self.save(update_fields=['completion_percentage'])
            
        except Exception as e:
            logger.error(f"Error updating completion stats: {str(e)}")

    def increment_download_count(self):
        """Increment download count and update last downloaded time"""
        self.total_downloads += 1
        self.last_downloaded_at = timezone.now()
        self.save(update_fields=['total_downloads', 'last_downloaded_at'])

    def update_model_stats(self, tokens_used=0, response_time=None):
        """Update AI model usage statistics"""
        try:
            self.total_tokens += tokens_used
            self.total_requests += 1
            
            if response_time:
                if not self.average_response_time:
                    self.average_response_time = response_time
                else:
                    self.average_response_time = (
                        (self.average_response_time * (self.total_requests - 1) + response_time)
                        / self.total_requests
                    )
            
            self.save()
            return True
        except Exception as e:
            logger.error(f"Error updating model stats: {str(e)}")
            return False
        
        
# Handle contracts
class Contract(models.Model):
    PROCESSING_STATUS = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]
    
    # Basic fields
    title = models.CharField(max_length=255, blank=True)
    file = models.FileField(
        upload_to='contracts/',
        validators=[FileExtensionValidator(allowed_extensions=['pdf', 'docx'])]
    )
    file_name = models.CharField(max_length=255)
    file_type = models.CharField(max_length=10)
    file_size = models.IntegerField(help_text="File size in bytes")
    file_statistics = models.OneToOneField(FileStatistics, on_delete=models.SET_NULL,
                                           null=True,blank=True,related_name='contract_file')

    # Metadata
    uploaded_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=20, choices=PROCESSING_STATUS, default='pending')
    
    # Preview and content
    preview_text = models.TextField(blank=True, null=True)
    total_pages = models.IntegerField(null=True, blank=True)
    
    # Additional inputs
    text_message = models.TextField(blank=True, null=True)
    voice_message = models.FileField(
        upload_to='voice_messages/',
        null=True,
        blank=True
    )
    voice_transcript = models.TextField(blank=True, null=True)
    
    # Timestamps
    updated_at = models.DateTimeField(auto_now=True)
    retention_period = models.DurationField(default=timezone.timedelta(days=30))
    scheduled_deletion_date = models.DateTimeField(null=True)
    anonymized_metadata = models.OneToOneField(
        AnonymizedContractMetadata,
        null=True,
        on_delete=models.SET_NULL
    )
    data_processing_consent = models.BooleanField(default=False)
    risk_assessment = models.JSONField(default=dict, help_text="Stores risk analysis results")
    compliance_status = models.JSONField(default=dict, help_text="Stores compliance check results")
    sensitivity_level = models.CharField(
        max_length=20,
        choices=[
            ('low', 'Low'),
            ('medium', 'Medium'),
            ('high', 'High'),
            ('critical', 'Critical')
        ],
        default='low'
    )
    version_history = models.JSONField(default=list,help_text="Track changes and versions")
    processing_metadata = models.JSONField(
        default=dict,
        help_text="Store processing details and AI analysis metadata"
    )
    processed_terms_count = models.IntegerField(default=0)
    completion_percentage = models.FloatField(default=100)
    processing_duration = models.DurationField(null=True, blank=True)
    last_analyzed = models.DateTimeField(null=True, blank=True)
    
    
    class Meta:
        app_label = 'pages'
        ordering = ['-uploaded_at']
        indexes = [
            models.Index(fields=['status', 'uploaded_at']),
            models.Index(fields=['user', 'status']),
            models.Index(fields=['completion_percentage']),
        ]

    def initialize_file_statistics(self):
        """Create a FileStatistics entry for this contract when uploaded."""
        if not self.file_statistics:
            file_stats = FileStatistics.objects.create(
                contract=self,
                file_name=self.file_name,
                file_size=self.file_size,
                status=self.status
            )
            self.file_statistics = file_stats
            self.save()

        
    def update_completion_stats(self):
        """Update completion statistics"""
        try:
            extracted_items = ExtractedData.objects.filter(contract=self.contract)
            total_items = extracted_items.count()

            if total_items > 0:
                completed_items = extracted_items.filter(
                    Q(risk__isnull=False) & 
                    Q(compliance__isnull=False) & 
                    Q(description__isnull=False)
                ).count()

                self.completion_percentage = (completed_items / total_items) * 100
                self.save(update_fields=['completion_percentage'])

                # Update contract completion percentage
                self.contract.completion_percentage = self.completion_percentage
                self.contract.save(update_fields=['completion_percentage'])

        except Exception as e:
            logger.error(f"Error updating completion stats: {str(e)}")       
        
        
    def analyze_sensitivity(self):
        """Analyze document sensitivity level"""
        try:
            # Implement sensitivity analysis logic
            sensitive_terms = [
                'confidential', 'proprietary', 'trade secret',
                'personal data', 'financial information'
            ]
            
            # Check document content for sensitive terms
            content = self.preview_text.lower()
            matches = sum(1 for term in sensitive_terms if term in content)
            
            # Set sensitivity level based on matches
            if matches > 10:
                self.sensitivity_level = 'critical'
            elif matches > 5:
                self.sensitivity_level = 'high'
            elif matches > 2:
                self.sensitivity_level = 'medium'
            else:
                self.sensitivity_level = 'low'
                
            self.save()
            return self.sensitivity_level
            
        except Exception as e:
            logger.error(f"Sensitivity analysis error: {str(e)}")
            return 'medium'  # Default to medium if analysis fails

    def track_version(self, user, changes):
        """Track document versions and changes"""
        version_entry = {
            'timestamp': timezone.now().isoformat(),
            'user': user.email,
            'changes': changes
        }
        if not self.version_history:
            self.version_history = []
        self.version_history.append(version_entry)
        self.save()

    def update_processing_metadata(self, metadata):
        """Update AI processing metadata"""
        self.processing_metadata.update(metadata)
        self.save()
        
        
    def __str__(self):
        return self.title or self.file_name
        
    def delete(self, *args, **kwargs):
        # Clean up files when deleting
        if self.file:
            storage = self.file.storage
            if storage.exists(self.file.name):
                storage.delete(self.file.name)
        if self.voice_message:
            storage = self.voice_message.storage
            if storage.exists(self.voice_message.name):
                storage.delete(self.voice_message.name)
        super().delete(*args, **kwargs)

    def save(self, *args, **kwargs):
        if not self.title and self.file_name:
            self.title = os.path.splitext(self.file_name)[0]
        super().save(*args, **kwargs)
        
    def anonymize_and_store_metadata(self):
        """Anonymize contract data and store metadata for knowledge base."""
        metadata = {
            'contract_type': self.detect_contract_type(),
            'industry_sector': self.detect_industry_sector(),
            'language': self.detect_language(),
            'total_clauses': self.extracted_items.count(),
            'risk_profile': self.generate_risk_profile(),
            'processing_metadata': self.generate_processing_metadata()
        }
        
        anonymized_meta = AnonymizedContractMetadata.objects.create(**metadata)
        self.anonymized_metadata = anonymized_meta
        self.scheduled_deletion_date = timezone.now() + self.retention_period
        self.save()

    def schedule_deletion(self):
        """Schedule the contract for deletion after retention period."""
        self.scheduled_deletion_date = timezone.now() + self.retention_period
        self.save()   
        
        
    @classmethod
    def cleanup_expired(cls):
        """Class method to cleanup expired contracts"""
        try:
            expired_contracts = cls.objects.filter(
                status='completed',
                updated_at__lte=timezone.now() - timezone.timedelta(days=30)
            )
            
            for contract in expired_contracts:
                # Delete associated files
                if contract.file:
                    storage = contract.file.storage
                    if storage.exists(contract.file.name):
                        storage.delete(contract.file.name)
                
                if contract.voice_message:
                    if storage.exists(contract.voice_message.name):
                        storage.delete(contract.voice_message.name)
                
                # Store anonymized metadata before deletion
                ContractLearningFeedback.objects.create(
                contract=contract,
                feedback="System cleanup",
                original_content=contract.preview_text,
                successful=True
            )
                
                contract.delete()
            
            return True
        except Exception as e:
            logger.error(f"Cleanup error: {str(e)}")
            return False   
        
        
    def store_analytics_data(self, extraction_result):
        """Store analytics data after contract extraction"""
        try:
            # Store extracted terms
            for term in extraction_result.get('terms', []):
                description = term.get('description', 'No description available')  # Ensure description is populated
                ExtractedData.objects.create(
                    contract=self,
                    term=term['term'],
                    description=description,  # Fix: Assigning description correctly
                    risk=term.get('risk', 'LOW'),  # Default to LOW if missing
                    compliance=term.get('compliance', 'COMPLIANT')  # Default to COMPLIANT if missing
                )

            # Update contract status
            self.status = 'completed'
            self.save()

        except Exception as e:
            logger.error(f"Error storing analytics data: {str(e)}")
            self.status = 'failed'
            self.save()

        
# model for the extracted data    
class ExtractedData(models.Model):
    contract = models.ForeignKey(Contract, related_name='extracted_items', on_delete=models.CASCADE)
    term = models.CharField(max_length=255)
    description = models.TextField()
    risk = models.CharField(max_length=50, choices=[
        ('HIGH', 'High'),
        ('MEDIUM', 'Medium'),
        ('LOW', 'Low')
    ])
    compliance = models.CharField(max_length=50, choices=[
        ('COMPLIANT', 'Compliant'),
        ('NON-COMPLIANT', 'Non-Compliant')
    ])
    category = models.CharField(max_length=100, choices=CATEGORY_CHOICES, default='general_terms')  # Set default here
    created_at = models.DateTimeField(auto_now_add=True)
    last_updated = models.DateTimeField(auto_now=True)
    annotations = models.TextField(blank=True, null=True)

    class Meta:
        app_label = 'pages'
        indexes = [
            models.Index(fields=['risk']),
            models.Index(fields=['compliance']),
            models.Index(fields=['category']),
            models.Index(fields=['contract', 'created_at']),
        ]

    def __str__(self):
        return f"{self.term} - {self.risk} Risk"

# Contract key deliverables
class ContractDeliverable(models.Model):
    """Model for storing contract deliverables as a concise summary"""
    contract = models.ForeignKey(Contract, related_name='deliverables', on_delete=models.CASCADE)
    title = models.CharField(max_length=255)
    description = models.TextField(help_text="200-word summary of deliverables")
    timeline = models.DateField(null=True, blank=True)
    dependencies = models.ManyToManyField('self', symmetrical=False, blank=True, related_name='dependent_deliverables')
    key_deliverables = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        """Ensure description doesn't exceed 200 words"""
        if self.description:
            words = self.description.split()
            if len(words) > 200:
                self.description = ' '.join(words[:200]) + '...'

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} (Key: {self.key_deliverables})"

    class Meta:
        ordering = ['-created_at']


 #Contract clauses
class ContractClause(models.Model):
    """Stores extracted contract clauses."""
    CLAUSE_TYPE = [
        ('standard', 'Standard'),
        ('advanced', 'Advanced (Paywall)')
    ]

    contract = models.ForeignKey('Contract', related_name='clauses', on_delete=models.CASCADE)
    clause_type = models.CharField(max_length=20, choices=CLAUSE_TYPE)
    title = models.CharField(max_length=255)
    content = models.TextField()
    
    # Key deliverables
    key_deliverables = models.JSONField(default=dict, blank=True, null=True)
    
    # Standard clause specific fields
    payment_term = models.TextField(blank=True, null=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    contractual_parties = models.TextField(blank=True, null=True)
    
    # Advanced (paywall) clause specific fields
    minimum_commitment = models.TextField(blank=True, null=True)
    volume_discounts = models.TextField(blank=True, null=True)
    governing_law = models.CharField(max_length=255, blank=True, null=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'pages'
        ordering = ['clause_type', 'created_at']        
        

class ContractLearningFeedback(models.Model):
    RATING_CHOICES = [
        (1, '1 - Poor'),
        (2, '2 - Fair'),
        (3, '3 - Good'),
        (4, '4 - Very Good'),
        (5, '5 - Excellent'),
    ]

    contract = models.ForeignKey(
        'Contract',  # Assuming the Contract model exists
        on_delete=models.CASCADE,
        help_text="The contract related to this feedback"
    )
    feedback = models.TextField(
        help_text="User feedback for regeneration",
        null=True,
        blank=True
    )
    original_content = models.TextField(
        help_text="Original generated content"
    )
    regenerated_content = models.TextField(
        help_text="Content after regeneration"
    )
    created_at = models.DateTimeField(
        auto_now_add=True
    )
    successful = models.BooleanField(
        default=True,
        help_text="Whether the regeneration was successful"
    )
    rating = models.IntegerField(
        choices=RATING_CHOICES,
        null=True,
        blank=True,
        help_text="User rating for the content (1 to 5)"
    )
    user_feedback = models.TextField(
        null=True,
        blank=True,
        help_text="Optional message or feedback provided by the user about the extraction process"
    )

    class Meta:
        app_label = 'pages'
        ordering = ['-created_at']

    def __str__(self):
        return f"Feedback for Contract {self.contract.id} at {self.created_at}"

    def average_rating_for_contract(self):
        """
        Calculates the average rating for the contract.
        """
        feedbacks = ContractLearningFeedback.objects.filter(contract=self.contract, rating__isnull=False)
        if feedbacks.exists():
            return round(sum(f.rating for f in feedbacks) / feedbacks.count(), 2)
        return None
    
    
    
class ExtractionProfile(models.Model):
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    focus_areas = models.JSONField(default=dict)  # Stores focus areas and weights
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        app_label = 'pages'
        unique_together = ['user', 'name']

    def __str__(self):
        return f"{self.name} - {self.user.email}"

    @property
    def focus_areas_list(self):
        return [
            {'area': key, 'weight': value} 
            for key, value in self.focus_areas.items()
            
            
        ]
        
        
class AnalysisProfile(models.Model):
    name = models.CharField(max_length=100)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # Profile configuration
    focus_areas = models.JSONField(
        default=dict,
        help_text="Areas to focus during analysis (e.g., financial, legal, technical)"
    )
    risk_thresholds = models.JSONField(
        default=dict,
        help_text="Custom risk assessment thresholds"
    )
    compliance_rules = models.JSONField(
        default=dict,
        help_text="Custom compliance rules"
    )
    
    class Meta:
        app_label = 'pages'

        unique_together = ['user', 'name']

    def __str__(self):
        return f"{self.name} - {self.user.email}"

    def apply_to_contract(self, contract):
        """Apply analysis profile to a contract"""
        # Update contract's processing metadata with profile settings
        contract.update_processing_metadata({
            'analysis_profile': self.id,
            'focus_areas': self.focus_areas,
            'risk_thresholds': self.risk_thresholds,
            'compliance_rules': self.compliance_rules
        })
        return True        
    
    
    
    
class GlossaryTerm(models.Model):
    term = models.CharField(max_length=255, unique=True)
    definition = models.TextField()
    category = models.CharField(max_length=50)
    usage_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # Add related terms for context
    related_terms = models.ManyToManyField(
        'self',
        blank=True,
        symmetrical=True
    )
    
    class Meta:
        app_label = 'pages'

        ordering = ['-usage_count']

    def __str__(self):
        return self.term

    def increment_usage(self):
        """Track term usage for learning"""
        self.usage_count += 1
        self.save()   
        
           
class ExtractionCategory(models.Model):
    name = models.CharField(max_length=100, choices=CATEGORY_CHOICES)
    description = models.TextField()
    order = models.IntegerField(default=0)

    class Meta:
        app_label = 'pages'
        ordering = ['order', 'name']


class ExtractionTerm(models.Model):
    TYPE_CHOICES = [
        ('services', 'Services'),
        ('raw_materials', 'Raw Materials'),
        ('mro', 'MRO (Maintenance, Repair, Operations)')
    ]
    
    name = models.CharField(max_length=255)
    category = models.ForeignKey(ExtractionCategory, on_delete=models.CASCADE)
    contract_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    key_details = models.TextField(help_text="What information to extract")
    description = models.TextField(help_text="When and how to use this term")
    examples = models.TextField(help_text="Example appearances in contracts")
    priority = models.IntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        app_label = 'pages'
        ordering = ['category', 'priority', 'name']

    def __str__(self):
        return f"{self.name} - {self.get_contract_type_display()}"
    
    
    
class ContractAnalytics(models.Model):
    """Model for storing aggregated analytics data"""
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE)
    date = models.DateField()
    
    # AI Model Information
    model_name = models.CharField(max_length=50, default='gpt-3.5-turbo')
    model_version = models.CharField(max_length=50, default='latest')
    total_tokens = models.IntegerField(default=0)
    total_requests = models.IntegerField(default=0)
    average_response_time = models.FloatField(null=True, blank=True)
    
    # Contract Statistics
    total_contracts = models.IntegerField(default=0)
    completed_contracts = models.IntegerField(default=0)
    pending_contracts = models.IntegerField(default=0)
    average_completion_time = models.DurationField(null=True)
    success_rate = models.FloatField(default=0)
    
    # Distribution Data
    risk_distribution = models.JSONField(default=dict)
    compliance_distribution = models.JSONField(default=dict)
    term_frequency = models.JSONField(default=dict)
    category_distribution = models.JSONField(default=dict)
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'pages'
        ordering = ['-date']
        indexes = [
            models.Index(fields=['date']),
            models.Index(fields=['created_at']),
            models.Index(fields=['success_rate']),
        ]
        unique_together = ['contract', 'date']
        verbose_name = 'Contract Analytics'
        verbose_name_plural = 'Contract Analytics'

    def __str__(self):
        return f"Analytics for {self.date}"

    @classmethod
    def update_daily_stats(cls):
        """Update or create daily analytics with locking mechanism"""
        today = timezone.now().date()

        try:
            with transaction.atomic():  # Ensures atomic execution
                analytics = cls.objects.select_for_update().filter(date=today).first()

                if analytics:  # If record exists, update it
                    analytics.total_contracts = Contract.objects.filter(uploaded_at__date=today).count()
                    analytics.completed_contracts = Contract.objects.filter(uploaded_at__date=today, status='completed').count()
                    analytics.pending_contracts = Contract.objects.filter(uploaded_at__date=today, status='pending').count()
                    analytics.success_rate = cls.calculate_success_rate(analytics.total_contracts, analytics.completed_contracts)
                    analytics.save()
                else:  # If record doesn't exist, create a new one
                    analytics = cls.objects.create(
                        date=today,
                        total_contracts=Contract.objects.filter(uploaded_at__date=today).count(),
                        completed_contracts=Contract.objects.filter(uploaded_at__date=today, status='completed').count(),
                        pending_contracts=Contract.objects.filter(uploaded_at__date=today, status='pending').count(),
                        success_rate=cls.calculate_success_rate(
                            Contract.objects.filter(uploaded_at__date=today).count(),
                            Contract.objects.filter(uploaded_at__date=today, status='completed').count(),
                        )
                    )

                return analytics

        except IntegrityError as e:
            logger.error(f"IntegrityError updating daily stats: {e}")
            return None
    

    @staticmethod
    def calculate_success_rate(total, completed):
        """Calculate success rate percentage"""
        try:
            if total == 0:
                return 0
            return round((completed / total) * 100, 2)
        except Exception as e:
            logger.error(f"Error calculating success rate: {str(e)}")
            return 0

    @staticmethod
    def calculate_risk_distribution(contracts):
        """Calculate risk level distribution"""
        try:
            risk_stats = (ExtractedData.objects.filter(contract__in=contracts)
                         .values('risk')
                         .annotate(count=Count('id'))
                         .order_by('risk'))
            
            return {
                'HIGH': dict(risk_stats.filter(risk='HIGH').aggregate(total=Count('id'))),
                'MEDIUM': dict(risk_stats.filter(risk='MEDIUM').aggregate(total=Count('id'))),
                'LOW': dict(risk_stats.filter(risk='LOW').aggregate(total=Count('id')))
            }
        except Exception as e:
            logger.error(f"Error calculating risk distribution: {str(e)}")
            return {'HIGH': 0, 'MEDIUM': 0, 'LOW': 0}

    @staticmethod
    def calculate_compliance_distribution(contracts):
        """Calculate compliance status distribution"""
        try:
            compliance_stats = (ExtractedData.objects.filter(contract__in=contracts)
                              .values('compliance')
                              .annotate(count=Count('id'))
                              .order_by('compliance'))
            
            return {
                'COMPLIANT': dict(compliance_stats.filter(compliance='COMPLIANT').aggregate(total=Count('id'))),
                'NON-COMPLIANT': dict(compliance_stats.filter(compliance='NON-COMPLIANT').aggregate(total=Count('id')))
            }
        except Exception as e:
            logger.error(f"Error calculating compliance distribution: {str(e)}")
            return {'COMPLIANT': 0, 'NON-COMPLIANT': 0}

    @staticmethod
    def calculate_term_frequency(contracts):
        """Calculate term frequency distribution"""
        try:
            term_stats = (ExtractedData.objects.filter(contract__in=contracts)
                         .values('term')
                         .annotate(count=Count('id'))
                         .order_by('-count')[:10])  # Top 10 terms
            
            return {item['term']: item['count'] for item in term_stats}
        except Exception as e:
            logger.error(f"Error calculating term frequency: {str(e)}")
            return {}

    @staticmethod
    def calculate_category_distribution(contracts):
        """Calculate category distribution"""
        try:
            category_stats = (ExtractedData.objects.filter(contract__in=contracts)
                            .values('category')
                            .annotate(count=Count('id'))
                            .order_by('-count'))
            
            total = sum(item['count'] for item in category_stats)
            
            return {
                item['category']: {
                    'count': item['count'],
                    'percentage': round((item['count'] / total * 100), 2) if total > 0 else 0
                }
                for item in category_stats
            }
        except Exception as e:
            logger.error(f"Error calculating category distribution: {str(e)}")
            return {}

    def get_trend_data(self, days=7):
        """Get trend data for specified number of days"""
        try:
            end_date = self.date
            start_date = end_date - timezone.timedelta(days=days)
            
            trend_data = ContractAnalytics.objects.filter(
                date__range=[start_date, end_date]
            ).order_by('date')
            
            return {
                'dates': [entry.date.strftime('%Y-%m-%d') for entry in trend_data],
                'success_rates': [entry.success_rate for entry in trend_data],
                'total_contracts': [entry.total_contracts for entry in trend_data],
                'completed_contracts': [entry.completed_contracts for entry in trend_data],
                'pending_contracts': [entry.pending_contracts for entry in trend_data]
            }
        except Exception as e:
            logger.error(f"Error getting trend data: {str(e)}")
            return {
                'dates': [],
                'success_rates': [],
                'total_contracts': [],
                'completed_contracts': [],
                'pending_contracts': []
            }

    def calculate_period_changes(self, previous_period=None):
        """Calculate changes from previous period"""
        try:
            if not previous_period:
                previous_period = ContractAnalytics.objects.filter(
                    date__lt=self.date
                ).order_by('-date').first()

            if not previous_period:
                return {
                    'total_change': 0,
                    'completed_change': 0,
                    'pending_change': 0,
                    'success_rate_change': 0
                }

            return {
                'total_change': self.calculate_percentage_change(
                    self.total_contracts, previous_period.total_contracts
                ),
                'completed_change': self.calculate_percentage_change(
                    self.completed_contracts, previous_period.completed_contracts
                ),
                'pending_change': self.calculate_percentage_change(
                    self.pending_contracts, previous_period.pending_contracts
                ),
                'success_rate_change': self.calculate_percentage_change(
                    self.success_rate, previous_period.success_rate
                )
            }
        except Exception as e:
            logger.error(f"Error calculating period changes: {str(e)}")
            return {
                'total_change': 0,
                'completed_change': 0,
                'pending_change': 0,
                'success_rate_change': 0
            }

    @staticmethod
    def calculate_percentage_change(current, previous):
        """Calculate percentage change between two values"""
        try:
            if previous == 0:
                return 100 if current > 0 else 0
            return round(((current - previous) / previous) * 100, 2)
        except Exception as e:
            logger.error(f"Error calculating percentage change: {str(e)}")
            return 0    
        


# Export files for sharing
class ExportedDocument(models.Model):
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE)
    file = models.FileField(upload_to='exports/')
    format = models.CharField(max_length=10)  # docx, pdf, csv, json
    created_at = models.DateTimeField(auto_now_add=True)
    expiry_date = models.DateTimeField()
    download_token = models.UUIDField(default=uuid.uuid4, unique=True)
    shared_url = models.CharField(max_length=255, blank=True)
    email_recipient = models.EmailField(blank=True, null=True)
    download_count = models.IntegerField(default=0)
    is_expired = models.BooleanField(default=False)

    class Meta:
        app_label = 'pages'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['download_token']),
            models.Index(fields=['expiry_date']),
        ]

    def __str__(self):
        return f"Export {self.format} - {self.contract.title}"

    def delete_expired_file(self):
        if self.file:
            self.file.delete(save=False)
        self.delete()
        
    def generate_share_url(self, request):
        """Generate shareable URL for the document"""
        path = reverse('pages:download_export', kwargs={
            'pk': self.pk,
            'token': self.download_token
        })
        return request.build_absolute_uri(path)

    def is_download_allowed(self):
        """Check if download is still allowed"""
        return not self.is_expired and timezone.now() < self.expiry_date
    
    # Company information
class ContractCompanyInfo(models.Model):
    """Model for storing company information retrieved from Perplexity API or other sources."""
    contract = models.OneToOneField(Contract, on_delete=models.CASCADE, related_name='company_info')
    company_name = models.CharField(max_length=255)
    raw_data = models.JSONField(default=dict, help_text="Raw API response data")
    processed_data = models.JSONField(default=dict, help_text="Processed and structured company information")
    source = models.CharField(max_length=50, default='perplexity', help_text="Source of company information")
    created_at = models.DateTimeField(auto_now_add=True)
    last_updated = models.DateTimeField(auto_now=True)
    
    class Meta:
        app_label = 'pages'   
        verbose_name = 'Contract Company Information'
        verbose_name_plural = 'Contract Company Information'
        indexes = [models.Index(fields=['company_name'])]
        
    def __str__(self):
        return f"Company info for {self.company_name} - {self.contract.title or self.contract.file_name}"

