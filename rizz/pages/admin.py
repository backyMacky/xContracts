from django.contrib import admin
from .models import (
    Contract, ExtractedData, AnonymizedContractMetadata,
    ContractLearningFeedback, ExtractionProfile, GlossaryTerm,
    ExtractionCategory, ExtractionTerm, ContractAnalytics,
    ContractDeliverable, ExportedDocument, ContractClause
)


@admin.register(ExtractionCategory)
class ExtractionCategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'description']
    search_fields = ['name']



@admin.register(ExtractionTerm)
class ExtractionTermAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'contract_type', 'priority', 'active']
    list_filter = ['category', 'contract_type', 'active']
    search_fields = ['name', 'description', 'examples', 'key_details']
    list_editable = ['priority', 'active']
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'category', 'contract_type', 'priority', 'active')
        }),
        ('Extraction Details', {
            'fields': ('key_details', 'description', 'examples'),
            'classes': ('collapse',)
        })
    )

class ExtractedDataAdmin(admin.ModelAdmin):
    list_display = ['contract', 'term', 'risk', 'compliance', 'last_updated']
    list_filter = ['risk', 'compliance']
    search_fields = ['term', 'description']
    readonly_fields = ['last_updated']

# Update existing model registration
admin.site.register(Contract)
admin.site.register(ExtractedData, ExtractedDataAdmin)
admin.site.register(AnonymizedContractMetadata)
admin.site.register(ContractLearningFeedback)
admin.site.register(ExtractionProfile)
admin.site.register(GlossaryTerm)
admin.site.register(ContractAnalytics)
admin.site.register(ContractDeliverable)
admin.site.register(ExportedDocument)
admin.site.register(ContractClause)

 