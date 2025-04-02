
from django.views.generic import ListView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.contrib import messages
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.conf import settings
import logging

from rizz.pages.models import ExportedDocument

# Set up logger
logger = logging.getLogger(__name__)

class SharedExportsListView(LoginRequiredMixin, ListView):
    """View for listing all shared exports for a user"""
    model = ExportedDocument
    template_name = 'contracts/shared_links.html'
    context_object_name = 'shared_exports'
    paginate_by = 10
    
    def get_queryset(self):
        """Filter exports by the current user"""
        queryset = ExportedDocument.objects.filter(
            contract__user=self.request.user
        ).select_related('contract').order_by('-created_at')
        
        # Add expiring flag for styling
        now = timezone.now()
        for item in queryset:
            item.is_expiring = not item.is_expired and item.expiry_date - now < timezone.timedelta(hours=24)
            
        return queryset
    
    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)
        now = timezone.now()
        
        # Calculate active count
        active_exports = [
            export for export in context['shared_exports'] 
            if not export.is_expired and export.expiry_date > now
        ]
        context['active_count'] = len(active_exports)
        
        return context
        

class DeleteSharedExportView(LoginRequiredMixin, View):
    """View for deleting a shared export"""
    
    def post(self, request, export_id):
        """Delete a shared export"""
        export = get_object_or_404(
            ExportedDocument,
            id=export_id,
            contract__user=request.user
        )
        
        # Get contract title for success message
        contract_title = export.contract.title or export.contract.file_name
        
        # Delete the file
        if export.file:
            export.file.delete(save=False)
        
        # Delete the export record
        export.delete()
        
        messages.success(request, f"Shared export for '{contract_title}' has been deleted.")
        return redirect('pages:shared_exports')


class ResendSharedExportView(LoginRequiredMixin, View):
    """View for resending a shared export email"""
    
    def post(self, request):
        """Resend the shared export email"""
        export_id = request.POST.get('export_id')
        email = request.POST.get('email')
        
        if not export_id or not email:
            messages.error(request, "Both export ID and email are required.")
            return redirect('pages:shared_exports')
        
        # Get the export
        export = get_object_or_404(
            ExportedDocument,
            id=export_id,
            contract__user=request.user
        )
        
        # Check if export is expired
        if export.is_expired:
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