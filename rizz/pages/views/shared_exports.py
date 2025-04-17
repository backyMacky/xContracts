from django.views.generic import ListView
from django.shortcuts import get_object_or_404, redirect
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.contrib import messages
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.db.models import Sum
from django.conf import settings
import logging

from rizz.pages.models import ExportedDocument

# Set up logger
logger = logging.getLogger(__name__)

class SharedExportsListView(ListView):
    """View for listing all shared exports - accessible without authentication"""
    model = ExportedDocument
    template_name = 'contracts/shared_links.html'
    context_object_name = 'shared_exports'
    paginate_by = 10
    
    def get_queryset(self):
        """Return all exports for public view"""
        queryset = ExportedDocument.objects.all()
        
        # Apply search filter if provided
        search_query = self.request.GET.get('search')
        if search_query:
            queryset = queryset.filter(
                contract__title__icontains=search_query
            ) | queryset.filter(
                contract__file_name__icontains=search_query
            )
        
        return queryset.select_related('contract').order_by('-created_at')
    
    def get_context_data(self, **kwargs):
        """Add additional context data with accurate counts"""
        context = super().get_context_data(**kwargs)
        
        # Get all exports for accurate counting (not just paginated ones)
        all_exports = list(self.get_queryset())
        
        now = timezone.now()
        
        # Calculate total links (all exports)
        context['total_links'] = len(all_exports)
        
        # Calculate counts
        active_count = 0
        expiring_count = 0
        expired_count = 0
        total_downloads = 0
        
        # Add flags for template
        for export in context['shared_exports']:
            # Add expiration info to each export object in the template context
            export.is_expired = now >= export.expiry_date
            export.is_expiring = not export.is_expired and (export.expiry_date - now < timezone.timedelta(hours=24))
            export.export_id = export.id
            
            # Count downloads
            total_downloads += export.download_count
        
        # Do the counting in a separate loop for all exports (not just paginated)
        for export in all_exports:
            is_expired = now >= export.expiry_date
            is_expiring = not is_expired and (export.expiry_date - now < timezone.timedelta(hours=24))
            
            if is_expired:
                expired_count += 1
            else:
                active_count += 1
                if is_expiring:
                    expiring_count += 1
        
        # Set context variables
        context['active_count'] = active_count
        context['expiring_count'] = expiring_count
        context['expired_count'] = expired_count
        context['total_downloads'] = total_downloads
        
        return context

class DeleteSharedExportView(View):
    """View for deleting a single shared export"""
    
    def post(self, request, export_id):
        """Delete a shared export by ID"""
        try:
            # Get the export
            export = ExportedDocument.objects.get(id=export_id)
            
            # Delete the file if it exists
            if export.file:
                export.file.delete(save=False)
            
            # Get contract name for message
            contract_name = export.contract.title or export.contract.file_name
            
            # Delete the export
            export.delete()
            
            messages.success(request, f"Shared link for '{contract_name}' has been deleted.")
        except ExportedDocument.DoesNotExist:
            messages.error(request, "Export not found.")
        except Exception as e:
            logger.error(f"Error deleting export: {str(e)}")
            messages.error(request, f"Error deleting export: {str(e)}")
            
        # Redirect back to shared exports page
        return redirect('pages:shared_exports')
    
class CleanupExpiredExportsView(View):
    """View for cleaning up all expired exports"""
    
    def post(self, request):
        """Delete all expired shared exports"""
        try:
            # Get current time
            now = timezone.now()
            
            # Get all expired exports
            expired_exports = ExportedDocument.objects.filter(expiry_date__lt=now)
            
            # Track stats for message
            deleted_count = 0
            failed_count = 0
            
            # Process each expired export
            for export in expired_exports:
                try:
                    # Delete file if it exists
                    if export.file:
                        export.file.delete(save=False)
                    
                    # Delete the export
                    export.delete()
                    deleted_count += 1
                except Exception as e:
                    logger.error(f"Error deleting expired export {export.id}: {str(e)}")
                    failed_count += 1
            
            # Show appropriate message based on results
            if deleted_count > 0:
                messages.success(request, f"Successfully deleted {deleted_count} expired shared link(s).")
            if failed_count > 0:
                messages.warning(request, f"Failed to delete {failed_count} expired shared link(s). See logs for details.")
            if deleted_count == 0 and failed_count == 0:
                messages.info(request, "No expired shared links found to delete.")
                
        except Exception as e:
            logger.error(f"Error in cleanup expired exports: {str(e)}")
            messages.error(request, f"Error cleaning up expired exports: {str(e)}")
            
        # Redirect back to shared exports page
        return redirect('pages:shared_exports')   
    
class ResendSharedExportView(View):
    """View for resending a shared export email"""
    
    def post(self, request):
        """Resend the shared export email"""
        export_id = request.POST.get('export_id')
        email = request.POST.get('email')
        
        if not export_id or not email:
            messages.error(request, "Both export ID and email are required.")
            return redirect('pages:shared_exports')
        
        # Get the export
        export = get_object_or_404(ExportedDocument, id=export_id)
        
        # Check if export is expired
        now = timezone.now()
        if now >= export.expiry_date:
            messages.error(request, "This export has expired and cannot be shared.")
            return redirect('pages:shared_exports')
        
        # Update email recipient
        export.email_recipient = email
        export.save()
        
        # Generate shared URL
        shared_url = request.build_absolute_uri(
            reverse('pages:download_export', kwargs={
                'pk': export.pk,
                'token': export.download_token
            })
        )
        
        # Store URL
        export.shared_url = shared_url
        export.save()
        
        # Send email
        try:
            self.send_share_email(request, export, email)
            messages.success(request, f"Export link has been resent to {email}.")
        except Exception as e:
            logger.error(f"Error sending email: {str(e)}")
            messages.error(request, f"Error sending email: {str(e)}")
        
        return redirect('pages:shared_exports')
    
    def send_share_email(self, request, export, recipient_email):
        """Send share email with download link"""
        context = {
            'contract_title': export.contract.title or export.contract.file_name,
            'expiry_date': export.expiry_date,
            'download_url': export.shared_url,
            'format': export.format.upper(),
            'hours_remaining': int((export.expiry_date - timezone.now()).total_seconds() / 3600)
        }

        html_content = render_to_string('emails/export_share.html', context)
        text_content = strip_tags(html_content)

        email = EmailMultiAlternatives(
            subject=f'Contract Analysis Export - {export.contract.title or export.contract.file_name}',
            body=text_content,
            from_email=settings.DEFAULT_FROM_EMAIL,   
            to=[recipient_email]
        )
        
        email.attach_alternative(html_content, "text/html")
        email.send()
