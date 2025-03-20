from django.contrib import admin
from django.urls import path
from django.http import HttpResponse
from django.template.response import TemplateResponse
from django.contrib import messages
from django.shortcuts import redirect
import os
import datetime
from django.db import models
from django.utils.html import format_html

# Register your models here.
from .models import (
    Contract, ExtractedData, AnonymizedContractMetadata,
    ContractLearningFeedback, ExtractionProfile, GlossaryTerm,
    ExtractionCategory, ExtractionTerm, ContractAnalytics,
    ContractDeliverable, ExportedDocument, ContractClause,
    FileStatistics, ContractGlossaryTerm, AnalysisProfile
)

# Admin class for Contract model with improved display
@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = ('file_name', 'uploaded_at', 'user', 'status', 'file_size_display')
    list_filter = ('status', 'uploaded_at')
    search_fields = ('file_name', 'user__email')
    readonly_fields = ('uploaded_at', 'file_size')
    date_hierarchy = 'uploaded_at'
    change_form_template = 'admin/contract_detail.html'
    
    def file_size_display(self, obj):
        """Display file size in a human-readable format"""
        size_kb = obj.file_size / 1024
        if size_kb < 1024:
            return f"{size_kb:.2f} KB"
        else:
            size_mb = size_kb / 1024
            return f"{size_mb:.2f} MB"
    file_size_display.short_description = "File Size"

# Register other models
admin.site.register(ExtractedData)
admin.site.register(AnonymizedContractMetadata)
admin.site.register(ContractLearningFeedback)
admin.site.register(GlossaryTerm)
admin.site.register(ExtractionCategory)
admin.site.register(ExtractionTerm)
admin.site.register(ContractAnalytics)
admin.site.register(ContractDeliverable)
admin.site.register(ExportedDocument)
admin.site.register(ContractClause)
admin.site.register(FileStatistics)
admin.site.register(ContractGlossaryTerm)
admin.site.register(AnalysisProfile)

# Admin class for Extraction Profiles with better organization
@admin.register(ExtractionProfile)
class ExtractionProfileAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_default', 'user', 'created_at')
    list_filter = ('is_default', 'created_at')
    search_fields = ('name', 'description')
    readonly_fields = ('created_at',)
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'description', 'is_default')
        }),
        ('Creation Details', {
            'fields': ('user', 'created_at')
        }),
    )

class LogViewerAdmin(admin.ModelAdmin):
    """Admin interface to view logs"""
    
    change_list_template = 'admin/view_logs.html'
    
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('view_logs/', self.admin_site.admin_view(self.view_logs), name='view_logs'),
            path('clear_logs/', self.admin_site.admin_view(self.clear_logs), name='clear_logs'),
            path('download_log/<str:log_name>/', self.admin_site.admin_view(self.download_log), name='download_log'),
        ]
        return custom_urls + urls
    
    def view_logs(self, request):
        log_dir = os.path.join(os.getcwd(), 'logs')
        
        if not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)
            return HttpResponse("Logs directory created. No logs available yet.")
        
        logs = []
        for filename in os.listdir(log_dir):
            if filename.startswith('debug_'):
                file_path = os.path.join(log_dir, filename)
                file_size = os.path.getsize(file_path)
                modified_time = os.path.getmtime(file_path)
                modified_date = datetime.datetime.fromtimestamp(modified_time)
                
                logs.append({
                    'name': filename,
                    'path': file_path,
                    'size': f"{file_size / 1024:.2f} KB",
                    'modified': modified_time,
                    'modified_date': modified_date.strftime('%Y-%m-%d %H:%M:%S')
                })
        
        # Sort logs by modification time (newest first)
        logs.sort(key=lambda x: x['modified'], reverse=True)
        
        # If a specific log is requested, show its contents
        log_content = None
        selected_log = request.GET.get('log')
        
        # Get filter term if provided
        filter_term = request.GET.get('filter', '')
        
        if selected_log:
            try:
                with open(os.path.join(log_dir, selected_log), 'r') as f:
                    content = f.read()
                    
                    # Apply filtering if a filter term is provided
                    if filter_term:
                        filtered_lines = []
                        for line in content.split('\n'):
                            if filter_term.lower() in line.lower():
                                filtered_lines.append(line)
                        log_content = '\n'.join(filtered_lines)
                    else:
                        log_content = content
            except Exception as e:
                log_content = f"Error reading log: {str(e)}"
        
        context = {
            'logs': logs,
            'log_content': log_content,
            'selected_log': selected_log,
            'filter_term': filter_term,
            'title': 'Log Viewer',
            'opts': self.model._meta,
        }
        
        return TemplateResponse(request, 'admin/view_logs.html', context)
    
    def clear_logs(self, request):
        """Clear all log files except the current one"""
        log_dir = os.path.join(os.getcwd(), 'logs')
        
        if not os.path.exists(log_dir):
            messages.error(request, "Logs directory not found.")
            return redirect('admin:pages_logentry_changelist')
        
        # Keep the most recent log
        logs = []
        for filename in os.listdir(log_dir):
            if filename.startswith('debug_'):
                file_path = os.path.join(log_dir, filename)
                modified_time = os.path.getmtime(file_path)
                logs.append((filename, file_path, modified_time))
        
        # Sort by modification time (newest first)
        logs.sort(key=lambda x: x[2], reverse=True)
        
        # Delete all logs except the newest
        if logs:
            newest_log = logs[0][0]
            deleted_count = 0
            
            for filename, file_path, _ in logs[1:]:
                try:
                    os.remove(file_path)
                    deleted_count += 1
                except Exception as e:
                    messages.error(request, f"Error deleting {filename}: {str(e)}")
            
            messages.success(request, f"Cleared {deleted_count} old log files. Kept the most recent log: {newest_log}")
        else:
            messages.info(request, "No log files found to clear.")
        
        return redirect('admin:pages_logentry_changelist')
    
    def download_log(self, request, log_name):
        """Download a specific log file"""
        log_dir = os.path.join(os.getcwd(), 'logs')
        file_path = os.path.join(log_dir, log_name)
        
        if not os.path.exists(file_path):
            messages.error(request, f"Log file {log_name} not found.")
            return redirect('admin:pages_logentry_changelist')
        
        try:
            with open(file_path, 'r') as f:
                content = f.read()
            
            response = HttpResponse(content, content_type='text/plain')
            response['Content-Disposition'] = f'attachment; filename="{log_name}"'
            return response
        except Exception as e:
            messages.error(request, f"Error downloading log: {str(e)}")
            return redirect('admin:pages_logentry_changelist')

# Create a dummy model for admin registration
class LogEntry(models.Model):
    """Dummy model for log viewer admin"""
    class Meta:
        verbose_name_plural = 'Debug Logs'
        app_label = 'pages'
        managed = False  # Not managed in database
        
# Register the admin view with the dummy model
admin.site.register(LogEntry, LogViewerAdmin)

 