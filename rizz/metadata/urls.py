# rizz/metadata/urls.py
from django import views
from django.urls import path
from rizz.metadata.views import (
     AnalyticsDashboardView, ContractResultsView,
    DashboardView, 
  
    QueueMetricsView,  
    TaskQueueView
    
    
  
)    


app_name = 'metadata'

urlpatterns = [
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    path('contract_results/', ContractResultsView.as_view(), name='contract_results'),
    path('delete_contract/<uuid:contract_id>/', DashboardView.as_view(), name='delete_contract'),
     
    # Analytics URLs
    path('analytics_dashboard/', AnalyticsDashboardView.as_view(), name='analytics_dashboard'),
    # Monitoring URLs
   # path('monitoring/audit-logs/', AuditLogsView.as_view(), name='audit_logs'),
    path('monitoring/task-queue/', TaskQueueView.as_view(), name='task_queue'),
    
    path('monitoring/metrics/queue/', QueueMetricsView.as_view(), name='queue_metrics'),
     
    
    
]
