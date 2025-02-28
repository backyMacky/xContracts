# rizz/metadata/admin.py
from django.contrib import admin
from rizz.metadata.models import Document

@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ['document_title', 'document_type', 'status', 'created_at']
    list_filter = ['status', 'document_type']
    search_fields = ['document_title', 'document_id']
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Document Information', {
            'fields': ('file', 'document_title', 'document_type', 'document_id')
        }), 
        ('Metadata', {
            'fields': ('summary', 'keywords', 'parties', 'parties_obligations', 
                      'signatories', 'start_date', 'end_date', 'renewal_terms')
        }),
        ('Legal Information', {
            'fields': ('jurisdiction', 'dispute_resolution', 'industry',
                      'products_services_items', 'territory')
        }),
        ('Financial Details', {
            'fields': ('contract_value', 'payment_terms')
        }),
        ('System Information', {
            'fields': ('status', 'created_at', 'updated_at', 'error_message'),
            'classes': ('collapse',)
        })
    )