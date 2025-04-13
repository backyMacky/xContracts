from django.urls import path

# Import views from new module structure
from rizz.pages.views.utils import root_page_view, dynamic_pages_view
from rizz.pages.views.upload import ContractUploadView, SuccessView
from rizz.pages.views.extraction import AccessDeniedView, ContractAccessCheckView, ContractExtractionView
from rizz.pages.views.contracts import (
    ContractDeleteView, ContractStatusView, ExportDataView, ShareExportView, 
    DownloadExportView, ContractRatingView, RecentContractsView
)
from rizz.pages.views.section_views import (
    SectionEditView, SectionRedoView, TermEditView, CategoryRedoView
)
from rizz.pages.views.context_views import ContractContextView, ContractRethinkView
from rizz.pages.views.analytics import ContractAnalyticsView, ContractStatisticsView
from rizz.pages.views.export_cleanup import ExportCleanupView
# Import new shared exports views
from rizz.pages.views.shared_exports import (
    CleanupExpiredExportsView, SharedExportsListView, DeleteSharedExportView, ResendSharedExportView
)
from rizz.users.views import ContractHistoryView

app_name = 'pages'

urlpatterns = [
    # Core Routes
    path('dashboard/', root_page_view, name="dashboard"),
    
    # Contract Processing Routes
    path('contracts/upload/', ContractUploadView.as_view(), name='contract_upload'),
    path('contracts/success/<int:pk>/', SuccessView.as_view(), name='contract_success'),
    path('contracts/<int:contract_id>/extraction/', ContractExtractionView.as_view(), name='contract_extraction'),
    path('api/contracts/<int:contract_id>/delete/', ContractDeleteView.as_view(), name='contract_delete_api'),
    path('contracts/history/', ContractHistoryView.as_view(), name='contract_history'),
    # Contract Status Check Route
    path('contracts/<int:contract_id>/status/', ContractStatusView.as_view(), name='contract_status'),
    
    # Export Routes
    path('contracts/<int:contract_id>/export/<str:export_format>/', ExportDataView.as_view(), name='export_data'),
    # JSON export
    path('contracts/<int:contract_id>/export/json/', ExportDataView.as_view(), name='export_json'),
    path('contracts/<int:contract_id>/share/', ShareExportView.as_view(), name='share_export'),
    path('exports/<int:pk>/<uuid:token>/download/', DownloadExportView.as_view(), name='download_export'),
    path('exports/cleanup/', ExportCleanupView.as_view(), name='export_cleanup'),
    path('exports/<int:export_id>/delete/', DeleteSharedExportView.as_view(), name='delete_shared_export'),
    path('exports/cleanup/', CleanupExpiredExportsView.as_view(), name='cleanup_expired_exports'),
    
    # New Shared Exports Management Routes
    path('exports/shared/', SharedExportsListView.as_view(), name='shared_exports'),
    path('exports/<int:export_id>/delete/', DeleteSharedExportView.as_view(), name='delete_shared_export'),
    path('exports/resend/', ResendSharedExportView.as_view(), name='resend_shared_export'),
    
    # Section and Term Edit/Redo Routes
    path('contracts/<int:contract_id>/sections/<str:section_key>/edit/', SectionEditView.as_view(), name='edit_section'),
    path('contracts/<int:contract_id>/sections/<str:section_key>/redo/', SectionRedoView.as_view(), name='redo_section'),
    path('contracts/<int:contract_id>/terms/<int:term_id>/edit/', TermEditView.as_view(), name='edit_term'),
    path('contracts/<int:contract_id>/terms/<int:term_id>/redo/', ContractExtractionView.as_view(), name='redo_term'),
    path('contracts/<int:contract_id>/terms/<int:term_id>/redo/', ContractExtractionView.as_view(), {'action': 'redo_term'}, name='redo_term'), 
    path('contracts/<int:contract_id>/terms/<int:term_id>/', TermEditView.as_view(), name='edit_term'),
    path('contracts/<int:contract_id>/terms/redo-all/', ContractExtractionView.as_view(), name='redo_all_terms'),
    path('contracts/<int:contract_id>/terms/redo-all/', ContractExtractionView.as_view(), {'action': 'redo_all_terms'}, name='redo_all_terms'),

    # Add regenerate route
    path('contracts/<int:contract_id>/regenerate/', ContractExtractionView.as_view(), name='regenerate'),
    
    # Category and Analysis Routes
    path('contracts/<int:contract_id>/categories/<str:category>/redo/', CategoryRedoView.as_view(), name='redo_category'),
    path('contracts/<int:contract_id>/regenerate/', ContractExtractionView.as_view(), name='regenerate_analysis'),
    
    # Context and Rethink Routes
    path('contracts/<int:contract_id>/context/', ContractContextView.as_view(), name='contract_context'),
    path('contracts/<int:contract_id>/rethink/', ContractRethinkView.as_view(), name='contract_rethink'),

    # Rating Route
    path('contracts/<int:contract_id>/rate/', ContractRatingView.as_view(), name='contract_rating'),
    
    # Analytics Routes
    path('analytics/', ContractAnalyticsView.as_view(), name='contract_analytics'),
    path('analytics/<int:pk>/', ContractAnalyticsView.as_view(), name='contract_analytics_detail'),
    path('analytics/export/<str:format>/', ContractAnalyticsView.as_view(), name='analytics_export'),
    
    # Statistics Route
    path('contracts/<int:contract_id>/statistics/', ContractStatisticsView.as_view(), name='contract_statistics'),
    
    # Dynamic Pages Route
    path('<str:template_name>/', dynamic_pages_view, name='dynamic_pages'),

    path('contracts/recent/', RecentContractsView.as_view(), name='recent_contracts'),
    path('contracts/access-denied/', AccessDeniedView.as_view(), name='access_denied'),
    path('contracts/<int:contract_id>/check-access/', ContractAccessCheckView.as_view(), name='check_contract_access'),
]

