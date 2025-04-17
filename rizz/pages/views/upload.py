# Standard library imports
import os
import json
import tempfile
import uuid
import logging
from venv import logger

# Django imports
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.views.generic import CreateView, DetailView
from django.core.exceptions import ValidationError

# Local imports and models
from rizz.pages.models import Contract, ExtractionProfile

# Third-party library imports
import fitz  # PyMuPDF for PDF handling
from docx import Document as DocxDocument

# handle_upload processes
class ContractUploadView(CreateView):
   model = Contract
   template_name = 'contracts/upload.html'
   fields = ['file']

   def get_context_data(self, **kwargs):
       context = super().get_context_data(**kwargs)
       context['extraction_profiles'] = ExtractionProfile.objects.filter(is_default=True)
       context['max_file_size'] = settings.MAX_UPLOAD_SIZE
       context['allowed_extensions'] = ['.pdf', '.docx']
       
       # Only show recent uploads for authenticated users who are not trial users
       if self.request.user.is_authenticated and not self.request.session.get('is_trial_session'):
           recent_uploads = Contract.objects.filter(user=self.request.user).order_by('-uploaded_at')[:5]
           context['recent_uploads'] = recent_uploads
           context['upload_count'] = Contract.objects.filter(user=self.request.user).count()
           context['completed_count'] = Contract.objects.filter(user=self.request.user, status='completed').count()
       else:
           context['recent_uploads'] = []
           context['upload_count'] = 0
           context['completed_count'] = 0
           
       return context

   def form_valid(self, form):
       form.instance.user = self.request.user
       return super().form_valid(form)

   def post(self, request, *args, **kwargs):
       try:
           action = request.POST.get('action', 'upload')
           if action == 'preview':
               return self.handle_preview(request)
           elif action == 'upload':
               return self.handle_upload(request)
           elif action == 'save_profile':
               return self.handle_save_profile(request)
           else:
               return JsonResponse({
                   'status': 'error', 
                   'message': 'Invalid action'
               }, status=400)
       except Exception as e:
           return JsonResponse({
               'status': 'error', 
               'message': str(e)
           }, status=500)

   def handle_upload(self, request):
        try:
            contract_file = request.FILES.get('file')
            text_message = request.POST.get('text_message', '').strip()
            voice_message = request.FILES.get('voice_message')

            if not contract_file:
                raise ValidationError("No file provided.")

            if contract_file.size > settings.MAX_UPLOAD_SIZE:
                raise ValidationError(
                    f"File size must be less than {settings.MAX_UPLOAD_SIZE/1024/1024}MB."
                )

            ext = os.path.splitext(contract_file.name)[1].lower()
            if ext not in ['.pdf', '.docx']:
                raise ValidationError("Only PDF and DOCX files are allowed.")

            # Create contract with additional fields
            contract = Contract.objects.create(
                file=contract_file,
                file_name=contract_file.name,
                file_type=ext[1:],
                file_size=contract_file.size,
                text_message=text_message
            )

            # Handle voice message if provided
            if voice_message:
                if voice_message.size > 5 * 1024 * 1024:  # 5MB limit for voice
                    raise ValidationError("Voice message must be less than 5MB.")

                contract.voice_message = voice_message
                contract.save()

            # Generate unique view token for the contract
            contract.view_token = uuid.uuid4().hex
            contract.save()

            return JsonResponse({
                'status': 'success',
                'redirect_url': reverse('pages:contract_extraction', kwargs={'contract_id': contract.pk}) + '?step=1',
                'unique_view_link': reverse('pages:contract_extraction', kwargs={'contract_id': contract.pk}) + '?token=' + contract.view_token
            })

        except ValidationError as ve:
            return JsonResponse({'status': 'error', 'message': str(ve)}, 
                              status=400)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, 
                              status=500)
                          

   def handle_save_profile(self, request):
       try:
           name = request.POST.get('profile_name')
           description = request.POST.get('profile_description')
           focus_areas = json.loads(request.POST.get('focus_areas', '{}'))

           profile = ExtractionProfile.objects.create(
               name=name,
               description=description,
               focus_areas=focus_areas,
               is_default=True
           )

           return JsonResponse({
               'status': 'success',
               'profile_id': profile.id,
               'message': 'Profile saved successfully'
           })

       except Exception as e:
           return JsonResponse({
               'status': 'error',
               'message': str(e)
           }, status=500)

   def handle_preview(self, request):
       file = request.FILES.get('file')
       if not file:
           return JsonResponse({'status': 'error', 'message': 'No file provided.'}, status=400)

       try:
           with tempfile.NamedTemporaryFile(delete=False) as temp_file:
               for chunk in file.chunks():
                   temp_file.write(chunk)
               temp_path = temp_file.name

           preview_text = ''
           if file.name.endswith('.pdf'):
               preview_text = self.generate_pdf_preview(temp_path)
           elif file.name.endswith('.docx'):
               preview_text = self.generate_docx_preview(temp_path)

           os.unlink(temp_path)
           return JsonResponse({'status': 'success', 'preview': preview_text[:2000]})

       except Exception as e:
           return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

   def generate_pdf_preview(self, file_path):
       with fitz.open(file_path) as pdf:
           return "".join([page.get_text() for page in pdf[:3]])

   def generate_docx_preview(self, file_path):
       doc = DocxDocument(file_path)
       return "\n".join(para.text for para in doc.paragraphs[:20])

# success page  after upload
class SuccessView(DetailView):
    model = Contract
    template_name = 'contracts/success.html'
    context_object_name = 'contract'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['CONTRACT_ID'] = self.object.id
        context['loading_messages'] = [
            "Analyzing document structure...",
            "Extracting key terms and clauses...", 
            "Identifying risk factors...",
            "Generating comprehensive summary..."
        ]
        return context