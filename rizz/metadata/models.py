# rizz/metadata/models.py
from datetime import date, datetime
import re
from django.db import models
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db.models import JSONField
import uuid

from django.conf import settings


#Metadata extraction
class Document(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('failed', 'Failed')
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField(upload_to='documents/%Y/%m/%d/')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    # Metadata Fields
    document_title = models.CharField(max_length=255, blank=True, null=True)
    document_type = models.CharField(max_length=100, blank=True, null=True)
    document_id = models.CharField(max_length=100, blank=True, null=True)
    summary = models.TextField(blank=True, null=True)
    keywords = ArrayField(models.CharField(max_length=100), blank=True, null=True)
    parties = ArrayField(models.CharField(max_length=255), blank=True, null=True)
    parties_obligations = models.TextField(blank=True, null=True)
    signatories = ArrayField(models.CharField(max_length=255), blank=True, null=True)
    start_date = models.DateField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True)
    renewal_terms = models.TextField(blank=True, null=True)
    jurisdiction = models.CharField(max_length=255, blank=True, null=True)
    dispute_resolution = models.TextField(blank=True, null=True)
    industry = models.CharField(max_length=255, blank=True, null=True)
    products_services_items = ArrayField(models.CharField(max_length=255), blank=True, null=True)
    territory = models.CharField(max_length=255, blank=True, null=True)
    contract_value = models.CharField(max_length=255, blank=True, null=True)
    payment_terms = models.TextField(blank=True, null=True)
    creation_date = models.DateField(blank=True, null=True)
    author = models.CharField(max_length=255, blank=True, null=True)
    termination = models.TextField(blank=True, null=True)

    # System Fields
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    raw_text = models.TextField(blank=True, null=True)
    raw_metadata = models.JSONField(default=dict, blank=True)  # Changed from postgres.JSONField
    error_message = models.TextField(blank=True, null=True)

    class Meta:
        app_label = 'metadata'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.document_title or 'Untitled'} ({self.document_type or 'Unknown Type'})"
    
    
    def clean(self):
        # Ensure array fields are lists
        for field in ['keywords', 'parties', 'signatories', 'products_services_items']:
            value = getattr(self, field)
            if value and not isinstance(value, list):
                if isinstance(value, str):
                    setattr(self, field, [x.strip() for x in value.split(',')])
                else:
                    setattr(self, field, [])

        # Ensure dates are valid
        for field in ['creation_date', 'start_date', 'end_date']:
            value = getattr(self, field)
            if value and not isinstance(value, date):
                try:
                    setattr(self, field, datetime.strptime(str(value), '%Y-%m-%d').date())
                except (ValueError, TypeError):
                    setattr(self, field, None)

        # Validate length of specific fields
        for field in ['document_type', 'document_id']:
            value = getattr(self, field)
            if value and len(value) > 100:
                raise ValidationError({field: f"{field.replace('_', ' ').title()} cannot exceed 100 characters."})
    
  

class AnalyticsMetric(models.Model):
    """Stores analytics metrics for document processing"""
    METRIC_TYPES = [
        ('processing_time', 'Processing Time'),
        ('success_rate', 'Success Rate'),
        ('error_rate', 'Error Rate'),
        ('document_volume', 'Document Volume'),
        ('extraction_accuracy', 'Extraction Accuracy'),
    ]

    metric_type = models.CharField(max_length=50, choices=METRIC_TYPES)
    value = models.FloatField()
    timestamp = models.DateTimeField(auto_now_add=True)
    metadata = JSONField(default=dict, blank=True, null=True)  # Allow blank/null metadata

    class Meta:
        app_label = 'metadata'
        indexes = [
            models.Index(fields=['metric_type', 'timestamp']),
        ]
        ordering = ['-timestamp'] # Order by latest timestamp first



class RiskIndicator(models.Model):
    """Tracks identified risks in document processing"""
    RISK_LEVELS = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical'),
    ]

    RISK_TYPES = [
        ('data_quality', 'Data Quality'),
        ('missing_fields', 'Missing Fields'),
        ('inconsistent_data', 'Inconsistent Data'),
        ('validation_failure', 'Validation Failure'),
        ('extraction_error', 'Extraction Error'),
    ]

    risk_type = models.CharField(max_length=50, choices=RISK_TYPES)
    level = models.CharField(max_length=20, choices=RISK_LEVELS)
    description = models.TextField()
    document = models.ForeignKey('Document', on_delete=models.CASCADE, related_name='risks')
    detected_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)
    metadata = JSONField(default=dict)  # Additional context about the risk

    class Meta:
        app_label = 'metadata'
        indexes = [
            models.Index(fields=['risk_type', 'level', 'detected_at']),
        ]

    @property
    def is_resolved(self):
        return self.resolved_at is not None

class AnalyticsDashboardConfig(models.Model):
    """Stores user preferences for analytics dashboard"""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    dashboard_layout = JSONField(default=dict)  # Stores widget positions and configurations
    visible_metrics = JSONField(default=list)  # List of metrics to display
    refresh_interval = models.IntegerField(default=300)  # Refresh interval in seconds
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'metadata'
        unique_together = ('user',)  
        
        
     

class TaskQueueItem(models.Model):
    """Represents items in the processing queue"""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('retrying', 'Retrying'),
    ]

    task_id = models.CharField(max_length=100, unique=True)
    task_type = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    priority = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    completed_at = models.DateTimeField(null=True)
    error_message = models.TextField(blank=True)
    retry_count = models.IntegerField(default=0)
    metadata = JSONField(default=dict)

    class Meta:
        app_label = 'metadata'
        indexes = [
            models.Index(fields=['status', 'priority', 'created_at']),
        ]
 
                  