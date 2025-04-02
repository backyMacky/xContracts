# rizz/pages/views/__init__.py

# Re-export all views for backward compatibility
# This ensures existing imports from rizz.pages.views still work

# Common utilities and views
from .utils import root_page_view, dynamic_pages_view

# Upload related views
from .upload import ContractUploadView, SuccessView

# Contract management views
from .contracts import (
    ContractStatusView, ExportDataView, ShareExportView, 
    DownloadExportView, ContractRatingView, RecentContractsView
)

# Extraction related views
from .extraction import ContractExtractionView

# Section and term editing/redoing views
from .section_views import (
    SectionEditView, SectionRedoView, TermEditView, CategoryRedoView
)

# Context and rethinking views
from .context_views import ContractContextView, ContractRethinkView

# Analytics views
from .analytics import ContractAnalyticsView, ContractStatisticsView

# Export cleanup
from .export_cleanup import ExportCleanupView

# New shared exports views
from .shared_exports import (
    SharedExportsListView, DeleteSharedExportView, 
    ResendSharedExportView
)

# Make all views available at the top level
__all__ = [
    # Utils
    'root_page_view', 'dynamic_pages_view',
    
    # Upload
    'ContractUploadView', 'SuccessView',
    
    # Contracts
    'ContractStatusView', 'ExportDataView', 'ShareExportView', 
    'DownloadExportView', 'ContractRatingView', 'RecentContractsView',
    
    # Extraction
    'ContractExtractionView',
    
    # Section views
    'SectionEditView', 'SectionRedoView', 'TermEditView', 'CategoryRedoView',
    
    # Context views
    'ContractContextView', 'ContractRethinkView',
    
    # Analytics
    'ContractAnalyticsView', 'ContractStatisticsView',
    
    # Export cleanup
    'ExportCleanupView'

 # Shared exports
    'SharedExportsListView', 'DeleteSharedExportView', 'ResendSharedExportView',
]