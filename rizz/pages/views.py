# Standard library imports
from decimal import Decimal
import difflib
from multiprocessing import Value
from multiprocessing.pool import AsyncResult
import os
import re
import json
import csv
import tempfile
from datetime import date, datetime, timedelta, timezone
from dateutil.parser import parse as parse_date
from io import BytesIO
import uuid
from venv import logger

# Django imports
from celery import shared_task
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.http import FileResponse, JsonResponse, HttpResponse, HttpResponseRedirect
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DetailView, UpdateView, TemplateView, ListView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.mail import EmailMessage
from django.utils import timezone 
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.template import TemplateDoesNotExist
from django.db import transaction
from django.db import models
from django.db.models import Count, Q, F, Value, CharField
from django.db.models.functions import TruncDate, TruncMonth, Upper, Cast, Concat
from django.contrib import messages
from django.forms import model_to_dict
from django.core.validators import ValidationError
from django.core.mail import EmailMultiAlternatives

# Third-party library imports
import docx
import fitz  # PyMuPDF for PDF handling
from PyPDF2 import PdfReader
from docx import Document as DocxDocument
from matplotlib import style
from openpyxl import Workbook
from openpyxl.styles import Font, Border, Side
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
import requests

# For Word documents
from docx import Document
from docx.shared import RGBColor, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from openpyxl.styles import PatternFill
from openpyxl.styles import Font

# OpenAI API setup
from openai import OpenAI
from config.settings.base import OPENAI_API_KEY

# Initialize the OpenAI client with the API key
client = OpenAI(api_key=OPENAI_API_KEY)  # Initialize with explicit API key

# Local imports (app-specific models and services)
from rizz.pages.models import (
    CATEGORY_CHOICES,
    Contract,
    ContractAnalytics,
    ContractClause,
    ContractDeliverable,
    ExportedDocument, 
    ExtractedData, 
    AnonymizedContractMetadata, 
    ContractLearningFeedback,
    ExtractionCategory, 
    ExtractionProfile, 
    GlossaryTerm,
    FileStatistics
)


def root_page_view(request):
    try:
        return render(request, 'pages/index.html')
    except TemplateDoesNotExist:
        return render(request, 'pages/pages-404.html')
 
 
def dynamic_pages_view(request, template_name):
    try:
        return render(request, f'pages/{template_name}.html')
    except TemplateDoesNotExist:
        return render(request, f'pages/pages-404.html')


 
#Contract upload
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
                'unique_view_link': reverse('pages:contract_success', kwargs={'pk': contract.pk}) + '?token=' + contract.view_token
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


class SuccessView(DetailView):
    model = Contract
    template_name = 'contracts/success.html'
    context_object_name = 'contract'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['CONTRACT_ID'] = self.object.id  # Add this line
        context['loading_messages'] = [
            "Analyzing document structure...",
            "Extracting key terms and clauses...", 
            "Identifying risk factors...",
            "Generating comprehensive summary..."
        ]
        return context
        
       
#Contract Extraction        
class ContractExtractionView(View):
    """Handles contract extraction, multi-step processing for deliverables, clauses, and summary review."""

    template_name_step1 = 'contracts/extraction_step1.html'
    template_name_step2 = 'contracts/extraction_step2.html'

    def serialize_for_session(self, obj):
        """Helper to make objects session-friendly"""
        if isinstance(obj, dict):
            return {k: self.serialize_for_session(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self.serialize_for_session(item) for item in obj]
        elif isinstance(obj, (datetime, date)):
            return obj.isoformat()
        elif hasattr(obj, '_asdict'):
            return self.serialize_for_session(obj._asdict())
        elif isinstance(obj, (int, float, str, bool, type(None))):
            return obj
        else:
            return str(obj)
    
    def save_partner_info_to_db(self, contract, partner_info):
        """Save partner info to database for persistence"""
        try:
            # Create or update a ContractClause for partner info
            clause, created = ContractClause.objects.update_or_create(
                contract=contract,
                title='Partner Information',
                defaults={
                    'clause_type': 'standard',
                    'content': json.dumps(partner_info),
                    'contractual_parties': partner_info.get('company_name', '')
                }
            )
            return clause
        except Exception as e:
            logger.error(f"Error saving partner info to DB: {str(e)}")
            return None

    def save_deliverables_to_db(self, contract, deliverables):
        """Save deliverables to database for persistence"""
        try:
            for deliverable in deliverables:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='standard',
                    title=deliverable.get('title', 'Unnamed Deliverable'),
                    content=deliverable.get('description', ''),
                    key_deliverables={
                        'items': [deliverable],
                        'status': 'pending'
                    }
                )
            return True
        except Exception as e:
            logger.error(f"Error saving deliverables to DB: {str(e)}")
            return False

    def save_clauses_to_db(self, contract, standard_clauses, advanced_clauses):
        """Save clauses to database for persistence"""
        try:
            # Save standard clauses
            for clause in standard_clauses:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='standard',
                    title=clause.get('title', 'Unnamed Clause'),
                    content=clause.get('content', ''),
                    payment_term=clause.get('payment_term'),
                    start_date=clause.get('start_date'),
                    end_date=clause.get('end_date'),
                    contractual_parties=clause.get('contractual_parties'),
                    key_deliverables=clause.get('key_deliverables', {})
                )
            
            # Save advanced clauses
            for clause in advanced_clauses:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='advanced',
                    title=clause.get('title', 'Unnamed Clause'),
                    content=clause.get('content', ''),
                    minimum_commitment=clause.get('minimum_commitment'),
                    volume_discounts=clause.get('volume_discounts'),
                    governing_law=clause.get('governing_law')
                )
            return True
        except Exception as e:
            logger.error(f"Error saving clauses to DB: {str(e)}")
            return False
                    

    def get(self, request, contract_id):
        contract = get_object_or_404(Contract, id=contract_id)
        step = request.GET.get('step', '1')
    
        try:
            context = {
                'contract': contract,
                'CONTRACT_ID': contract_id  
            }
            combined_text = self.combine_inputs(contract)
            if not combined_text:
                raise Exception("No text could be extracted from the contract")
    
            if step == '1':
                # Extract partner information from the actual contract text
                partner_info = self.extract_partner_info(combined_text)
                context.update({'partner_info': partner_info})
    
                # Store partner info in session with serialization
                request.session[f'partner_info_{contract_id}'] = self.serialize_for_session(partner_info)
                
                # Also save to database for persistence across steps
                self.save_partner_info_to_db(contract, partner_info)
    
                # Extract deliverables with enhanced focus
                deliverables = self.extract_deliverables(combined_text, contract_id)
                
                # Store deliverables in session with serialization
                request.session[f'deliverables_{contract_id}'] = self.serialize_for_session(deliverables)
                
                # Also save deliverables to database
                self.save_deliverables_to_db(contract, deliverables)
    
                # Extract standard clauses without duplication
                standard_clauses = []
                payment_term_added = False
    
                raw_clauses = self.extract_standard_clauses(combined_text)
    
                for clause in raw_clauses:
                    # Skip if this is a duplicate payment term
                    if 'payment' in clause.get('title', '').lower():
                        if not payment_term_added:
                            standard_clauses.append(clause)
                            payment_term_added = True
                        continue  # Skip duplicate payment terms
                    standard_clauses.append(clause)
    
                # Extract advanced clauses
                advanced_clauses = self.extract_advanced_clauses(combined_text)
    
                # Store clauses in session with serialization
                request.session[f'standard_clauses_{contract_id}'] = self.serialize_for_session(standard_clauses)
                request.session[f'advanced_clauses_{contract_id}'] = self.serialize_for_session(advanced_clauses)
                
                # Also save both types of clauses to database
                self.save_clauses_to_db(contract, standard_clauses, advanced_clauses)
    
                context.update({
                    'partner_info': partner_info,
                    'deliverables': deliverables,
                    'standard_clauses': standard_clauses,
                    'advanced_clauses': advanced_clauses
                })
    
                return render(request, self.template_name_step1, context)
        
            # Step 2: Generate or Fetch Summary and Extracted Data
            elif step == '2':
                try:
                    # First check if we have any extracted data
                    extracted_data = ExtractedData.objects.filter(contract=contract)

                    # Get or create file statistics
                    file_stats, created = FileStatistics.objects.get_or_create(
                        contract=contract,
                        defaults={
                            'file_name': contract.file_name,
                            'file_size': contract.file_size,
                            'status': contract.status
                        }
                    )

                    # Update file statistics
                    file_stats.update_completion_stats()

                    # Get AI model stats from analytics
                    analytics = ContractAnalytics.objects.filter(contract=contract).first()
                    ai_stats = {}
                    if analytics:
                        ai_stats = {
                            'model': analytics.model_name,
                            'version': analytics.model_version,
                            'total_tokens': analytics.total_tokens,
                            'total_requests': analytics.total_requests,
                            'average_response_time': analytics.average_response_time
                        }

                    # Calculate extraction statistics
                    total_items = extracted_data.count()
                    categories_count = extracted_data.values('category').distinct().count()
                    
                    # Get items per category with proper formatting
                    items_per_category = []
                    for category, _ in CATEGORY_CHOICES:
                        count = extracted_data.filter(category=category).count()
                        if count > 0:
                            items_per_category.append({
                                'category': category.replace('_', ' '),
                                'count': count
                            })

                    # Calculate completion stats
                    extracted_data = ExtractedData.objects.filter(contract=contract)
                    total_items = extracted_data.count()
                    completed_items = extracted_data.filter(
                        Q(risk__isnull=False) & 
                        Q(compliance__isnull=False) & 
                        Q(description__isnull=False)
                    ).count()

                    completion_percentage = (completed_items / total_items * 100) if total_items > 0 else 0        

                    # Update extraction stats
                    extraction_stats = {
                        'total_items': total_items,
                        'categories_count': extracted_data.values('category').distinct().count(),
                        'items_per_category': items_per_category,
                        'successful_extractions': completed_items,
                        'failed_extractions': total_items - completed_items,
                        'extraction_duration': file_stats.extraction_duration,
                        'completion_percentage': completion_percentage
                    }

                    # If no extracted data exists, extract and save it
                    if not extracted_data.exists():
                        # Extract data using existing extract_and_assess method
                        analysis_result = self.extract_and_assess(combined_text, contract.id)

                        # Store the extracted terms
                        if 'terms' in analysis_result:
                            for term_data in analysis_result['terms']:
                                ExtractedData.objects.create(
                                    contract=contract,
                                    term=term_data.get('term', ''),
                                    description=term_data.get('description', ''),
                                    risk=term_data.get('risk', 'LOW'),
                                    compliance=term_data.get('compliance', 'COMPLIANT'),
                                    category=term_data.get('category', 'document_identification')
                                )

                        # Update statistics after extraction
                        total_items = extracted_data.count()
                        categories_count = extracted_data.values('category').distinct().count()
                        
                        # Recalculate items per category
                        items_per_category = []
                        for category, _ in CATEGORY_CHOICES:
                            count = extracted_data.filter(category=category).count()
                            if count > 0:
                                items_per_category.append({
                                    'category': category.replace('_', ' '),
                                    'count': count
                                })

                        extraction_stats.update({
                            'total_items': total_items,
                            'categories_count': categories_count,
                            'items_per_category': items_per_category
                        })

                    # Get or generate summary
                    if step == '2':
                         
                        summary = cache.get(f'contract_summary_{contract_id}')
                        if not summary:
                            summary = request.session.get(f'summary_{contract_id}')
                            if not summary:
                                combined_text = self.combine_inputs(contract)
                                summary = self.generate_initial_summary(combined_text)
                                if summary:
                                    cache.set(f'contract_summary_{contract_id}', summary, timeout=3600)
                                    request.session[f'summary_{contract_id}'] = summary

                    # Get the categorized terms
                    categorized_terms = self.organize_terms_by_category(
                        extracted_data.values(
                            'id', 'term', 'description', 'risk', 'compliance', 'category'
                        )
                    )

                    # Update context with all data including statistics
                    context.update({
                        'summary_sections': {
                            'executive_summary': {'title': 'Executive Summary', 'content': summary.get('executive_summary', '')},
                            'key_clauses': {'title': 'Key Clauses and Terms', 'content': summary.get('key_clauses', '')},
                            'financial_obligations': {'title': 'Financial Obligations', 'content': summary.get('financial_obligations', '')},
                            'risk_factors': {'title': 'Risk Factors', 'content': summary.get('risk_factors', '')},
                            'compliance_requirements': {'title': 'Compliance Requirements', 'content': summary.get('compliance_requirements', '')},
                            'important_deadlines': {'title': 'Important Deadlines', 'content': summary.get('important_deadlines', '')},
                            'recommendations': {'title': 'Recommendations', 'content': summary.get('recommendations', '')}
                        },
                        'categorized_terms': categorized_terms,
                        'has_data': True,
                        'total_terms': total_items,
                        'risk_distribution': {
                            'HIGH': extracted_data.filter(risk='HIGH').count(),
                            'MEDIUM': extracted_data.filter(risk='MEDIUM').count(),
                            'LOW': extracted_data.filter(risk='LOW').count()
                        },
                        'compliance_distribution': {
                            'COMPLIANT': extracted_data.filter(compliance='COMPLIANT').count(),
                            'NON-COMPLIANT': extracted_data.filter(compliance='NON-COMPLIANT').count()
                        },
                        # Include all statistics in context
                        'file_statistics': file_stats,
                        'ai_stats': ai_stats,
                        'extraction_stats': extraction_stats,
                        # Add contract clauses for reference
                        'standard_clauses': ContractClause.objects.filter(contract=contract, clause_type='standard'),
                        'advanced_clauses': ContractClause.objects.filter(contract=contract, clause_type='advanced'),
                        # Add deliverables
                        'deliverables': ContractClause.objects.filter(contract=contract, key_deliverables__isnull=False)
                    })

                    # Update contract status
                    contract.status = 'completed'
                    contract.save()

                    # Log the data for debugging
                    logger.info(f"Contract {contract_id} processing completed")
                    logger.info(f"Total terms extracted: {total_items}")
                    logger.info(f"Categories populated: {list(categorized_terms.keys())}")

                    return render(request, self.template_name_step2, context)

                except Exception as e:
                    logger.error(f"Error in step 2 processing: {str(e)}", exc_info=True)
                    raise

        except Exception as e:
            logger.error(f"Error in contract extraction: {str(e)}", exc_info=True)
            return render(request, 'contracts/error.html', {'error': str(e)})
        
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all pafrts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    



    def post(self, request, contract_id):
        contract = get_object_or_404(Contract, id=contract_id)
        action = request.POST.get('action', '')

        try:
            with transaction.atomic():
                # Handle regenerate and extract actions
                if action in ['extract', 'regenerate']:
                    combined_text = self.combine_inputs(contract)
                    if not combined_text:
                        return JsonResponse({'status': 'error', 'message': "No text extracted"}, status=400)

                    # Generate summary first
                    summary = self.generate_initial_summary(combined_text)
                    if not summary:
                        return JsonResponse({'status': 'error', 'message': "Failed to generate summary"}, status=400)

                    extracted_data = self.extract_and_assess(combined_text, contract_id)
                    deliverables = self.extract_deliverables(combined_text, contract_id)

                    # Clear existing data with checks
                    ExtractedData.objects.filter(contract=contract).delete()
                    ContractClause.objects.filter(contract=contract).delete()

                    # Store summary sections
                    formatted_summary = {
                        'executive_summary': {'title': 'Executive Summary', 'content': summary.get('executive_summary', '')},
                        'key_clauses': {'title': 'Key Clauses and Terms', 'content': summary.get('key_clauses', '')},
                        'financial_obligations': {'title': 'Financial Obligations', 'content': summary.get('financial_obligations', '')},
                        'risk_factors': {'title': 'Risk Factors', 'content': summary.get('risk_factors', '')},
                        'compliance_requirements': {'title': 'Compliance Requirements', 'content': summary.get('compliance_requirements', '')},
                        'important_deadlines': {'title': 'Important Deadlines', 'content': summary.get('important_deadlines', '')},
                        'recommendations': {'title': 'Recommendations', 'content': summary.get('recommendations', '')}
                    }

                    # Store in both cache and session
                    cache.set(f'contract_summary_{contract_id}', formatted_summary, timeout=3600)
                    request.session[f'summary_{contract_id}'] = formatted_summary

                    # Store extracted terms with better validation
                    if 'terms' in extracted_data and isinstance(extracted_data['terms'], (list, tuple)):
                        for term in extracted_data['terms']:
                            if isinstance(term, dict):
                                # Add error handling for term creation
                                try:
                                    ExtractedData.objects.create(
                                        contract=contract,
                                        term=term.get('term', ''),
                                        description=term.get('description', 'No description available'),
                                        risk=term.get('risk', 'LOW').upper(),
                                        compliance=term.get('compliance', 'COMPLIANT').upper(),
                                        category=term.get('category', 'document_identification'),
                                        annotations=json.dumps({
                                            'analysis_date': timezone.now().isoformat(),
                                            'confidence_score': 0.8,
                                            'source': 'ai_extraction'
                                        })
                                    )
                                except Exception as e:
                                    logger.error(f"Error creating term: {str(e)}")
                                    continue

                    # Store deliverables with validation
                    if deliverables and isinstance(deliverables, (list, tuple)):
                        for deliverable in deliverables:
                            if isinstance(deliverable, dict):
                                ContractClause.objects.create(
                                    contract=contract,
                                    clause_type='standard',
                                    title=deliverable.get('title', ''),
                                    content=deliverable.get('description', ''),
                                    key_deliverables={'items': [deliverable]}
                                )

                    # Update contract status
                    contract.status = 'completed'
                    contract.save()

                    # Store in session with validation
                    if isinstance(extracted_data, dict) and 'terms' in extracted_data:
                        request.session[f'extracted_items_{contract_id}'] = extracted_data['terms']

                    return JsonResponse({'status': 'success', 'message': 'Extraction completed'})

                # Handle redo all terms action with improved error handling
                elif action == 'redo_all_terms':
                    terms = ExtractedData.objects.filter(contract=contract)
                    combined_text = self.combine_inputs(contract)

                    if not terms.exists():
                        return JsonResponse({'status': 'error', 'message': 'No terms found to redo'}, status=404)

                    if not combined_text:
                        return JsonResponse({'status': 'error', 'message': 'Failed to extract contract text'}, status=400)

                    updated_terms = []
                    for term in terms:
                        try:
                            processed_term = self.process_term_response(
                                combined_text, 
                                term.term, 
                                term.category
                            )
                            if processed_term:
                                term.description = processed_term.get('description', term.description)
                                term.risk = processed_term.get('risk', term.risk)
                                term.compliance = processed_term.get('compliance', term.compliance)
                                term.save()
                                updated_terms.append(model_to_dict(term))
                        except Exception as e:
                            logger.error(f"Error processing term {term.id}: {str(e)}")
                            continue

                    return JsonResponse({
                        'status': 'success',
                        'message': 'All terms regenerated successfully',
                        'terms': updated_terms
                    })

                # Redo term with improved validation
                elif action == 'redo_term':
                    try:
                        term_id = request.POST.get('term_id')
                        if not term_id:
                            return JsonResponse({'status': 'error', 'message': 'Term ID is required'}, status=400)

                        term = ExtractedData.objects.get(id=term_id, contract=contract)
                        combined_text = self.combine_inputs(contract)

                        if not combined_text:
                            return JsonResponse({'status': 'error', 'message': 'Failed to extract contract text'}, status=400)

                        prompt = f"""
                        Regenerate analysis for this term:
                        Term: {term.term}
                        Category: {term.category}

                        Provide:
                        1. Brief description (2-3 sentences)
                        2. Risk assessment (HIGH/MEDIUM/LOW)
                        3. Compliance status (COMPLIANT/NON-COMPLIANT)

                        Contract Text:
                        <contract_text>{combined_text[:2000]}</contract_text>
                        """

                        response = client.chat.completions.create(
                            model="gpt-4o-mini",
                            messages=[
                                {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                                {"role": "user", "content": prompt}
                            ],
                            max_tokens=800,
                            temperature=0.2
                        )

                        new_content = response.choices[0].message.content
                        if not new_content:
                            return JsonResponse({'status': 'error', 'message': 'Failed to generate new content'}, status=500)

                        # Update term with new data and validation
                        term.description = self.extract_description(new_content) or term.description
                        term.risk = self.extract_risk_level(new_content) or term.risk
                        term.compliance = self.extract_compliance_status(new_content) or term.compliance
                        term.save()

                        return JsonResponse({
                            'status': 'success',
                            'term': {
                                'id': term.id,
                                'term': term.term,
                                'description': term.description,
                                'risk': term.risk,
                                'compliance': term.compliance
                            }
                        })

                    except ExtractedData.DoesNotExist:
                        return JsonResponse({'status': 'error', 'message': 'Term not found'}, status=404)
                    except Exception as e:
                        logger.error(f"Error in redo term: {str(e)}")
                        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

                # Handle section edit action with improved validation
                elif action == 'section_edit':
                    section_key = request.POST.get('section_key')
                    content = request.POST.get('content')

                    if not section_key or not content:
                        return JsonResponse({'status': 'error', 'message': 'Missing required fields'}, status=400)

                    summary = request.session.get(f'summary_{contract_id}', {})
                    if not isinstance(summary, dict):
                        summary = {}

                    if section_key not in summary:
                        summary[section_key] = {}

                    if isinstance(summary[section_key], dict):
                        summary[section_key]['content'] = content
                    else:
                        summary[section_key] = {'content': content}

                    request.session[f'summary_{contract_id}'] = summary
                    return JsonResponse({'status': 'success', 'message': 'Section updated successfully'})

                return JsonResponse({'status': 'error', 'message': f'Unknown action: {action}'})

        except Exception as e:
            logger.error(f"Error in post action {action}: {str(e)}")
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


    def extract_contract_details(self, text):
        try:
            logger.info("Starting contract details extraction")
            logger.debug(f"Input text sample: {text[:200]}...")

            # Log API request
            prompt = f"""
            Extract the following contract details:
            - Contract title/name
            - Company names (all parties)
            - Company addresses
            - Contact information (phone, email)
            - Specific party roles

            Format as exact JSON:
            {
                "company_name": "",
                "company_address": "",
                "phone": "",
                "email": "",
                "role": ""
            }

            Contract Text:
            <contract_text>{text[:2000]}</contract_text>
            """

            logger.info("Making OpenAI API call")
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:2000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            # Log response
            logger.info("Received OpenAI response")
            logger.debug(f"Raw response: {response.choices[0].message.content}")

            # Parse response 
            content = response.choices[0].message.content

            # Attempt to parse as JSON
            try:
                details = json.loads(content)
                logger.info("Successfully parsed JSON response")
            except json.JSONDecodeError:
                logger.warning("Failed to parse JSON, falling back to regex")
                # Fallback to regex parsing
                details = {
                    'company_name': re.search(r'"company_name":\s*"([^"]+)"', content),
                    'company_address': re.search(r'"company_address":\s*"([^"]+)"', content),
                    'phone': re.search(r'"phone":\s*"([^"]+)"', content),
                    'email': re.search(r'"email":\s*"([^"]+)"', content)
                }
                details = {k: v.group(1) if v else "Not found in contract" for k, v in details.items()}

            logger.info(f"Extracted details: {details}")
            return details

        except Exception as e:
            logger.error(f"Error extracting contract details: {str(e)}", exc_info=True)
            return {
                'company_name': "Error extracting company name",
                'company_address': "Error extracting address",
                'phone': "Error extracting phone",
                'email': "Error extracting email"
            }
        
        

    def parse_contract_details(self, content):
        details = {
            'title': '',
            'contract_type': '',
            'parties': '',
            'value': '',
            'duration': ''
        }
    
        lines = content.split('\n')
        current_field = None
    
        for line in lines:
            line = line.strip()
            if ':' in line:
                key, value = line.split(':', 1)
                key = key.lower().strip()
                value = value.strip()

                if 'title' in key:
                    details['title'] = value
                elif 'type' in key:
                    details['contract_type'] = value
                elif 'parties' in key:
                    details['parties'] = value
                elif 'value' in key:
                    details['value'] = value
                elif 'duration' in key:
                    details['duration'] = value
                
        return details  

    
    def organize_terms_by_category(self, extracted_items):
        """Organize extracted terms into categories"""
        categories = {
            'Document Identification': [],
            'Commercial Details': [],
            'Duration Renewals': [],
            'Supplier Compliance': [],
            'Risk Liability': [],
            'Operational Technical': [],
            'Special Considerations': []
        }
    
        category_mapping = {
            'document_identification': 'Document Identification',
            'commercial_details': 'Commercial Details',
            'duration_renewals': 'Duration Renewals',
            'supplier_compliance': 'Supplier Compliance',
            'risk_liability': 'Risk Liability',
            'operational_technical': 'Operational Technical',
            'special_considerations': 'Special Considerations'
        }

        for item in extracted_items:
            logger.debug(f"Processing item: {item}")
            if isinstance(item, dict):
                category = item.get('category', '').lower().replace(' ', '_')
                if category in category_mapping:
                    display_category = category_mapping[category]
                    categories[display_category].append(item)
                    logger.debug(f"Added item to category {display_category}")
    
        return categories
        
       
    def extract_partner_info(self, text):
        """Extract partner information from contract text"""
        try:
            prompt = f"""
            Extract the following partner information from the contract:
            - Company Name
            - Company Address
            - Phone Number
            - Email Address

            Format the response exactly as:
            Company: [name]
            Address: [full address]
            Phone: [phone number]
            Email: [email]

            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \ in your responses.
            Use clean, plain text only.

            Contract Text:
            <contract_text>{text[:2000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:2000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            content = response.choices[0].message.content

            # Clean the response text
            content = self.clean_text(content)

            # Parse response using regex
            partner_info = {
                'company_name': re.search(r'Company:\s*(.+?)(?:\n|$)', content),
                'address': re.search(r'Address:\s*(.+?)(?:\n|$)', content),
                'phone': re.search(r'Phone:\s*(.+?)(?:\n|$)', content),
                'email': re.search(r'Email:\s*(.+?)(?:\n|$)', content)
            }

            # Clean up extracted data
            partner_info = {
                k: self.clean_text(v.group(1).strip()) if v else 'Not specified'
                for k, v in partner_info.items()
            }

            return partner_info

        except Exception as e:
            logger.error(f"Error extracting partner info: {str(e)}")
            return {
                'company_name': 'Not specified',
                'address': 'Not specified',
                'phone': 'Not specified',
                'email': 'Not specified'
            }
       
        
    def handle_section_redo(self, request, contract):
        """Handle section redo without comments."""
        try:
            section_key = request.POST.get('section_key')

            if not section_key:
                raise ValueError("Section key is required")

            # Fetch original contract content and create a prompt
            combined_text = self.combine_inputs(contract)
            prompt = self.get_section_prompt(section_key, combined_text)

            # Call OpenAI API to regenerate the section
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=1000,
                temperature=0.2
            )

            # Access content correctly in new API format
            new_content = response.choices[0].message.content

            # Update the session with regenerated content
            summary = request.session.get(f'summary_{contract.id}', {})
            summary_sections = self.format_contract_summary(summary)

            if summary_sections and section_key in summary_sections:
                summary_sections[section_key]['content'] = new_content
                request.session[f'summary_{contract.id}'] = summary_sections

            return JsonResponse({
                'status': 'success',
                'content': new_content
            })

        except Exception as e:
            logger.error(f"Error in section redo: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': f"Error regenerating section: {str(e)}"
            })
        
         

    def handle_section_save(self, request, contract):
        """Handle saving edited section content."""
        try:
            section_key = request.POST.get('section_key')
            new_content = request.POST.get('content')

            if not section_key or not new_content:
                raise ValueError("Section key and content are required")

            # Fetch and update the session data
            summary = request.session.get(f'summary_{contract.id}', {})
            summary_sections = self.format_contract_summary(summary)

            if summary_sections and section_key in summary_sections:
                summary_sections[section_key]['content'] = new_content
                request.session[f'summary_{contract.id}'] = summary_sections

            return JsonResponse({
                'status': 'success',
                'message': 'Section saved successfully'
            })

        except Exception as e:
            logger.error(f"Error saving section: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': f"Error saving section: {str(e)}"
            })



    def get_section_prompt(self, section_key, text):
        """Get section-specific prompt for regeneration"""
        prompts = {
            'executive_summary': "Generate a comprehensive executive summary of the contract, focusing on key points and main objectives.",
            'key_clauses': "Identify and analyze the key clauses and terms in the contract, highlighting their significance.",
            'financial_obligations': "Extract and analyze all financial terms, obligations, and conditions from the contract.",
            'risk_factors': "Identify and assess potential risks and liabilities in the contract.",
            'compliance_requirements': "Analyze compliance requirements and regulatory obligations in the contract.",
            'important_deadlines': "Extract and list all critical dates and deadlines mentioned in the contract.",
            'recommendations': "Provide strategic recommendations based on the contract analysis."
        }
    
        base_prompt = prompts.get(section_key, "Analyze this section of the contract.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only.")
        return f"{base_prompt}\n\nContract Text:\n <contract_text>{text[:6000]}</contract_text>"
            


    def store_section_feedback(self, contract, section_key, comment, new_content):
        """Store section-specific feedback for learning"""
        try:
            ContractLearningFeedback.objects.create(
                contract=contract,
                feedback=f"Section Redo ({section_key}): {comment}",
                original_content=requests.request.session.get(f'summary_{contract.id}', ''),
                regenerated_content=new_content,
                successful=True
            )
        except Exception as e:
            logger.error(f"Error storing section feedback: {str(e)}")
        
        


    def update_ui_suggestions(self, contract):
        """Update UI suggestions based on feedback and learning."""
        # Get similar contracts' feedback
        similar_contracts = AnonymizedContractMetadata.objects.filter(
            contract_type=contract.anonymized_metadata.contract_type
        ).order_by('-created_at')[:10]
        
        # Analyze feedback patterns
        feedback_patterns = ContractLearningFeedback.objects.filter(
            contract__anonymized_metadata__in=similar_contracts
        ).values('improvement_areas').annotate(count=Count('id'))
        
        # Store suggestions in cache for UI
        cache.set(
            f'ui_suggestions_{contract.id}',
            {
                'common_issues': feedback_patterns,
                'recommended_actions': self.generate_recommendations(feedback_patterns)
            },
            timeout=3600
        )


    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    
    
    def generate_initial_summary(self, text):
        try:
            prompt = f"""
            Analyze this contract and provide a detailed analysis with sections:

            1. EXECUTIVE SUMMARY:
            [Contract purpose, key parties, main objectives]

            2. KEY CLAUSES AND TERMS:
            [Core obligations, critical terms]

            3. FINANCIAL OBLIGATIONS:
            [Payment terms, pricing, commitments]

            4. RISK FACTORS:
            [High-risk elements, liabilities]

            5. COMPLIANCE REQUIREMENTS:
            [Regulatory obligations, certifications]

            6. IMPORTANT DEADLINES:
            [Contract dates, milestones]

            7. RECOMMENDATIONS:
            [Strategic suggestions, improvements]

            Contract Text:
            <contract_text>{text[:6000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:8000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            # Store summary in both session and database
            summary_content = response.choices[0].message.content

            # Parse and store sections
            sections = {
                'executive_summary': '',
                'key_clauses': '',
                'financial_obligations': '',
                'risk_factors': '',
                'compliance_requirements': '',
                'important_deadlines': '',
                'recommendations': ''
            }

            current_section = None
            content = []

            for line in summary_content.split('\n'):
                if '1. EXECUTIVE SUMMARY:' in line:
                    current_section = 'executive_summary'
                elif '2. KEY CLAUSES AND TERMS:' in line:
                    if current_section:
                        sections[current_section] = '\n'.join(content)
                    current_section = 'key_clauses'
                    content = []
                elif '3. FINANCIAL OBLIGATIONS:' in line:
                    if current_section:
                        sections[current_section] = '\n'.join(content)
                    current_section = 'financial_obligations'
                    content = []
                elif '4. RISK FACTORS:' in line:
                    if current_section:
                        sections[current_section] = '\n'.join(content)
                    current_section = 'risk_factors'
                    content = []
                elif '5. COMPLIANCE REQUIREMENTS:' in line:
                    if current_section:
                        sections[current_section] = '\n'.join(content)
                    current_section = 'compliance_requirements'
                    content = []
                elif '6. IMPORTANT DEADLINES:' in line:
                    if current_section:
                        sections[current_section] = '\n'.join(content)
                    current_section = 'important_deadlines'
                    content = []
                elif '7. RECOMMENDATIONS:' in line:
                    if current_section:
                        sections[current_section] = '\n'.join(content)
                    current_section = 'recommendations'
                    content = []
                elif current_section:
                    content.append(line.strip())

            if current_section and content:
                sections[current_section] = '\n'.join(content)

            return sections

        except Exception as e:
            logger.error(f"Error in generate_initial_summary: {str(e)}")
            raise
        
    
    
    def preprocess_text(self, text):
        """Clean and preprocess contract text"""
        try:
            # Remove special characters and normalize whitespace
            text = text.replace('\\n', '\n').replace('\\t', ' ').replace('\\"', '"')

            # Remove multiple spaces and newlines
            text = ' '.join(text.split())

            # Remove any other problematic characters
            text = text.replace('\u2019', "'").replace('\u201d', '"').replace('\u201c', '"')

            # Split into paragraphs for better readability
            paragraphs = text.split('.')
            cleaned_paragraphs = [p.strip() for p in paragraphs if p.strip()]
            text = '. '.join(cleaned_paragraphs)

            return text

        except Exception as e:
            logger.error(f"Error preprocessing text: {str(e)}")
            raise Exception("Error preprocessing contract text")    


    def get_risk_analysis(self, extracted_items):
        """Enhanced risk analysis while maintaining existing structure"""
        risk_levels = {
            'high': [],
            'medium': [],
            'low': []
        }
        
        for item in extracted_items:
            try:
                # Access dictionary items using dict notation instead of attributes
                risk = item.get('risk', 'low').lower()
                risk_levels[risk].append({
                    'term': item.get('term', 'Unknown Term'),
                    'description': item.get('description', 'No description available'),
                    'mitigation_suggestions': self.generate_risk_mitigation(item)
                })
            except Exception as e:
                logger.error(f"Error processing risk item: {str(e)}")
        
        return risk_levels
    

    def get_compliance_status(self, extracted_items):
        """Enhanced compliance checking"""
        compliance_data = {
            'compliant': [],
            'non_compliant': [],
            'warnings': []
        }
        
        for item in extracted_items:
            try:
                # Access dictionary items using dict notation
                status = item.get('compliance', 'compliant').lower()
                if status not in compliance_data:
                    status = 'warnings'
                    
                compliance_data[status].append({
                    'term': item.get('term', 'Unknown Term'),
                    'details': item.get('description', 'No description available'),
                    'recommendations': self.generate_compliance_recommendations(item)
                })
            except Exception as e:
                logger.error(f"Error processing compliance item: {str(e)}")
        
        return compliance_data
    

    def get_relevant_glossary_terms(self, extracted_items):
        """Get relevant glossary terms while maintaining existing structure"""
        terms = {}
        for item in extracted_items:
            try:
                # Access dictionary items using dict notation
                description = item.get('description', '')
                key_terms = self.identify_key_terms(description)
                for term in key_terms:
                    if term not in terms:
                        terms[term] = self.get_term_definition(term)
            except Exception as e:
                logger.error(f"Error processing glossary terms: {str(e)}")
        return terms
    
    
    def generate_risk_mitigation(self, item):
        """Generate risk mitigation suggestions"""
        try:
            prompt = f"""
            Generate risk mitigation suggestions for:
            Term: {item.get('term', 'Unknown Term')}
            Description: {item.get('description', 'No description available')}
            Risk Level: {item.get('risk', 'low')}
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract risk analysis expert. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=150
            )

            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Error generating risk mitigation: {str(e)}")
            return "Risk mitigation suggestions not available."
    

    def generate_compliance_recommendations(self, item):
        """Generate compliance recommendations"""
        try:
            prompt = f"""
            Generate compliance recommendations for:
            Term: {item.get('term', 'Unknown Term')}
            Status: {item.get('compliance', 'unknown')}
            Details: {item.get('description', 'No description available')}
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a compliance expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=150
            )

            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Error generating compliance recommendations: {str(e)}")
            return "Compliance recommendations not available."
        
        

    def handle_regeneration(self, request, contract, feedback):
        """Handle regeneration with feedback and learning"""
        try:
            original_text = self.combine_inputs(contract)

            # Create an enhanced prompt based on feedback
            prompt = f"""
            Based on the feedback: <feedback>{feedback}</feedback>

            Provide an enhanced analysis focusing on the requested aspects. Maintain the following structure:

            1. TARGETED ANALYSIS (Based on Feedback)
            - Address specific points from the feedback
            - Provide deeper analysis of requested areas

            2. ENHANCED EXTRACTION
            - Mark key clauses with **CLAUSE START** and **CLAUSE END**
            - Highlight financial terms with **FINANCIAL**
            - Flag risks with **HIGH RISK**, **MEDIUM RISK**, or **LOW RISK**
            - Mark compliance status with **COMPLIANT** or **NON-COMPLIANT**
            - Note critical items with **CRITICAL**

            3. DETAILED RECOMMENDATIONS
            - Provide specific suggestions for improvement
            - Note areas needing attention
            - Suggest negotiation points

            Analyze this contract content:
            <contract_text>{original_text[:8000]}</contract_text>
            """
        
            # Get enhanced analysis
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are an adaptive contract analysis system that learns from user feedback to provide more focused and detailed analysis.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )

            new_summary = response['choices'][0]['message']['content']

            # Store the new summary
            request.session[f'summary_{contract.id}'] = new_summary
            cache.set(f'contract_summary_{contract.id}', new_summary, timeout=3600)

            # Store feedback for learning (you'd implement this based on your learning system)
            self.store_feedback_for_learning(contract, feedback, new_summary)

            return JsonResponse({
                'status': 'success',
                'message': 'Analysis regenerated successfully',
                'summary': new_summary
            })

        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': f'Error regenerating analysis: {str(e)}'
            })


    def handle_summary_save(self, request, contract, new_summary):
        """Handle saving edited summary"""
        try:
            # Store in both session and cache for persistence
            request.session[f'summary_{contract.id}'] = new_summary
            cache.set(f'contract_summary_{contract.id}', new_summary, timeout=3600)
            
            return JsonResponse({
                'status': 'success',
                'message': 'Summary saved successfully'
            })
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': f'Error saving summary: {str(e)}'
            })

    def extract_description(self, content):
        """Extract clean description from term content."""
        try:
            desc_match = re.search(r'DESCRIPTION:\s*(.+?)(?=RISK:|COMPLIANCE:|$)', content, re.DOTALL)
            if desc_match:
                description = desc_match.group(1).strip()
                if description:
                    return description

            # Fallback description if no match found
            return "Analysis of contract terms and conditions"
        except Exception as e:
            logger.error(f"Error extracting description: {str(e)}")
            return "Description not available"


    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
        
        

    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return "\n".join(text_content)
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
        
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return "\n".join([paragraph.text for paragraph in doc.paragraphs])
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")
        
        
    def extract_and_assess(self, text, contract_id):
        """Extracts terms, clauses, deliverables and generates initial summary with detailed assessment."""
        try:
            with transaction.atomic():
                contract = Contract.objects.get(id=contract_id)

                # Initialize analytics tracking to track API usage
                start_time = timezone.now()
                total_tokens = 0
                total_requests = 0


                
                # 1. Create enhanced prompt that considers all input sources
                summary_prompt = f"""
                Analyze this contract including all provided information sources:
                - Main contract document
                - Additional text messages (if provided)
                - Voice message transcripts (if provided)

                Provide a comprehensive analysis with the following sections:

                1. EXECUTIVE SUMMARY:
                - Overview of the contract's purpose and scope
                - Key parties and their roles 
                - Critical objectives and goals
                - Consider context from all input sources

                2. KEY DELIVERABLES:
                - List and describe all specific deliverables
                - Timeline and milestones
                - Acceptance criteria and standards
                - Dependencies and prerequisites
                - Quality requirements and metrics
                - Include any clarifications from messages

                3. FINANCIAL OBLIGATIONS:
                - Payment terms and schedules
                - Pricing structures
                - Financial commitments
                - Budget considerations
                - Additional financial context from messages

                4. RISK FACTORS:
                - High-risk elements
                - Potential liabilities
                - Risk mitigation strategies
                - Areas requiring attention
                - Consider risks mentioned in messages

                5. COMPLIANCE REQUIREMENTS:
                - Regulatory obligations
                - Required certifications
                - Compliance monitoring needs
                - Reporting requirements
                - Additional compliance context

                6. IMPORTANT DEADLINES:
                - Contract start and end dates
                - Key milestone dates
                - Review/renewal periods
                - Notice requirements
                - Timeline clarifications from messages

                7. RECOMMENDATIONS:
                - Strategic suggestions
                - Implementation guidance
                - Process improvements
                - Consider all context provided

                Analyze all this content:
                {text[:8000]}
                """

                summary_response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a contract analysis expert providing comprehensive analysis. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                        {"role": "user", "content": summary_prompt}
                    ],
                    max_tokens=500,
                    temperature=0.3
                )
            
                total_tokens += summary_response.usage.total_tokens
                total_requests += 1

                summary_content = summary_response.choices[0].message.content

                # 2. Key Deliverables Extraction
                deliverables_prompt = f"""
                Extract all key deliverables from this contract with specific details:

                For each deliverable provide:
                1. Title
                2. Detailed description
                3. Due date or timeline (if specified)
                4. Dependencies and prerequisites
                5. Acceptance criteria
                6. Quality metrics
                7. Responsible parties
                8. Status indicators

                Format each deliverable as:
                DELIVERABLE:
                Title: [title]
                Description: [description]
                Timeline: [timeline]
                Dependencies: [dependencies]
                Acceptance: [criteria]
                Quality: [metrics]
                Responsibility: [parties]
                Status: [current status]

                Contract Text:
                <contract_text>{text[:4000]}</contract_text>
                """

                deliverables_response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a contract analysis expert focusing on deliverable extraction. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                        {"role": "user", "content": deliverables_prompt}
                    ],
                    max_tokens=500,
                    temperature=0.3
                )
            
                total_tokens += deliverables_response.usage.total_tokens
                total_requests += 1

                deliverables_content = deliverables_response.choices[0].message.content
                deliverables_data = self.process_deliverables_response(deliverables_content)

                # 3. Standard and Advanced Clauses Extraction
                clauses_prompt = f"""
                Extract and analyze clauses from this contract:

                STANDARD CLAUSES (identify):
                - Payment term clauses
                - Start date and end date clauses
                - Key deliverables clauses
                - Contractual parties clauses

                ADVANCED CLAUSES (identify):
                - Minimum commitment clauses
                - Volume discounts clauses
                - Governing law clauses

                For each clause provide:
                1. Title
                2. Content
                3. Specific terms
                4. Key deliverables if any

                Contract Text:
                <contract_text>{text[:8000]}</contract_text>
                """

                clauses_response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a contract analysis expert. Provide specific, evidence-based analysis from the contract text. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                        {"role": "user", "content": clauses_prompt}
                    ],
                    max_tokens=500,
                    temperature=0.3
                )
            
                total_tokens += clauses_response.usage.total_tokens
                total_requests += 1

                clauses_content = clauses_response.choices[0].message.content
                clauses_data = self.process_clauses_response(clauses_content)

                # 4. Clear existing data
                ExtractedData.objects.filter(contract=contract).delete()
                ContractClause.objects.filter(contract=contract).delete()

                # 5. Process categories and terms
                categories = {
                    'document_identification': {
                        "terms": [
                            "Contract Type",
                            "Document References",
                            "Contract Number",
                            "Agreement Date",
                            "Version Number"
                        ]
                    },
                    'commercial_details': {
                        "terms": [
                            "Product/Service Description",
                            "Spend and Total Contract Value",
                            "Pricing Details",
                            "Minimum Volume Commitments",
                            "Cost Breakdown",
                            "Penalties and Incentives",
                            "Price Escalation/De-escalation",
                            "Payment Terms",
                            "Currency",
                            "Budget Allocation"
                        ]
                    },
                    'duration_renewals': {
                        "terms": [
                            "Contract Period",
                            "Start Date",
                            "End Date",
                            "Renewal Conditions",
                            "Termination Clauses",
                            "Notice Period",
                            "Early Termination Rights",
                            "Auto-renewal Terms"
                        ]
                    },
                    'supplier_compliance': {
                        "terms": [
                            "Supplier Obligations",
                            "Certifications Required",
                            "Regulatory Compliance",
                            "Data Protection Clauses",
                            "Audit Rights",
                            "Sustainability Requirements",
                            "Performance Standards",
                            "Quality Requirements",
                            "Reporting Obligations",
                            "Security Requirements"
                        ]
                    },
                    'risk_liability': {
                        "terms": [
                            "Risk Mitigation Measures",
                            "Liability Limits",
                            "Liquidated Damages",
                            "Insurance Requirements",
                            "Indemnification Clauses",
                            "Force Majeure",
                            "Warranty Terms",
                            "Intellectual Property Rights",
                            "Confidentiality Obligations"
                        ]
                    },
                    'operational_technical': {
                        "terms": [
                            "INCOTERMS",
                            "Volume Flexibility",
                            "Quality Determination",
                            "Forecasting Clauses",
                            "Safety Stock Requirements",
                            "Delivery Terms",
                            "Service Levels",
                            "Technical Specifications",
                            "Change Management Process",
                            "Implementation Timeline"
                        ]
                    },
                    'special_considerations': {
                        "terms": [
                            "Indexed Pricing",
                            "Most Favoured Nations Clause",
                            "Meet or Release Clause",
                            "Free Trials/Options",
                            "Disaster Recovery Plan",
                            "Innovation Requirements",
                            "Continuous Improvement",
                            "Knowledge Transfer",
                            "Exit Management",
                            "Transition Support"
                        ]
                    }
                }
                
                # Clear existing extracted data
                ExtractedData.objects.filter(contract=contract).delete()
                
                # 6. Create extracted terms records
                analytics_tracking = {
                    'risk_counts': {'HIGH': 0, 'MEDIUM': 0, 'LOW': 0},
                    'compliance_counts': {'COMPLIANT': 0, 'NON-COMPLIANT': 0},
                    'category_counts': {},
                    'term_frequency': {},
                    'total_terms': 0
                }
                
                # Initialize display categories
                display_categories = {
                    'Document Identification': [],
                    'Commercial Details': [],
                    'Duration Renewals': [],
                    'Supplier Compliance': [],
                    'Risk Liability': [],
                    'Operational Technical': [],
                    'Special Considerations': []
                }


                # Category mapping
                category_mapping = {
                    'document_identification': 'Document Identification',
                    'commercial_details': 'Commercial Details',
                    'duration_renewals': 'Duration Renewals',
                    'supplier_compliance': 'Supplier Compliance',
                    'risk_liability': 'Risk Liability',
                    'operational_technical': 'Operational Technical',
                    'special_considerations': 'Special Considerations'
                }

                # Clear existing extracted data
                ExtractedData.objects.filter(contract=contract).delete()

                # Initialize a list to store responses
                term_responses = []

                # Process each category and its terms
                for db_category, config in categories.items():
                    analytics_tracking['category_counts'][db_category] = 0
                    display_category = category_mapping[db_category]

                    for term_name in config['terms']:
                        # Enhanced term analysis prompt
                        term_prompt = f"""
                        Analyze this specific term in the contract:
                        Category: <category>{display_category}</category>
                        Term: <term>{term_name}</term>

                        IMPORTANT GUIDELINES:
                        1. Describe SPECIFIC contract provisions and requirements
                        2. Quote or reference actual contract language when relevant
                        3. Focus on concrete obligations, deadlines, and conditions
                        4. Detail any specific requirements, limits, or standards

                        Provide analysis in this EXACT format:

                        DESCRIPTION: [2-3 specific sentences describing this term's provisions and requirements from the contract]
                        - First provide the exact information from the contract (concise, verified, facts, crisp, clear, specific) and then add new line and provide your analysis using 2-3 specific sentences. 
                        - Please ensure the DESCRIPTION section always provides concrete details about how this term appears in the contract.
                        
                        RISK ASSESSMENT CRITERIA:
                        - HIGH RISK: Major financial/legal impact, strict requirements, significant liability
                        - MEDIUM RISK: Notable business impact, standard industry requirements
                        - LOW RISK: Minor impact, flexible terms, routine provisions

                        COMPLIANCE FACTORS:
                        - COMPLIANT: Clear terms, meets legal requirements, standard practices
                        - NON-COMPLIANT: Missing requirements, unclear terms, potential legal issues

                        Provide analysis in this exact format:
                        DESCRIPTION: [2-3 specific sentences about contract terms]
                        RISK: [HIGH/MEDIUM/LOW] - [Justify specific impact]
                        COMPLIANCE: [COMPLIANT/NON-COMPLIANT] - [Explain requirements status]

                        Contract Text:
                        <contract_text>{text[:8000]}</contract_text>
                        """

                        response = client.chat.completions.create(
                            model="gpt-4o-mini",
                            messages=[
                                {
                                    "role": "system", 
                                    "content": "You are a legal expert specializing in contract analysis. Provide specific, facts and evidence-based analysis from the provided contract text. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only. avoid using markdown."
                                },
                                {"role": "user", "content": term_prompt}
                            ],
                            max_tokens=500,
                            temperature=0.3
                        )

                        # Extract and process content
                        content = response.choices[0].message.content

                        # Make sure we extract a proper description
                        description = self.extract_description(content)
                        if not description.strip():
                            description = f"Details and analysis for {term_name}"

                        # Enhanced risk assessment
                        text_for_analysis = f"{description}\n{content}".lower()
                        high_risk_terms = ['terminate', 'penalty', 'liability', 'damages', 'breach', 'indemnify', 'confidential']
                        medium_risk_terms = ['modify', 'warranty', 'insurance', 'notice', 'may', 'should']

                        risk = 'HIGH' if any(term in text_for_analysis for term in high_risk_terms) else \
                               'MEDIUM' if any(term in text_for_analysis for term in medium_risk_terms) else 'LOW'

                        # Enhanced compliance assessment
                        non_compliant_indicators = [
                            'must', 'shall', 'required', 'mandatory', 'breach',
                            'regulation', 'law', 'statute', 'compliance'
                        ]
                        compliance_score = sum(1 for term in non_compliant_indicators if term in text_for_analysis)
                        compliance = 'NON-COMPLIANT' if compliance_score >= 2 else 'COMPLIANT'

                        description = self.extract_description(content)
                        logger.info(f"Extracted description for {term_name}: {description[:100]}...")

                        # Create database record with proper description
                        extracted_item = ExtractedData.objects.create(
                            contract=contract,
                            term=term_name,
                            description=description,  # Make sure description is set and not empty
                            risk=risk,
                            compliance=compliance,
                            category=db_category,
                            annotations=json.dumps({
                                'analysis_date': timezone.now().isoformat(),
                                'confidence_score': 0.8,
                                'source': 'ai_extraction',
                                'analysis_metadata': {
                                    'risk_justification': self.extract_risk_justification(content),
                                    'compliance_justification': self.extract_compliance_justification(content)
                                }
                            })
                        )



                        # Update analytics tracking
                        analytics_tracking['risk_counts'][risk] += 1
                        analytics_tracking['compliance_counts'][compliance] += 1
                        analytics_tracking['category_counts'][db_category] += 1
                        analytics_tracking['term_frequency'][term_name] = \
                            analytics_tracking['term_frequency'].get(term_name, 0) + 1
                        analytics_tracking['total_terms'] += 1

                # 7. Create clause records
                for clause_type in ['standard', 'advanced']:
                    for clause_data in clauses_data.get(clause_type, []):
                        ContractClause.objects.create(
                            contract=contract,
                            clause_type=clause_type,
                            title=clause_data.get('title', ''),
                            content=clause_data.get('content', ''),
                            payment_term=clause_data.get('payment_term'),
                            start_date=clause_data.get('start_date'),
                            end_date=clause_data.get('end_date'),
                            contractual_parties=clause_data.get('contractual_parties'),
                            key_deliverables=clause_data.get('key_deliverables', {}),
                            minimum_commitment=clause_data.get('minimum_commitment'),
                            volume_discounts=clause_data.get('volume_discounts'),
                            governing_law=clause_data.get('governing_law')
                        )

                # 8. Create deliverable records
                for deliverable in deliverables_data:
                    ContractClause.objects.create(
                        contract=contract,
                        clause_type='standard',
                        title=deliverable.get('title', ''),
                        content=deliverable.get('description', ''),
                        key_deliverables={
                            'items': [{
                                'id': str(uuid.uuid4()),
                                'title': deliverable.get('title', ''),
                                'description': deliverable.get('description', ''),
                                'due_date': deliverable.get('timeline'),
                                'status': 'pending',
                                'dependencies': deliverable.get('dependencies', []),
                                'acceptance_criteria': deliverable.get('acceptance', [])
                            }],
                            'completion_status': 0,
                            'last_updated': timezone.now().isoformat()
                        }
                    )

                # Update analytics tracking during term processing
                for term_response in term_responses:  # Assuming you store responses in a list
                    total_tokens += term_response.usage.total_tokens
                    total_requests += 1

                # Create or update analytics
                analytics, created = ContractAnalytics.objects.get_or_create(
                    contract=contract,
                    defaults={
                        'date': timezone.now().date(),
                        'total_contracts': 1,
                        'completed_contracts': 1,
                        'pending_contracts': 0,
                        'total_tokens': total_tokens,
                        'total_requests': total_requests,
                        'success_rate': 100.0,
                        'risk_distribution': analytics_tracking['risk_counts'],
                        'compliance_distribution': analytics_tracking['compliance_counts'],
                        'term_frequency': analytics_tracking['term_frequency'],
                        'category_distribution': analytics_tracking['category_counts']
                    }
                )

                if not created:
                    analytics.total_tokens += total_tokens
                    analytics.total_requests += total_requests
                    analytics.save()

                # Update file statistics
                file_stats = FileStatistics.objects.get(contract=contract)
                file_stats.extraction_duration = timezone.now() - start_time
                file_stats.model_name = 'gpt-4o-mini'
                file_stats.model_version = 'latest'
                file_stats.total_tokens = total_tokens
                file_stats.total_requests = total_requests
                file_stats.average_response_time = (timezone.now() - start_time).total_seconds() / total_requests
                file_stats.completion_percentage = (analytics_tracking['total_terms'] / len(categories) * 100)
                file_stats.save()

                # 9. Update contract metadata
                contract.status = 'completed'
                contract.processing_metadata = {
                    'last_extraction': timezone.now().isoformat(),
                    'terms_extracted': analytics_tracking['total_terms'],
                    'categories_covered': list(categories.keys()),
                    'analytics_summary': {
                        'risk_distribution': analytics_tracking['risk_counts'],
                        'compliance_rate': (analytics_tracking['compliance_counts']['COMPLIANT'] / 
                                         analytics_tracking['total_terms'] * 100) 
                                         if analytics_tracking['total_terms'] > 0 else 0
                    }
                }
                contract.save()

                # Return processed data
                return {
                    'terms': list(ExtractedData.objects.filter(contract=contract).values()),
                    'categorized_terms': display_categories,
                    'analytics': analytics_tracking,
                    'clauses': clauses_data,
                    'deliverables': deliverables_data,
                    'summary': summary_content
                }

        except Exception as e:
            logger.error(f"Error in extract_and_assess: {str(e)}")
            raise
    
        
    
    def process_deliverables_response(self, response_text):
        """Process AI response into structured deliverable data."""
        try:
            deliverables = []
            current_deliverable = None

            for line in response_text.split('\n'):
                line = line.strip()
                if not line:
                    continue

                if line.startswith('DELIVERABLE:'):
                    if current_deliverable:
                        deliverables.append(current_deliverable)
                    current_deliverable = {}
                elif current_deliverable is not None and ':' in line:
                    key, value = line.split(':', 1)
                    key = key.lower().strip()
                    value = value.strip()
                    current_deliverable[key] = value

            # Add the last deliverable
            if current_deliverable:
                deliverables.append(current_deliverable)

            # Clean and validate deliverables
            cleaned_deliverables = []
            for deliverable in deliverables:
                if 'title' in deliverable and 'description' in deliverable:
                    cleaned_deliverable = {
                        'title': deliverable['title'],
                        'description': deliverable['description'],
                        'timeline': deliverable.get('timeline'),
                        'dependencies': self.parse_list(deliverable.get('dependencies')),
                        'acceptance': self.parse_list(deliverable.get('acceptance')),
                        'quality': self.parse_list(deliverable.get('quality')),
                        'responsibility': deliverable.get('responsibility'),
                        'status': 'pending'
                    }
                    cleaned_deliverables.append(cleaned_deliverable)

            return cleaned_deliverables
        except Exception as e:
            logger.error(f"Error processing deliverables: {str(e)}")
            return []
    
    
    
    def generate_recommended_deliverables(self, text):
        """Generate recommended deliverables when none are explicitly stated"""
        try:
            prompt = """
            Based on the contract context, suggest standard deliverables that should be expected.
            Consider:
            1. The type of contract
            2. Industry standards
            3. Scope of work mentioned
            4. Common requirements for similar contracts

            For each recommended deliverable provide:
            - Title
            - Description
            - Typical timeline
            - Standard acceptance criteria
            - Common dependencies
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert specializing in deliverables definition.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt + "\n\nContract Text:\n" + text[:2000]}
                ],
                max_tokens=1000,
                temperature=0.3
            )

            # Process the response into structured deliverables
            recommended_deliverables = []
            current_deliverable = None

            for line in response.choices[0].message.content.split('\n'):
                line = line.strip()
                if not line:
                    continue

                if line.startswith('Title:'):
                    if current_deliverable:
                        recommended_deliverables.append(current_deliverable)
                    current_deliverable = {
                        'title': line.replace('Title:', '').strip(),
                        'description': '',
                        'timeline': '',
                        'dependencies': [],
                        'acceptance': [],
                        'status': 'pending'
                    }
                elif current_deliverable:
                    if line.startswith('Description:'):
                        current_deliverable['description'] = line.replace('Description:', '').strip()
                    elif line.startswith('Timeline:'):
                        current_deliverable['timeline'] = line.replace('Timeline:', '').strip()
                    elif line.startswith('Dependencies:'):
                        current_deliverable['dependencies'] = [
                            dep.strip() 
                            for dep in line.replace('Dependencies:', '').split(',')
                            if dep.strip()
                        ]
                    elif line.startswith('Acceptance:'):
                        current_deliverable['acceptance'] = [
                            crit.strip() 
                            for crit in line.replace('Acceptance:', '').split(',')
                            if crit.strip()
                        ]

            # Add the last deliverable if exists
            if current_deliverable:
                recommended_deliverables.append(current_deliverable)

            return recommended_deliverables

        except Exception as e:
            logger.error(f"Error generating recommended deliverables: {str(e)}")
            return []
    
        
        
    def extract_key_deliverables(self, text):
        """Extract key deliverables from contract text with improved structure"""
        try:
            prompt = f"""
            Extract all key deliverables and services from this contract.
            Focus on:
            - Specific products/services to be delivered
            - Implementation requirements
            - Service obligations
            - Platform/system deliverables
            - Support and maintenance requirements

            Format as a clear, structured list with:
            - Main deliverable
            - Description
            - Timeline (if specified)
            - Acceptance criteria (if specified)

            Contract Text:
            <contract_text>{text[:4000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert focusing on deliverable extraction.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:14000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            deliverables_content = response.choices[0].message.content

            # Parse and structure the deliverables
            structured_deliverables = []
            current_deliverable = None

            for line in deliverables_content.split('\n'):
                if line.strip():
                    if line.startswith('-') or line.startswith('•'):
                        if current_deliverable:
                            structured_deliverables.append(current_deliverable)
                        current_deliverable = {
                            'description': line.lstrip('- •').strip(),
                            'details': []
                        }
                    elif current_deliverable and line.strip():
                        current_deliverable['details'].append(line.strip())

            if current_deliverable:
                structured_deliverables.append(current_deliverable)

            return structured_deliverables

        except Exception as e:
            logger.error(f"Error extracting deliverables: {str(e)}")
            return []
        
    
    
    def extract_deliverables(self, text, contract_id):
        """Extract key deliverables with enhanced focus"""
        try:
            prompt = f"""
            Extract ALL key deliverables and obligations from this contract.
            Focus specifically on:
            1. Explicit deliverables mentioned
            2. Service/product delivery requirements
            3. Implementation milestones
            4. Required outputs/outcomes
            5. Performance targets

            For each deliverable provide in this EXACT format:
            DELIVERABLE:
            Title: [specific title]
            Description: [detailed description]
            Timeline: [specific dates or timeframes]
            Status: [current status]

            Contract Text:
            <contract_text>{text[:4000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert focusing on detailed deliverable extraction.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:14000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            deliverables_data = []
            current_deliverable = None

            # Process the response
            for line in response.choices[0].message.content.split('\n'):
                line = line.strip()
                if line.startswith('DELIVERABLE:'):
                    if current_deliverable:
                        deliverables_data.append(current_deliverable)
                    current_deliverable = {
                        'title': '',
                        'description': '',
                        'timeline': '',
                        'status': 'pending'
                    }
                elif current_deliverable and ':' in line:
                    key, value = line.split(':', 1)
                    key = key.lower().strip()
                    if key in current_deliverable:
                        current_deliverable[key] = value.strip()

            # Add the last deliverable
            if current_deliverable:
                deliverables_data.append(current_deliverable)

            # If no explicit deliverables found, generate inferred deliverables
            if not deliverables_data:
                deliverables_data = self.generate_recommended_deliverables(text)

            # Save deliverables to database
            for deliverable in deliverables_data:
                ContractClause.objects.create(
                    contract_id=contract_id,
                    clause_type='standard',
                    title=deliverable['title'],
                    content=deliverable['description'],
                    key_deliverables={
                        'items': [deliverable],
                        'status': 'pending'
                    }
                )

            return deliverables_data

        except Exception as e:
            logger.error(f"Error extracting deliverables: {str(e)}")
            return []
    


    def save_deliverables(self, contract, summary):
        """Save or update contract deliverables"""
        try:
            # Clear existing deliverables for this contract
            ContractDeliverable.objects.filter(contract=contract).delete()

            # Create new deliverables record
            ContractDeliverable.objects.create(
                contract=contract,
                title=f"Key Deliverables - {contract.title}",
                description=summary
            )
        except Exception as e:
            logger.error(f"Error saving deliverables: {str(e)}")

    
    
    
    def extract_clauses(self, text, contract_id):
        """Extract standard and advanced clauses based on specific structure"""
        try:
            contract = Contract.objects.get(id=contract_id)

            # Clear existing clauses
            ContractClause.objects.filter(contract=contract).delete()

            # Extract standard clauses
            standard_prompt = f"""
            Extract the following STANDARD clauses from the contract text:
            1. Payment term
            2. Start date
            3. End date
            4. Key deliverables
            5. Contractual parties

            For each clause, provide:
            - Title: [exact title matching the type]
            - Content: [relevant content]
            - Specific dates or terms if applicable

            Contract Text:
            <contract_text>{text[:5000]}</contract_text>
            """

            # Extract advanced (paywall) clauses
            advanced_prompt = f"""
            Extract the following ADVANCED (paywall) clauses from the contract text:
            1. Minimum commitment
            2. Volume discounts
            3. Governing law

            For each clause, provide:
            - Title: [exact title matching the type]
            - Content: [relevant content]
            - Specific terms and conditions

            Contract Text:
            <contract_text>{text[:5000]}</contract_text>
            """

            # Get standard clauses
            standard_response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert focusing on standard clauses.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": standard_prompt.format(text=text[:7000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            # Get advanced clauses
            advanced_response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert focusing on advanced clauses.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": advanced_prompt.format(text=text[7000:14000])}
                ],
                max_tokens=1000,
                temperature=0.3
            )

            # Process standard clauses
            standard_clauses = self.process_standard_clauses(standard_response.choices[0].message.content)
            for clause in standard_clauses:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='standard',
                    title=clause['title'],
                    content=clause['content'],
                    payment_term=clause.get('payment_term'),
                    start_date=clause.get('start_date'),
                    end_date=clause.get('end_date'),
                    key_deliverables=clause.get('key_deliverables'),
                    contractual_parties=clause.get('contractual_parties')
                )

            # Process advanced clauses
            advanced_clauses = self.process_advanced_clauses(advanced_response.choices[0].message.content)
            for clause in advanced_clauses:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='advanced',
                    title=clause['title'],
                    content=clause['content'],
                    minimum_commitment=clause.get('minimum_commitment'),
                    volume_discounts=clause.get('volume_discounts'),
                    governing_law=clause.get('governing_law')
                )

            return {
                'standard': standard_clauses,
                'advanced': advanced_clauses
            }

        except Exception as e:
            logger.error(f"Error extracting clauses: {str(e)}")
            return {'standard': [], 'advanced': []}
    

    def process_standard_clauses(content):
        """Process standard clauses from API response, keeping only title and content."""
        clauses = []
        current_clause = None
    
        for line in content.split('\n'):
            line = line.strip()
            if not line:
                continue
            
            if line.startswith('Title:'):
                if current_clause:
                    clauses.append(current_clause)
                current_clause = {
                    'title': line.replace('Title:', '').strip(),
                    'content': ''
                }
            elif current_clause and line.startswith('Content:'):
                current_clause['content'] = line.replace('Content:', '').strip()
    
        if current_clause:
            clauses.append(current_clause)

        return clauses
    

    def process_advanced_clauses(self, content):
        """Process advanced (paywall) clauses from API response"""
        clauses = []
        current_clause = None

        for line in content.split('\n'):
            line = line.strip()
            if not line:
                continue

            if line.startswith('Title:'):
                if current_clause:
                    clauses.append(current_clause)
                current_clause = {
                    'title': line.replace('Title:', '').strip(),
                    'content': '',
                    'minimum_commitment': None,
                    'volume_discounts': None,
                    'governing_law': None
                }
            elif current_clause and line.startswith('Content:'):
                current_clause['content'] = line.replace('Content:', '').strip()

                # Extract specific fields based on clause title
                title_lower = current_clause['title'].lower()
                if 'minimum commitment' in title_lower:
                    current_clause['minimum_commitment'] = current_clause['content']
                elif 'volume discount' in title_lower:
                    current_clause['volume_discounts'] = current_clause['content']
                elif 'governing law' in title_lower:
                    current_clause['governing_law'] = current_clause['content']

        if current_clause:
            clauses.append(current_clause)
    
        return clauses



    def generate_clause_data(self, text):
        """Generate structured clause data from contract text"""
        prompt = f"""
        Extract and analyze the following types of clauses from this contract:

        STANDARD CLAUSES:
        - Payment Terms (including payment schedules and conditions)
        - Delivery Terms (timelines and conditions)
        - Service Level Agreements (SLAs)
        - Key Deliverables (specific milestones and objectives)
        - Term and Duration

        ADVANCED CLAUSES:
        - Minimum Commitment Requirements
        - Volume Discounts
        - Governing Law Provisions
        - Liability and Indemnification
        - Termination Rights

        For each clause, provide:
        1. Title
        2. Brief content summary
        3. Specific terms and conditions
        4. Any key dates or deadlines

        Contract Text:
        <contract_text>{text[:5000]}</contract_text>
        """

        try:
            response = self.client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert specializing in clause extraction.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:14000])}
                ],
                max_tokens=500,
                temperature=0.3
            )
    
            content = response.choices[0].message.content
            return self.parse_clause_content(content)
        except Exception as e:
            logger.error(f"Error generating clause data: {str(e)}")
            return {"standard": [], "advanced": []}
    
    

    def parse_clause_content(self, content):
        """Parse the clause content into structured data"""
        clauses = {
            "standard": [],
            "advanced": []
        }
    
        current_section = None
        current_clause = None
    
        for line in content.split('\n'):
            line = line.strip()
            if not line:
                continue

            if "STANDARD CLAUSES:" in line:
                current_section = "standard"
                continue
            elif "ADVANCED CLAUSES:" in line:
                current_section = "advanced"
                continue

            if line.startswith('Title:'):
                if current_clause:
                    if current_section:
                        clauses[current_section].append(current_clause)
                current_clause = {
                    'title': line.replace('Title:', '').strip(),
                    'content': '',
                    'key_deliverables': [],
                    'payment_terms': '',
                    'dates': {},
                    'minimum_commitment': '',
                    'volume_discounts': '',
                    'governing_law': ''
                }
            elif current_clause:
                if line.startswith('Content:'):
                    current_clause['content'] = line.replace('Content:', '').strip()
                elif line.startswith('Key Deliverables:'):
                    current_clause['key_deliverables'] = line.replace('Key Deliverables:', '').strip().split(',')
                elif line.startswith('Payment Terms:'):
                    current_clause['payment_terms'] = line.replace('Payment Terms:', '').strip()
                elif line.startswith('Dates:'):
                    dates_str = line.replace('Dates:', '').strip()
                    try:
                        current_clause['dates'] = json.loads(dates_str)
                    except:
                        current_clause['dates'] = {'note': dates_str}
                elif line.startswith('Minimum Commitment:'):
                    current_clause['minimum_commitment'] = line.replace('Minimum Commitment:', '').strip()
                elif line.startswith('Volume Discounts:'):
                    current_clause['volume_discounts'] = line.replace('Volume Discounts:', '').strip()
                elif line.startswith('Governing Law:'):
                    current_clause['governing_law'] = line.replace('Governing Law:', '').strip()
    
        # Add the last clause if exists
        if current_clause and current_section:
            clauses[current_section].append(current_clause)

        return clauses
    
        
        
    def process_clauses_response(self, response_text):
        """Process AI response into structured clause data with deduplication."""
        try:
            clauses = {
                'standard': [],
                'advanced': []
            }
            current_section = None
            current_clause = None
            payment_terms = []  # Track payment-related clauses

            for line in response_text.split('\n'):
                line = line.strip()
                if not line:
                    continue

                if 'STANDARD CLAUSES:' in line.upper():
                    current_section = 'standard'
                    continue
                elif 'ADVANCED CLAUSES:' in line.upper():
                    current_section = 'advanced'
                    continue

                if current_section and line.startswith('Title:'):
                    if current_clause:
                        # Check for payment-related clauses
                        if 'payment' in current_clause['title'].lower():
                            # Combine payment terms if similar exists
                            similar_term = next((term for term in payment_terms 
                                              if self.is_similar_payment_term(term['content'], 
                                                                            current_clause['content'])), None)
                            if similar_term:
                                similar_term['content'] += f"\n{current_clause['content']}"
                            else:
                                payment_terms.append(current_clause)
                                clauses[current_section].append(current_clause)
                        else:
                            clauses[current_section].append(current_clause)

                    current_clause = {
                        'title': line.replace('Title:', '').strip(),
                        'content': '',
                        'key_deliverables': {}
                    }
                elif current_clause and ':' in line:
                    key, value = line.split(':', 1)
                    key = key.lower().strip().replace(' ', '_')
                    value = value.strip()
                    current_clause[key] = value

            # Add the last clause
            if current_clause:
                if 'payment' in current_clause['title'].lower():
                    similar_term = next((term for term in payment_terms 
                                      if self.is_similar_payment_term(term['content'], 
                                                                    current_clause['content'])), None)
                    if similar_term:
                        similar_term['content'] += f"\n{current_clause['content']}"
                    else:
                        payment_terms.append(current_clause)
                        clauses[current_section].append(current_clause)
                else:
                    clauses[current_section].append(current_clause)

            return clauses

        except Exception as e:
            logger.error(f"Error processing clauses: {str(e)}")
            return {'standard': [], 'advanced': []}


    def is_similar_payment_term(self, content1, content2):
        """Check if two payment terms are similar to avoid duplication"""
        # Convert to lowercase and remove whitespace for comparison
        content1 = ' '.join(content1.lower().split())
        content2 = ' '.join(content2.lower().split())

        # Calculate similarity ratio
        similarity = difflib.SequenceMatcher(None, content1, content2).ratio()
        return similarity > 0.7  # Adjust threshold as needed



    def parse_list(self, text):
        """Parse comma-separated text into list."""
        if not text:
            return []
        return [item.strip() for item in text.split(',') if item.strip()]

    def validate_and_clean_content(self, content, max_length=5000):
        """Validate and clean extracted content."""
        if not content:
            return ''
        content = content.strip()
        return content[:max_length]

    
    def extract_standard_clauses(self, text):
        """Extract standard clauses with complete details"""
        try:
            if not text:
                raise ValueError("Input text cannot be empty.")
                
            prompt = f"""
            Extract the following STANDARD clauses from the contract with COMPLETE details:
            1. Payment Terms
            - Include full payment schedules
            - Payment conditions
            - Fee structures
            
            2. Contract Dates
            - Specific start date
            - Specific end date
            - Key milestone dates
            
            3. Contractual Parties
            - All involved parties
            - Their roles and responsibilities
            - Key contact details
            
            4. Key Deliverables
            - Specific deliverables
            - Timelines
            - Acceptance criteria
    
            For each clause provide:
            - Title: [exact clause title]
            - Content: [detailed description of the clause]
            - Specific dates, terms, or conditions
            - Related requirements
    
            Format the response exactly as:
            CLAUSE:
            Title: [title]
            Content: [detailed content]
            Payment Terms: [if applicable]
            Start Date: [if applicable]
            End Date: [if applicable]
            Contractual Parties: [if applicable]
            Key Deliverables: [if applicable]
            """
    
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert focusing on standard clause extraction.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt + "\n\nContract Text:\n" + text[:400]}
                ],
                max_tokens=500,
                temperature=0.3
            )
    
            clauses = []
            current_clause = None
    
            for line in response.choices[0].message.content.split('\n'):
                line = line.strip()
                if not line:
                    continue
                
                if line.startswith('CLAUSE:'):
                    if current_clause:
                        clauses.append(current_clause)
                    current_clause = {
                        'title': '',
                        'content': '',
                        'payment_term': None,
                        'start_date': None,
                        'end_date': None,
                        'contractual_parties': None,
                        'key_deliverables': {}
                    }
                elif current_clause and ':' in line:
                    key, value = line.split(':', 1)
                    key = key.lower().strip()
                    value = value.strip()
    
                    if key == 'title':
                        current_clause['title'] = value
                    elif key == 'content':
                        current_clause['content'] = value
                    elif key == 'payment terms':
                        current_clause['payment_term'] = value
                    elif key == 'start date':
                        # Try to parse date
                        try:
                            current_clause['start_date'] = parse_date(value)
                        except:
                            current_clause['start_date'] = None
                    elif key == 'end date':
                        try:
                            current_clause['end_date'] = parse_date(value)
                        except:
                            current_clause['end_date'] = None
                    elif key == 'contractual parties':
                        current_clause['contractual_parties'] = value
                    elif key == 'key deliverables':
                        current_clause['key_deliverables'] = {
                            'items': [{'content': item.strip()} for item in value.split(';')]
                        }
    
            if current_clause:
                clauses.append(current_clause)
    
            return clauses

        except ValueError as ve:
            logger.error(f"ValueError in standard clauses extraction: {str(ve)}")
            return None  # or return a default structure
        except Exception as e:
            logger.error(f"An error occurred during standard clauses extraction: {str(e)}")
            return None  # or return a default structure

    
    def extract_advanced_clauses(self, text):
        """Extract advanced clauses with enhanced analysis and shortened descriptions"""
        prompt = f"""
        If specific terms are not directly stated in the contract, analyze and explain:
        1. What this means for the contract
        2. Potential implications from the broader context of the contract
        3. Procurement recommended actions

        For example, if volume discounts aren't specified, explain what this means 
        for pricing structure and negotiation opportunities.

        Provide exact data, facts and information for these aspects:
        - Minimum commitment requirements
        - Volume discount structures 
        - Governing law provisions

        IMPORTANT: Keep your explanations brief and concise, around 2-3 sentences per item.
        Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses.
        Use clean, plain text only.
        """

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a contract analysis expert focusing on analyzing missing or implicit terms. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                {"role": "user", "content": prompt + "\n\n" + text}
            ],
            max_tokens=500,
            temperature=0.3
        )

        # Process response into structured insights with shortened content
        clauses = []
        for key in ['minimum_commitment', 'volume_discounts', 'governing_law']:
            if key not in text.lower():
                explanation = self.generate_missing_clause_explanation(key, text)
                # Limit explanation length
                explanation = self.limit_text_length(explanation, max_words=50)
                clauses.append({
                    'title': key.replace('_', ' ').title(),
                    'content': explanation,
                    'implications': self.analyze_implications(key, text, max_words=30)
                })

        return clauses


    def limit_text_length(self, text, max_words=100):
        """Limit text to specified number of words"""
        if not text:
            return ""
        words = text.split()
        if len(words) <= max_words:
            return text
        return " ".join(words[:max_words]) + "..."
    
    
    def generate_missing_clause_explanation(self, clause_type, text):
        """Generate shortened explanation for missing clauses with context and implications"""
        try:
            clause_prompts = {
                'minimum_commitment': """
                    Analyze the contract for implicit minimum commitment requirements.
                    Explain what the absence of explicit minimum commitments means for service/product delivery expectations.
                    Keep your response brief (2-3 sentences).
                """,
                'volume_discounts': """
                    Analyze pricing structure implications without volume discounts.
                    Consider standard pricing model and negotiation opportunities.
                    Keep your response brief (2-3 sentences).
                """,
                'governing_law': """
                    Analyze jurisdiction and legal framework implications.
                    Consider default legal jurisdiction and dispute resolution mechanisms.
                    Keep your response brief (2-3 sentences).
                """
            }

            prompt = clause_prompts.get(clause_type, "Analyze implications of missing clause. Keep your response brief (2-3 sentences).")

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert providing insights on implicit terms. IMPORTANT: Keep responses brief and avoid special characters such as #, @, *, &, <, >, |, \\."},
                    {"role": "user", "content": prompt + "\n\nContract Text:\n" + text[:2000]}
                ],
                max_tokens=100,  # Reduced max tokens to encourage brevity
                temperature=0.3
            )

            explanation = response.choices[0].message.content.strip()
            explanation = self.clean_text(explanation)
            explanation = self.limit_text_length(explanation)
            return explanation if explanation else f"No explicit {clause_type.replace('_', ' ')} terms found."

        except Exception as e:
            logger.error(f"Error generating clause explanation: {str(e)}")
            return f"Analysis unavailable for {clause_type.replace('_', ' ')}"
    

    def analyze_implications(self, clause_type, text, max_words=50):
        """Analyze implications of missing clauses with shortened responses"""
        try:
            implication_prompts = {
                'minimum_commitment': """
                    What are the key business implications of not having minimum commitment clauses?
                    Provide 1-2 potential risks, benefits, or recommendations.
                    Keep responses very brief.
                """,
                'volume_discounts': """
                    What are the key pricing implications of not having volume discount structures?
                    Provide 1-2 cost impacts or negotiation strategies.
                    Keep responses very brief.
                """,
                'governing_law': """
                    What are the key legal implications of not specifying governing law?
                    Provide 1-2 jurisdiction considerations or recommendations.
                    Keep responses very brief.
                """
            }

            prompt = implication_prompts.get(clause_type, "Analyze general implications of missing clause. Keep responses very brief.")

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert focusing on risk and opportunity assessment. Keep responses brief and avoid special characters and avoid giving an incomplete sentence."},
                    {"role": "user", "content": prompt + "\n\nContract Text:\n" + text[:2000]}
                ],
                max_tokens=100,  # Reduced max tokens
                temperature=0.3
            )

            implications = response.choices[0].message.content.strip()
            implications = self.clean_text(implications)

            return {
                'risks': self.extract_risks(implications, max_entries=1),
                'opportunities': self.extract_opportunities(implications, max_entries=1),
                'recommendations': self.extract_recommendations(implications, max_entries=1)
            }

        except Exception as e:
            logger.error(f"Error analyzing implications: {str(e)}")
            return {
                'risks': ["Analysis unavailable"],
                'opportunities': [],
                'recommendations': ["Consider adding explicit terms"]
            }


    def extract_risks(self, text, max_entries=1):
        """Extract limited risk points from implications analysis"""
        risks = []
        for line in text.split('\n'):
            if any(risk_indicator in line.lower() for risk_indicator in ['risk', 'challenge', 'issue', 'concern']):
                risks.append(self.limit_text_length(line.strip(), max_words=50))
                if len(risks) >= max_entries:
                    break
        return risks or ["No specific risks identified"]


    def extract_opportunities(self, text, max_entries=1):
        """Extract limited opportunity points from implications analysis"""
        opportunities = []
        for line in text.split('\n'):
            if any(opp_indicator in line.lower() for opp_indicator in ['opportunity', 'benefit', 'advantage', 'flexibility']):
                opportunities.append(self.limit_text_length(line.strip(), max_words=50))
                if len(opportunities) >= max_entries:
                    break
        return opportunities or ["No specific opportunities identified"]


    def extract_recommendations(self, text, max_entries=1):
        """Extract limited recommendations from implications analysis"""
        recommendations = []
        for line in text.split('\n'):
            if any(rec_indicator in line.lower() for rec_indicator in ['recommend', 'should', 'consider', 'suggest']):
                recommendations.append(self.limit_text_length(line.strip(), max_words=50))
                if len(recommendations) >= max_entries:
                    break
        return recommendations or ["Consider adding explicit terms"]


    def extract_risk_level(self, content):
        """Extract and normalize risk level."""
        try:
            risk_match = re.search(r'RISK:\s*(HIGH|MEDIUM|LOW)', content, re.IGNORECASE)
            if risk_match:
                risk = risk_match.group(1).upper()
                if risk in ['HIGH', 'MEDIUM', 'LOW']:
                    return risk
            # Use advanced risk assessment if no direct match
            return self.assess_risk_level(content)
        except Exception as e:
            logger.error(f"Error extracting risk level: {str(e)}")
            return 'MEDIUM'
    
    def extract_compliance_status(self, content):
        """Extract and normalize compliance status."""
        try:
            compliance_match = re.search(r'COMPLIANCE:\s*(COMPLIANT|NON-COMPLIANT)', content, re.IGNORECASE)
            if compliance_match:
                status = compliance_match.group(1).upper()
                if status in ['COMPLIANT', 'NON-COMPLIANT']:
                    return status
            # Use advanced compliance assessment if no direct match
            return self.assess_compliance_status(content)
        except Exception as e:
            logger.error(f"Error extracting compliance status: {str(e)}")
            return 'COMPLIANT'
    

    def extract_risk_justification(self, content):
        """Extract risk justification from content."""
        try:
            risk_match = re.search(r'RISK:.*?-\s*(.+?)(?=COMPLIANCE:|$)', content, re.DOTALL)
            return risk_match.group(1).strip() if risk_match else ''
        except Exception as e:
            logger.error(f"Error extracting risk justification: {str(e)}")
            return ''


    def extract_compliance_justification(self, content):
        """Extract compliance justification from content."""
        try:
            compliance_match = re.search(r'COMPLIANCE:.*?-\s*(.+?)$', content, re.DOTALL)
            return compliance_match.group(1).strip() if compliance_match else ''
        except Exception as e:
            logger.error(f"Error extracting compliance justification: {str(e)}")
            return ''


    def structure_extraction(self, raw_extraction):
        """Structure the extracted terms into categorized data"""
        try:
            terms = []
            current_category = None
            current_term = {}

            for line in raw_extraction.splitlines():
                line = line.strip()
                if not line:
                    continue

                if line.upper() == line and ':' in line:
                    category = line.split(':')[0].strip().lower()
                    if category:
                        current_category = category
                    continue

                if ': ' in line:
                    key, value = line.split(': ', 1)
                    key = key.lower().strip()
                    value = value.strip()

                    if key.startswith('term'):
                        if current_term and current_term.get('category'):
                            terms.append(current_term)

                        current_term = {
                            'category': current_category,
                            'term': value,
                            'description': '',
                            'risk': 'LOW',
                            'compliance': 'COMPLIANT'
                        }
                    elif current_term:
                        if 'description' in key:
                            # Limit description length and avoid long contract quotes
                            desc_words = value.split()[:50]  # Limit to about 50 words
                            current_term['description'] = ' '.join(desc_words)
                        elif 'risk' in key:
                            current_term['risk'] = self.normalize_risk_level(value)
                        elif 'compliance' in key:
                            current_term['compliance'] = self.normalize_compliance_status(value)

            # Add the last term if exists
            if current_term and current_term.get('category'):
                terms.append(current_term)

            # Group terms by category
            categorized_terms = {}
            for term in terms:
                category = term.get('category')
                if category:
                    if category not in categorized_terms:
                        categorized_terms[category] = []
                    categorized_terms[category].append(term)

            return {
                'terms': terms,
                'categorized_terms': categorized_terms
            }

        except Exception as e:
            logger.error(f"Error in structure_extraction: {str(e)}")
            return {'terms': [], 'categorized_terms': {}}
    

    def normalize_risk_level(self, risk_text):
        """Normalize risk level text"""
        risk_text = risk_text.lower()
        if 'high' in risk_text:
            return 'HIGH'
        elif 'medium' in risk_text or 'moderate' in risk_text:
            return 'MEDIUM'
        return 'LOW' 


    def normalize_compliance_status(self, compliance_text):
        """Normalize compliance status text"""
        compliance_text = compliance_text.lower()
        if 'non' in compliance_text or 'not' in compliance_text:
            return 'NON-COMPLIANT'
        return 'COMPLIANT'
    

    def identify_term_type(self, text):
        """Identifies the type of term from the text"""
        lower_text = text.lower()
        if any(word in lower_text for word in ['payment', 'fee', 'cost', 'price']):
            return "Financial Term"
        elif any(word in lower_text for word in ['terminate', 'termination', 'cancel']):
            return "Termination Clause"
        elif any(word in lower_text for word in ['warrant', 'warranty', 'guarantee']):
            return "Warranty"
        else:
            return "General Term"
        
        
    def identify_key_terms(self, text):
        """Identifies key terms from text content"""
        try:
            prompt = f"""
            Identify key legal and business terms from this text. 
            Return only the essential terms that would need definition 
            or explanation in a glossary.

            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ 
            in your responses. Use clean, plain text only.
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text}
                ],
                max_tokens=100
            )

            # Extract terms from response using new format
            terms = response.choices[0].message.content.split('\n')
            return [term.strip() for term in terms if term.strip()]
        except Exception:
            return []

        
        
        
    def get_term_definition(self, term):
        """Get definition for a specific term"""
        try:
            # First try to get from database
            glossary_term = GlossaryTerm.objects.filter(term__iexact=term).first()
            if glossary_term:
                return glossary_term.definition

            # If not found, generate using AI
            prompt = f"Provide a clear, concise legal definition for the term: {term}"
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a legal terminology expert, get me the facts, data, and information, avoid explanations or extra words. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, | in your responses. Use clean, plain text only, avoid markdown."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=100
            )

            return response.choices[0].message.content
        except Exception:
            return f"Definition not available for: {term}"
        
        
    def store_feedback_for_learning(self, contract, feedback, new_summary):
        """Store feedback for AI learning"""
        try:
            ContractLearningFeedback.objects.create(
                contract=contract,
                feedback=feedback,
                original_content=contract.preview_text,
                regenerated_content=new_summary,
                successful=True
            )
        except Exception as e:
            logger.error(f"Error storing feedback: {str(e)}")                
                

    def assess_risk_level(self, content):
        """Advanced risk level assessment based on content analysis."""
        try:
            content_lower = content.lower()

            # High risk indicators
            high_risk_terms = [
                'terminate', 'penalty', 'damages', 'liability', 'indemnify', 
                'breach', 'violation', 'lawsuit', 'litigation', 'confidential',
                'immediate termination', 'material breach', 'severe'
            ]

            # Medium risk indicators
            medium_risk_terms = [
                'modify', 'warranty', 'insurance', 'notice', 'may', 'should',
                'recommend', 'consider', 'review', 'adjust', 'update'
            ]

            high_risk_count = sum(1 for term in high_risk_terms if term in content_lower)
            medium_risk_count = sum(1 for term in medium_risk_terms if term in content_lower)

            if high_risk_count >= 2:
                return 'HIGH'
            elif medium_risk_count >= 3 or high_risk_count == 1:
                return 'MEDIUM'
            return 'LOW'
        except Exception as e:
            logger.error(f"Error in risk assessment: {str(e)}")
            return 'MEDIUM'
        
    
    def assess_compliance_status(self, content):
        """Advanced compliance status assessment based on content analysis."""
        try:
            content_lower = content.lower()

            # Non-compliant indicators
            non_compliant_terms = [
                'must not', 'shall not', 'prohibited', 'restricted',
                'violation', 'breach', 'fail', 'requirement not met',
                'non-compliance', 'incomplete', 'missing'
            ]

            # Count non-compliant indicators
            non_compliant_count = sum(1 for term in non_compliant_terms if term in content_lower)

            return 'NON-COMPLIANT' if non_compliant_count >= 2 else 'COMPLIANT'
        except Exception as e:
            logger.error(f"Error in compliance assessment: {str(e)}")
            return 'COMPLIANT'

    
    def format_contract_summary(self, raw_summary):
        """Format contract summary for better display."""
        summary_sections = {
            'executive_summary': {'title': 'Executive Summary', 'content': ''},
            'key_clauses': {'title': 'Key Clauses and Terms', 'content': ''},
            'financial_obligations': {'title': 'Financial Obligations', 'content': ''},
            'risk_factors': {'title': 'Risk Factors', 'content': ''},
            'compliance_requirements': {'title': 'Compliance Requirements', 'content': ''},
            'important_deadlines': {'title': 'Important Deadlines', 'content': ''},
            'recommendations': {'title': 'Recommendations', 'content': ''}
        }

        try:
            current_section = None
            lines = raw_summary.splitlines()
    
            for line in lines:
                line = line.strip()
                if line.startswith('1. EXECUTIVE SUMMARY:'):
                    current_section = 'executive_summary'
                elif line.startswith('2. KEY CLAUSES AND TERMS:'):
                    current_section = 'key_clauses'
                elif line.startswith('3. FINANCIAL OBLIGATIONS:'):
                    current_section = 'financial_obligations'
                elif line.startswith('4. RISK FACTORS:'):
                    current_section = 'risk_factors'
                elif line.startswith('5. COMPLIANCE REQUIREMENTS:'):
                    current_section = 'compliance_requirements'
                elif line.startswith('6. IMPORTANT DEADLINES:'):
                    current_section = 'important_deadlines'
                elif line.startswith('7. RECOMMENDATIONS:'):
                    current_section = 'recommendations'
                elif current_section:
                    # Append line to the current section's content
                    if summary_sections[current_section]['content']:
                        summary_sections[current_section]['content'] += f" {line}"
                    else:
                        summary_sections[current_section]['content'] = line
    
            return summary_sections
    
        except Exception as e:
            logger.error(f"Error formatting summary: {str(e)}")
            return summary_sections
        
        
    def handle_term_redo(self, request, contract):
        """Handle regeneration of individual terms with database persistence."""
        try:
            term_id = request.POST.get('term_id')
            if not term_id:
                raise ValueError("Term ID is required")

            # Get term from database
            term = ExtractedData.objects.get(id=term_id, contract=contract)
            combined_text = self.combine_inputs(contract)

            prompt = f"""
            Regenerate a brief, focused description for this term:
            Term: {term.term}
            Category: {term.category if hasattr(term, 'category') else 'Unknown'}

            Provide:
            1. Brief description (2-3 sentences maximum)
            2. Essential details only
            3. Risk assessment
            4. Compliance status

            Contract Text:
            <contract_text>{combined_text[:1000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert. Provide concise, focused descriptions.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=200,
                temperature=0.5
            )

            new_term_data = self.process_term_response(response.choices[0].message.content)

            # Update database record
            term.description = ' '.join(new_term_data.get('description', '').split()[:50])
            term.risk = new_term_data.get('risk', term.risk)
            term.compliance = new_term_data.get('compliance', term.compliance)
            term.save()

            # Update session data to match database
            extracted_items = request.session.get(f'extracted_items_{contract.id}', [])
            for item in extracted_items:
                if str(item.get('id')) == str(term_id):
                    item.update({
                        'description': term.description,
                        'risk': term.risk,
                        'compliance': term.compliance
                    })
            request.session[f'extracted_items_{contract.id}'] = extracted_items

            return JsonResponse({
                'status': 'success',
                'term': {
                    'id': term.id,
                    'term': term.term,
                    'contract_id': contract.id,  # This is the key part
                    'description': term.description,
                    'risk': term.risk,
                    'compliance': term.compliance
                }
            })

        except ExtractedData.DoesNotExist:
            return JsonResponse({'status': 'error', 'message': 'Term not found'}, status=404)
        except Exception as e:
            logger.error(f"Error in term redo: {str(e)}")
            return JsonResponse({'status': 'error', 'message': str(e)})
    

    def handle_redo_all_terms(self, request, contract):
        try:
            # Get all terms
            terms = ExtractedData.objects.filter(contract=contract)
            combined_text = self.combine_inputs(contract)

            # Store original terms
            original_terms = list(terms.values())

            # Update each term
            updated_terms = []
            for term in terms:
                # Generate new analysis
                prompt = f"""
                Analyze this term from the contract:
                Term: {term.term}
                Category: {term.category}

                Provide:
                1. Brief description (2-3 sentences)
                2. Risk assessment (HIGH/MEDIUM/LOW)
                3. Compliance status (COMPLIANT/NON-COMPLIANT)

                Contract Text:
                <contract_text>{combined_text[:2000]}</contract_text>
                """

                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=500,
                    temperature=0.5
                )

                # Process response
                new_content = response.choices[0].message.content
                description = self.extract_description(new_content)
                risk = self.extract_risk_level(new_content)
                compliance = self.extract_compliance_status(new_content)

                # Update term
                term.description = description
                term.risk = risk
                term.compliance = compliance
                term.save()
                updated_terms.append(model_to_dict(term))

            # Store regeneration history
            ContractLearningFeedback.objects.create(
                contract=contract,
                feedback="Redo all terms requested",
                original_content=json.dumps(original_terms),
                regenerated_content=json.dumps(updated_terms),
                successful=True
            )

            return JsonResponse({
                'status': 'success',
                'message': 'All terms regenerated successfully'
            })

        except Exception as e:
            logger.error(f"Error redoing all terms: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


    
    def get_term_extraction_prompt(self, term, category, comment, text):
        """Create prompt for term extraction based on category and feedback"""
        category_prompts = {
            'document_identification': "Focus on document type, references, and identifiers.",
            'commercial_details': "Focus on pricing, costs, and commercial terms.",
            'duration_renewals': "Focus on contract duration, renewal terms, and termination.",
            'supplier_compliance': "Focus on supplier obligations and compliance requirements.",
            'risk_liability': "Focus on risk allocation and liability terms.",
            'operational_technical': "Focus on operational and technical requirements.",
            'special_considerations': "Focus on special terms and unique considerations."
        }
    
        base_prompt = f"""
        Analyze this term from the contract and provide updated extraction:
        Original Term: {term.term}
        Category Focus: {category_prompts.get(category, "Provide general analysis")}

        IMPORTANT: Avoid using special characters (such as #, @, *, &, <, >, |, \\, etc.) in your response.
        Use simple formatting and plain text only.
        """

        if comment:
            base_prompt += f"\nConsider this feedback: {comment}"

        base_prompt += f"\n\nContract Text:\n <contract_text>{text[:4000]}</contract_text>"
        return base_prompt


    def process_term_response(self, response_text):
        """Process AI response into term data."""
        try:
            # Extract sections from response
            description_match = re.search(r'Description:(.+?)(?=Risk|Compliance|$)', response_text, re.DOTALL)
            risk_match = re.search(r'Risk assessment:(.+?)(?=Compliance|$)', response_text, re.DOTALL)
            compliance_match = re.search(r'Compliance status:(.+?)$', response_text, re.DOTALL)

            # Clean and validate extracted data
            description = description_match.group(1).strip() if description_match else ''
            risk = self.extract_risk_level(risk_match.group(1) if risk_match else '')
            compliance = self.extract_compliance_status(compliance_match.group(1) if compliance_match else '')

            return {
                'description': description,
                'risk': risk,
                'compliance': compliance
            }
        except Exception as e:
            logger.error(f"Error processing term response: {str(e)}")
            return {}



    def store_term_feedback(self, term, comment, new_data):
        """Store user feedback for term regeneration."""
        try:
            ContractLearningFeedback.objects.create(
                contract=term.contract,
                feedback=f"Term Redo ({term.term}): {comment}",
                original_content=term.description,
                regenerated_content=new_data.get('description', ''),
                successful=True
            )
        except Exception as e:
            logger.error(f"Error storing term feedback: {str(e)}")


    def clean_text(self, text):
        """Clean and sanitize text by removing special characters"""
        if not text:
            return ''

        # Convert non-string values to string
        if not isinstance(text, str):
            text = str(text)

        # Replace problematic characters
        replacements = {
            '\u2019': "'",  # Right single quotation mark
            '\u201c': '"',  # Left double quotation mark
            '\u201d': '"',  # Right double quotation mark
            '\u2018': "'",  # Left single quotation mark
            '\u2013': '-',  # En dash
            '\u2014': '--', # Em dash
            '\u00a0': ' ',  # Non-breaking space
            '\r': '',       # Carriage return
            '#': '',        # Hash
            '@': '',        # At sign
            '*': '',        # Asterisk
            '&': 'and',     # Ampersand
            '<': 'less than', # Less than
            '>': 'greater than', # Greater than
            '|': '',        # Pipe
            '\\': '',       # Backslash
        }
    
        for char, replacement in replacements.items():
            text = text.replace(char, replacement)
    
        # Remove other control characters
        text = ''.join(ch for ch in text if ch >= ' ' or ch in ['\n', '\t'])
    
        return text


#Export data
class ExportDataView(View):
    def get(self, request, contract_id, export_format):
        self.request = request  # Store request object for later use
        try:
            # Log the request for debugging
            logger.info(f"Export request - Contract ID: {contract_id}, Format: {export_format}")

            if export_format == 'null' or not export_format:
                logger.error("Invalid export format specified")
                return JsonResponse({
                    'status': 'error',
                    'message': 'Invalid export format'
                }, status=400)

            contract = get_object_or_404(Contract, id=contract_id)
            logger.info(f"Contract found: {contract.title or contract.file_name}")

            # Get data with detailed logging
            try:
                data = self.gather_all_contract_data(contract)
                logger.info(f"Data gathered successfully, sections: {list(data.keys())}")
            except Exception as data_e:
                logger.error(f"Error gathering data: {str(data_e)}", exc_info=True)
                return JsonResponse({
                    'status': 'error',
                    'message': f'Error gathering data: {str(data_e)}'
                }, status=500)

            # Route to appropriate exporter
            try:
                if export_format == 'docx':
                    logger.info("Starting DOCX export")
                    return self.export_docx(data, contract.file_name)
                elif export_format == 'pdf':
                    logger.info("Starting PDF export")
                    return self.export_pdf(data, contract.file_name)
                elif export_format == 'csv':
                    logger.info("Starting CSV export")
                    return self.export_csv(data, contract.file_name)
                elif export_format == 'json':
                    logger.info("Starting JSON export")
                    return self.export_json(data, contract.file_name)
                else:
                    logger.error(f"Unsupported format: {export_format}")
                    return JsonResponse({
                        'status': 'error',
                        'message': f'Unsupported export format: {export_format}'
                    }, status=400)
            except Exception as export_e:
                logger.error(f"Export error for {export_format}: {str(export_e)}", exc_info=True)
                return JsonResponse({
                    'status': 'error',
                    'message': f'Export error: {str(export_e)}'
                }, status=500)

        except Exception as e:
            logger.error(f"General export error: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
    
    
    def gather_all_contract_data(self, contract):
        """Gather all contract data for export with improved access to step 1 data"""
        try:
            # Access the request if available
            request = getattr(self, 'request', None)
            contract_id = contract.id

            # Get partner info - prioritize session data
            partner_info = {}
            if request and request.session.get(f'partner_info_{contract_id}'):
                partner_info = request.session.get(f'partner_info_{contract_id}')
            else:
                # Fall back to database extraction
                partner_terms = ExtractedData.objects.filter(
                    contract=contract, 
                    category='document_identification',
                    term__in=['Company Name', 'Contract Type', 'Document References']
                ).values('term', 'description')

                if partner_terms.exists():
                    for term in partner_terms:
                        if 'company' in term['term'].lower():
                            partner_info['company_name'] = term['description']
                        elif 'document' in term['term'].lower():
                            partner_info['address'] = term['description']

                # If partner info not found, try from contract_partner_info if it exists
                if not partner_info:
                    # Try to get from partner info extraction
                    try:
                        extracted_info = ContractClause.objects.filter(
                            contract=contract,
                            title__icontains='part'
                        ).first()

                        if extracted_info:
                            partner_info = {
                                'company_name': extracted_info.title,
                                'address': extracted_info.content,
                                'phone': 'Not specified',
                                'email': 'Not specified'
                            }
                    except:
                        pass
                    
                # Final fallback
                if not partner_info:
                    partner_info = {
                        'company_name': contract.title or 'Not specified',
                        'address': 'Not specified',
                        'phone': 'Not specified',
                        'email': 'Not specified'
                    }

            # Get deliverables - prioritize session data
            deliverables = []
            if request and request.session.get(f'deliverables_{contract_id}'):
                deliverables = request.session.get(f'deliverables_{contract_id}')
            else:
                # Fall back to database extraction
                clauses_with_deliverables = ContractClause.objects.filter(
                    contract=contract,
                    key_deliverables__isnull=False
                )

                for clause in clauses_with_deliverables:
                    if isinstance(clause.key_deliverables, dict) and 'items' in clause.key_deliverables:
                        for item in clause.key_deliverables['items']:
                            if isinstance(item, dict):
                                deliverables.append({
                                    'title': item.get('title', clause.title),
                                    'description': item.get('description', clause.content),
                                    'timeline': item.get('timeline', 'Not specified'),
                                    'status': item.get('status', 'pending'),
                                    'dependencies': item.get('dependencies', []),
                                    'acceptance': item.get('acceptance', [])
                                })
                    # If key_deliverables is not properly structured
                    else:
                        deliverables.append({
                            'title': clause.title,
                            'description': clause.content,
                            'timeline': 'Not specified',
                            'status': 'pending'
                        })

                # If no deliverables found from database, check other sources
                if not deliverables:
                    deliver_clauses = ContractClause.objects.filter(
                        contract=contract,
                        title__icontains='deliver'
                    )

                    for clause in deliver_clauses:
                        deliverables.append({
                            'title': clause.title,
                            'description': clause.content,
                            'timeline': 'Not specified',
                            'status': 'pending'
                        })

                # If still no deliverables, check ContractDeliverable model
                if not deliverables:
                    contract_deliverables = ContractDeliverable.objects.filter(contract=contract)
                    for deliv in contract_deliverables:
                        deliverables.append({
                            'title': deliv.title,
                            'description': deliv.description,
                            'timeline': 'Not specified',
                            'status': 'pending'
                        })

                # Ensure we have at least one deliverable
                if not deliverables:
                    deliverables.append({
                        'title': 'Contract Execution',
                        'description': 'Fulfillment of all contractual obligations',
                        'timeline': 'Contract period',
                        'status': 'pending'
                    })

            # Get standard clauses - prioritize session data
            standard_clauses = []
            if request and request.session.get(f'standard_clauses_{contract_id}'):
                standard_clauses = request.session.get(f'standard_clauses_{contract_id}')
            else:
                # Fall back to database extraction
                for clause in ContractClause.objects.filter(
                    contract=contract,
                    clause_type='standard'
                ):
                    clause_data = {
                        'title': clause.title,
                        'content': clause.content,
                        'payment_term': clause.payment_term,
                        'start_date': clause.start_date,
                        'end_date': clause.end_date,
                        'contractual_parties': clause.contractual_parties
                    }
                    standard_clauses.append(clause_data)

                # If no standard clauses found, try to find clauses from ExtractedData
                if not standard_clauses:
                    for term in ExtractedData.objects.filter(
                        contract=contract,
                        category__in=['duration_renewals', 'commercial_details']
                    ):
                        clause_data = {
                            'title': term.term,
                            'content': term.description,
                            'payment_term': term.term if 'payment' in term.term.lower() else None,
                            'start_date': None,
                            'end_date': None,
                            'contractual_parties': None
                        }
                        standard_clauses.append(clause_data)

            # Get advanced clauses - prioritize session data
            advanced_clauses = []
            if request and request.session.get(f'advanced_clauses_{contract_id}'):
                advanced_clauses = request.session.get(f'advanced_clauses_{contract_id}')
            else:
                # Fall back to database extraction
                for clause in ContractClause.objects.filter(
                    contract=contract,
                    clause_type='advanced'
                ):
                    clause_data = {
                        'title': clause.title,
                        'content': clause.content,
                        'minimum_commitment': clause.minimum_commitment,
                        'volume_discounts': clause.volume_discounts,
                        'governing_law': clause.governing_law
                    }
                    advanced_clauses.append(clause_data)

                # If no advanced clauses found, try to find clauses from ExtractedData
                if not advanced_clauses:
                    for term in ExtractedData.objects.filter(
                        contract=contract,
                        category__in=['risk_liability', 'special_considerations']
                    ):
                        clause_data = {
                            'title': term.term,
                            'content': term.description,
                            'minimum_commitment': term.description if 'commit' in term.term.lower() else None,
                            'volume_discounts': term.description if 'discount' in term.term.lower() else None,
                            'governing_law': term.description if 'law' in term.term.lower() else None
                        }
                        advanced_clauses.append(clause_data)

            # Get summary and other data as before
            summary = cache.get(f'contract_summary_{contract.id}', None)
            if not summary:
                summary = {}
                session_summary = request.session.get(f'summary_{contract.id}') if request else None
                if session_summary:
                    summary = session_summary
         
            # Format summary sections consistently
            formatted_summary = {}
            for section_key in ['executive_summary', 'key_clauses', 'financial_obligations', 
                              'risk_factors', 'compliance_requirements', 
                              'important_deadlines', 'recommendations']:
                if isinstance(summary, dict) and section_key in summary:
                    section = summary[section_key]
                    if isinstance(section, dict) and 'content' in section:
                        formatted_summary[section_key] = {
                            'title': section.get('title', section_key.replace('_', ' ').title()),
                            'content': section['content']
                        }
                    elif isinstance(section, str):
                        formatted_summary[section_key] = {
                            'title': section_key.replace('_', ' ').title(),
                            'content': section
                        }
                else:
                    formatted_summary[section_key] = {
                        'title': section_key.replace('_', ' ').title(),
                        'content': f"No {section_key.replace('_', ' ')} content available"
                    }
    
            # Get all deliverables with more comprehensive search
            deliverables = []
            
            # Try to get from ContractClause
            clauses_with_deliverables = ContractClause.objects.filter(
                contract=contract,
                key_deliverables__isnull=False
            )
            
            for clause in clauses_with_deliverables:
                if isinstance(clause.key_deliverables, dict) and 'items' in clause.key_deliverables:
                    for item in clause.key_deliverables['items']:
                        if isinstance(item, dict):
                            deliverables.append({
                                'title': item.get('title', clause.title),
                                'description': item.get('description', clause.content),
                                'timeline': item.get('timeline', 'Not specified'),
                                'status': item.get('status', 'pending'),
                                'dependencies': item.get('dependencies', []),
                                'acceptance': item.get('acceptance', [])
                            })
                # If key_deliverables is not properly structured
                else:
                    deliverables.append({
                        'title': clause.title,
                        'description': clause.content,
                        'timeline': 'Not specified',
                        'status': 'pending'
                    })
                    
            # If no deliverables from key_deliverables, try with title containing 'deliver'
            if not deliverables:
                deliver_clauses = ContractClause.objects.filter(
                    contract=contract,
                    title__icontains='deliver'
                )
                
                for clause in deliver_clauses:
                    deliverables.append({
                        'title': clause.title,
                        'description': clause.content,
                        'timeline': 'Not specified',
                        'status': 'pending'
                    })
            
            # If still no deliverables, check ContractDeliverable model
            if not deliverables:
                contract_deliverables = ContractDeliverable.objects.filter(contract=contract)
                for deliv in contract_deliverables:
                    deliverables.append({
                        'title': deliv.title,
                        'description': deliv.description,
                        'timeline': 'Not specified',
                        'status': 'pending'
                    })
    
            # Ensure we have at least one deliverable
            if not deliverables:
                deliverables.append({
                    'title': 'Contract Execution',
                    'description': 'Fulfillment of all contractual obligations',
                    'timeline': 'Contract period',
                    'status': 'pending'
                })
    
            # Get all standard clauses with comprehensive search
            standard_clauses = []
            for clause in ContractClause.objects.filter(
                contract=contract,
                clause_type='standard'
            ):
                clause_data = {
                    'title': clause.title,
                    'content': clause.content,
                    'payment_term': clause.payment_term,
                    'start_date': clause.start_date,
                    'end_date': clause.end_date,
                    'contractual_parties': clause.contractual_parties
                }
                standard_clauses.append(clause_data)
                
            # If no standard clauses found, try to find clauses from ExtractedData
            if not standard_clauses:
                for term in ExtractedData.objects.filter(
                    contract=contract,
                    category__in=['duration_renewals', 'commercial_details']
                ):
                    clause_data = {
                        'title': term.term,
                        'content': term.description,
                        'payment_term': term.term if 'payment' in term.term.lower() else None,
                        'start_date': None,
                        'end_date': None,
                        'contractual_parties': None
                    }
                    standard_clauses.append(clause_data)
    
            # Get all advanced clauses
            advanced_clauses = []
            for clause in ContractClause.objects.filter(
                contract=contract,
                clause_type='advanced'
            ):
                clause_data = {
                    'title': clause.title,
                    'content': clause.content,
                    'minimum_commitment': clause.minimum_commitment,
                    'volume_discounts': clause.volume_discounts,
                    'governing_law': clause.governing_law
                }
                advanced_clauses.append(clause_data)
                
            # If no advanced clauses found, try to find clauses from ExtractedData
            if not advanced_clauses:
                for term in ExtractedData.objects.filter(
                    contract=contract,
                    category__in=['risk_liability', 'special_considerations']
                ):
                    clause_data = {
                        'title': term.term,
                        'content': term.description,
                        'minimum_commitment': term.description if 'commit' in term.term.lower() else None,
                        'volume_discounts': term.description if 'discount' in term.term.lower() else None,
                        'governing_law': term.description if 'law' in term.term.lower() else None
                    }
                    advanced_clauses.append(clause_data)
    
            # Get all extracted terms by category with proper organization
            categorized_terms = {}
            
            # Define category mappings
            category_mappings = {
                'document_identification': 'Document Identification',
                'commercial_details': 'Commercial Details',
                'duration_renewals': 'Duration Renewals',
                'supplier_compliance': 'Supplier Compliance',
                'risk_liability': 'Risk Liability',
                'operational_technical': 'Operational Technical',
                'special_considerations': 'Special Considerations'
            }
            
            # Get all terms from each category
            for db_category, display_category in category_mappings.items():
                terms = ExtractedData.objects.filter(
                    contract=contract,
                    category=db_category
                ).values(
                    'id', 'term', 'description', 'risk', 'compliance', 'category'
                )
                
                if terms:
                    categorized_terms[display_category] = list(terms)
                else:
                    # Create empty placeholder for categories
                    categorized_terms[display_category] = []
    
            # Calculate statistics
            total_terms = ExtractedData.objects.filter(contract=contract).count()
            
            risk_stats = {
                'HIGH': ExtractedData.objects.filter(contract=contract, risk='HIGH').count(),
                'MEDIUM': ExtractedData.objects.filter(contract=contract, risk='MEDIUM').count(),
                'LOW': ExtractedData.objects.filter(contract=contract, risk='LOW').count()
            }
            
            compliance_stats = {
                'COMPLIANT': ExtractedData.objects.filter(contract=contract, compliance='COMPLIANT').count(),
                'NON_COMPLIANT': ExtractedData.objects.filter(contract=contract, compliance='NON-COMPLIANT').count()
            }
    
            # Construct complete dataset
            return {
                'metadata': {
                    'generated_date': timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'contract_title': contract.title or contract.file_name,
                    'file_name': contract.file_name,
                    'file_type': contract.file_type,
                    'file_size': contract.file_size,
                    'status': contract.status,
                    'uploaded_at': contract.uploaded_at.strftime('%Y-%m-%d %H:%M:%S') if contract.uploaded_at else None,
                    'completion_percentage': contract.completion_percentage
                },
                'partner_info': partner_info,
                'summary_sections': formatted_summary,  # This should be defined in the full method
                'deliverables': deliverables,
                'clauses': {
                    'standard': standard_clauses,
                    'advanced': advanced_clauses
                },
                'categorized_terms': categorized_terms,
                'statistics': {
                    'total_terms': total_terms,
                    'risk_distribution': risk_stats,
                    'compliance_distribution': compliance_stats
                },
                'processing_metadata': {
                    'last_analyzed': contract.last_analyzed.strftime('%Y-%m-%d %H:%M:%S') if contract.last_analyzed else None,
                    'processing_duration': str(contract.processing_duration) if contract.processing_duration else None,
                    'model_name': contract.file_statistics.model_name if contract.file_statistics else None,
                    'model_version': contract.file_statistics.model_version if contract.file_statistics else None,
                    'total_tokens': contract.file_statistics.total_tokens if contract.file_statistics else 0,
                    'total_requests': contract.file_statistics.total_requests if contract.file_statistics else 0
                }
            }
        except Exception as e:
            logger.error(f"Error gathering contract data: {str(e)}", exc_info=True)
            # Return minimal data if error occurs
            return {
                'metadata': {
                    'generated_date': timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'contract_title': getattr(contract, 'title', 'Unknown') or getattr(contract, 'file_name', 'Unknown'),
                    'file_name': getattr(contract, 'file_name', 'Unknown'),
                    'status': getattr(contract, 'status', 'Unknown')
                },
                'partner_info': {'company_name': 'Not available', 'address': 'Not available', 'phone': 'Not available', 'email': 'Not available'},
                'summary_sections': {},
                'deliverables': [],
                'clauses': {'standard': [], 'advanced': []},
                'categorized_terms': {},
                'statistics': {'risk_distribution': {}, 'compliance_distribution': {}, 'total_terms': 0},
                'processing_metadata': {}
            }



    def get_formatted_section(self, summary, section_key):
        """Format summary section with proper structure"""
        if isinstance(summary, dict) and section_key in summary:
            section = summary[section_key]
            if isinstance(section, dict):
                return {
                    'title': section.get('title', section_key.replace('_', ' ').title()),
                    'content': section.get('content', 'No content available')
                }
        return {
            'title': section_key.replace('_', ' ').title(),
            'content': 'No content available'
        }

    
    def export_docx(self, data, filename):
        doc = Document()
        try:
            # Add title and document properties
            title = doc.add_heading('Contract Analysis Report', 0)
            title.alignment = WD_ALIGN_PARAGRAPH.CENTER

            # Add metadata section with consistent formatting
            doc.add_paragraph(f"Generated on: {data['metadata']['generated_date']}")
            doc.add_paragraph(f"Contract: {data['metadata']['contract_title']}")
            doc.add_paragraph(f"Status: {data['metadata']['status'].title()}")
            doc.add_paragraph()

            # Add Partner Information with better validation
            doc.add_heading('Partner Information', 1)
            partner_table = doc.add_table(rows=4, cols=2)
            partner_table.style = 'Table Grid'

            # Fill partner information table with validated data
            partner_info = data.get('partner_info', {})
            partner_rows = [
                ('Company Name', partner_info.get('company_name', 'Not specified')),
                ('Address', partner_info.get('address', 'Not specified')),
                ('Phone', partner_info.get('phone', 'Not specified')),
                ('Email', partner_info.get('email', 'Not specified'))
            ]

            for i, (label, value) in enumerate(partner_rows):
                row = partner_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = self.clean_text(str(value))

            # Set consistent column widths
            for row in partner_table.rows:
                row.cells[0].width = Pt(150)
                row.cells[1].width = Pt(350)

            doc.add_paragraph()

            # Add Executive Summary and Key Sections with better structure
            for section_key, section in data['summary_sections'].items():
                if section and isinstance(section, dict) and section.get('content'):
                    title_text = section.get('title', section_key.replace('_', ' ').title())
                    doc.add_heading(title_text, 1)
                    doc.add_paragraph(self.clean_text(section['content']))
                    doc.add_paragraph()

            # Add Key Deliverables Section with proper validation
            doc.add_heading('Key Deliverables', 1)
            if data.get('deliverables') and len(data['deliverables']) > 0:
                deliverables_table = doc.add_table(rows=1, cols=4)
                deliverables_table.style = 'Table Grid'

                # Add header row with proper formatting
                header_cells = deliverables_table.rows[0].cells
                header_cells[0].text = 'Title'
                header_cells[1].text = 'Description'
                header_cells[2].text = 'Timeline'
                header_cells[3].text = 'Status'

                # Make headers bold
                for cell in header_cells:
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.bold = True

                # Add deliverable rows with proper data cleaning
                for deliverable in data['deliverables']:
                    if not isinstance(deliverable, dict):
                        continue

                    row_cells = deliverables_table.add_row().cells
                    row_cells[0].text = self.clean_text(deliverable.get('title', 'Untitled'))
                    row_cells[1].text = self.clean_text(deliverable.get('description', ''))
                    row_cells[2].text = self.clean_text(deliverable.get('timeline', 'Not specified'))
                    row_cells[3].text = self.clean_text(deliverable.get('status', 'Pending'))

                # Apply consistent column widths
                for row in deliverables_table.rows:
                    row.cells[0].width = Pt(120)
                    row.cells[1].width = Pt(250)
                    row.cells[2].width = Pt(80)
                    row.cells[3].width = Pt(80)
            else:
                doc.add_paragraph("No deliverables found")

            doc.add_paragraph()

            # Contract Clauses Section with better structure
            doc.add_heading('Contract Clauses', 1)

            # Standard Clauses with proper validation
            doc.add_heading('Standard Clauses', 2)
            if data['clauses'].get('standard') and len(data['clauses']['standard']) > 0:
                for clause in data['clauses']['standard']:
                    if not isinstance(clause, dict):
                        continue

                    # Add clause title with validation
                    title = self.clean_text(clause.get('title', 'Untitled Clause'))
                    doc.add_heading(title, 3)

                    # Add clause content with validation
                    content = self.clean_text(clause.get('content', ''))
                    if content:
                        doc.add_paragraph(content)

                    # Create terms table with consistent structure
                    terms_table = doc.add_table(rows=1, cols=2)
                    terms_table.style = 'Table Grid'
                    header_cells = terms_table.rows[0].cells
                    header_cells[0].text = 'Term'
                    header_cells[1].text = 'Value'

                    # Format headers
                    for cell in header_cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

                    # Set consistent column widths
                    for row in terms_table.rows:
                        row.cells[0].width = Pt(150)
                        row.cells[1].width = Pt(350)

                    # Add relevant terms with validation
                    term_data = []
                    if clause.get('payment_term'):
                        term_data.append(('Payment Terms', clause['payment_term']))
                    if clause.get('start_date'):
                        term_data.append(('Start Date', str(clause['start_date'])))
                    if clause.get('end_date'):
                        term_data.append(('End Date', str(clause['end_date'])))
                    if clause.get('contractual_parties'):
                        term_data.append(('Contractual Parties', clause['contractual_parties']))

                    for term, value in term_data:
                        row = terms_table.add_row().cells
                        row[0].text = term
                        row[1].text = self.clean_text(value)

                    doc.add_paragraph()
            else:
                doc.add_paragraph("No standard clauses found")

            doc.add_paragraph()

            # Advanced Clauses with validation
            doc.add_heading('Advanced Clauses', 2)
            if data['clauses'].get('advanced') and len(data['clauses']['advanced']) > 0:
                for clause in data['clauses']['advanced']:
                    if not isinstance(clause, dict):
                        continue

                    # Add clause title
                    title = self.clean_text(clause.get('title', 'Untitled Clause'))
                    doc.add_heading(title, 3)

                    # Add clause content
                    content = self.clean_text(clause.get('content', ''))
                    if content:
                        doc.add_paragraph(content)

                    # Create terms table with consistent structure
                    terms_table = doc.add_table(rows=1, cols=2)
                    terms_table.style = 'Table Grid'
                    header_cells = terms_table.rows[0].cells
                    header_cells[0].text = 'Term'
                    header_cells[1].text = 'Value'

                    # Format headers
                    for cell in header_cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

                    # Set consistent column widths
                    for row in terms_table.rows:
                        row.cells[0].width = Pt(150)
                        row.cells[1].width = Pt(350)

                    # Add relevant terms with validation
                    term_data = []
                    if clause.get('minimum_commitment'):
                        term_data.append(('Minimum Commitment', clause['minimum_commitment']))
                    if clause.get('volume_discounts'):
                        term_data.append(('Volume Discounts', clause['volume_discounts']))
                    if clause.get('governing_law'):
                        term_data.append(('Governing Law', clause['governing_law']))

                    for term, value in term_data:
                        row = terms_table.add_row().cells
                        row[0].text = term
                        row[1].text = self.clean_text(value)

                    doc.add_paragraph()
            else:
                doc.add_paragraph("No advanced clauses found")

            doc.add_paragraph()

            # Add Extracted Terms by Category with better organization
            doc.add_heading('Extracted Terms Analysis', 1)

            # Process each category with validation
            for category, terms in data.get('categorized_terms', {}).items():
                if terms and len(terms) > 0:
                    doc.add_heading(category, 2)
                    terms_table = doc.add_table(rows=1, cols=4)
                    terms_table.style = 'Table Grid'

                    # Add header row
                    header_cells = terms_table.rows[0].cells
                    header_cells[0].text = 'Term'
                    header_cells[1].text = 'Description'
                    header_cells[2].text = 'Risk'
                    header_cells[3].text = 'Compliance'

                    # Make headers bold
                    for cell in header_cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

                    # Set column widths
                    for row in terms_table.rows:
                        row.cells[0].width = Pt(100)
                        row.cells[1].width = Pt(300)
                        row.cells[2].width = Pt(50)
                        row.cells[3].width = Pt(80)

                    # Add term rows with validation
                    for term in terms:
                        if not isinstance(term, dict):
                            continue

                        row_cells = terms_table.add_row().cells
                        row_cells[0].text = self.clean_text(term.get('term', ''))
                        row_cells[1].text = self.clean_text(term.get('description', ''))
                        row_cells[2].text = self.clean_text(term.get('risk', 'UNKNOWN'))
                        row_cells[3].text = self.clean_text(term.get('compliance', 'UNKNOWN'))

                        # Apply color to risk level
                        if term.get('risk') == 'HIGH':
                            for paragraph in row_cells[2].paragraphs:
                                for run in paragraph.runs:
                                    run.font.color.rgb = RGBColor(255, 0, 0)  # Red
                        elif term.get('risk') == 'MEDIUM':
                            for paragraph in row_cells[2].paragraphs:
                                for run in paragraph.runs:
                                    run.font.color.rgb = RGBColor(255, 165, 0)  # Orange
                        elif term.get('risk') == 'LOW':
                            for paragraph in row_cells[2].paragraphs:
                                for run in paragraph.runs:
                                    run.font.color.rgb = RGBColor(0, 128, 0)  # Green

                    doc.add_paragraph()
                else:
                    doc.add_paragraph(f"No terms found for {category}")
                    doc.add_paragraph()

            # Add Risk Analysis section with validation
            doc.add_heading('Risk Analysis', 1)
            risk_data = data.get('statistics', {}).get('risk_distribution', {})
            risk_table = doc.add_table(rows=4, cols=2)
            risk_table.style = 'Table Grid'

            risk_rows = [
                ('Risk Level', 'Count'),
                ('High', risk_data.get('HIGH', 0)),
                ('Medium', risk_data.get('MEDIUM', 0)),
                ('Low', risk_data.get('LOW', 0))
            ]

            for i, (label, value) in enumerate(risk_rows):
                row = risk_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = str(value)

                # Make headers bold
                if i == 0:
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

            doc.add_paragraph()

            # Add Compliance Analysis section with validation
            doc.add_heading('Compliance Analysis', 1)
            compliance_data = data.get('statistics', {}).get('compliance_distribution', {})
            compliance_table = doc.add_table(rows=3, cols=2)
            compliance_table.style = 'Table Grid'

            compliance_rows = [
                ('Status', 'Count'),
                ('Compliant', compliance_data.get('COMPLIANT', 0)),
                ('Non-Compliant', compliance_data.get('NON_COMPLIANT', 0))
            ]

            for i, (label, value) in enumerate(compliance_rows):
                row = compliance_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = str(value)

                # Make headers bold
                if i == 0:
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

            doc.add_paragraph()

            # Add Processing Metadata with validation
            doc.add_heading('Processing Information', 1)
            meta_table = doc.add_table(rows=6, cols=2)
            meta_table.style = 'Table Grid'

            meta_rows = [
                ('Generation Date', data.get('metadata', {}).get('generated_date', 'N/A')),
                ('Last Analyzed', data.get('processing_metadata', {}).get('last_analyzed', 'N/A')),
                ('Processing Duration', data.get('processing_metadata', {}).get('processing_duration', 'N/A')),
                ('AI Model', data.get('processing_metadata', {}).get('model_name', 'N/A')),
                ('Model Version', data.get('processing_metadata', {}).get('model_version', 'N/A')),
                ('Completion Percentage', f"{data.get('metadata', {}).get('completion_percentage', 0)}%")
            ]

            for i, (label, value) in enumerate(meta_rows):
                row = meta_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = str(value)

                # Set consistent column widths
                row.cells[0].width = Pt(150)
                row.cells[1].width = Pt(350)

            # Create response
            response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.docx"'
            doc.save(response)
            return response

        except Exception as e:
            logger.error(f"Error creating DOCX export: {str(e)}", exc_info=True)
            raise Exception(f"Failed to create DOCX export: {str(e)}")



    def clean_text(self, text):
        """Clean and sanitize text for export with improved Unicode handling"""
        if text is None:
            return ''

        # Convert non-string values to string
        if not isinstance(text, str):
            text = str(text)

        # Replace problematic characters
        replacements = {
            '\u2019': "'",  # Right single quotation mark
            '\u201c': '"',  # Left double quotation mark
            '\u201d': '"',  # Right double quotation mark
            '\u2018': "'",  # Left single quotation mark
            '\u2013': '-',  # En dash
            '\u2014': '--', # Em dash
            '\u00a0': ' ',  # Non-breaking space
            '\r': '',       # Carriage return
            '\u00AD': '',   # Soft hyphen
            '\u2026': '...', # Ellipsis
            '\u200b': '',   # Zero-width space
            '\u200e': '',   # Left-to-right mark
            '\u200f': '',   # Right-to-left mark
            '\ufeff': '',   # Byte order mark
        }

        for char, replacement in replacements.items():
            text = text.replace(char, replacement)

        # Remove control characters except newlines and tabs
        text = ''.join(ch for ch in text if (ch >= ' ' or ch in ['\n', '\t']))

        # Normalize whitespace (consolidate multiple spaces but preserve paragraphs)
        text = re.sub(r'[ \t]+', ' ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)

        return text.strip()


    def export_json(self, data, filename):
        """Export data as JSON with proper structure and reliable serialization"""
        try:
            # Prepare comprehensive export data structure with proper validation
            export_data = {
                "metadata": {
                    "report_type": "Contract Analysis Report",
                    "generated_date": data.get('metadata', {}).get('generated_date', timezone.now().strftime('%Y-%m-%d %H:%M:%S')),
                    "contract_title": data.get('metadata', {}).get('contract_title', 'Unknown Contract'),
                    "file_name": data.get('metadata', {}).get('file_name', ''),
                    "file_type": data.get('metadata', {}).get('file_type', ''),
                    "status": data.get('metadata', {}).get('status', 'Unknown'),
                    "completion_percentage": data.get('metadata', {}).get('completion_percentage', 0)
                },
                "partner_info": {
                    "company_name": data.get('partner_info', {}).get('company_name', 'Not specified'),
                    "address": data.get('partner_info', {}).get('address', 'Not specified'),
                    "phone": data.get('partner_info', {}).get('phone', 'Not specified'),
                    "email": data.get('partner_info', {}).get('email', 'Not specified')
                },
                "summary_sections": {},
                "deliverables": [],
                "clauses": {
                    "standard": [],
                    "advanced": []
                },
                "extracted_terms": {},
                "statistics": {
                    "risk_distribution": {
                        "HIGH": 0,
                        "MEDIUM": 0, 
                        "LOW": 0
                    },
                    "compliance_distribution": {
                        "COMPLIANT": 0,
                        "NON_COMPLIANT": 0
                    },
                    "total_terms": 0
                },
                "processing_metadata": {
                    "last_analyzed": data.get('processing_metadata', {}).get('last_analyzed', 'N/A'),
                    "processing_duration": data.get('processing_metadata', {}).get('processing_duration', 'N/A'),
                    "model_name": data.get('processing_metadata', {}).get('model_name', 'N/A'),
                    "model_version": data.get('processing_metadata', {}).get('model_version', 'N/A')
                }
            }

            # Process summary sections with validation
            summary_sections = data.get('summary_sections', {})
            if isinstance(summary_sections, dict):
                for section_key, section in summary_sections.items():
                    if isinstance(section, dict):
                        export_data["summary_sections"][section_key] = {
                            "title": section.get('title', section_key.replace('_', ' ').title()),
                            "content": section.get('content', '')
                        }

            # Process deliverables with validation
            deliverables = data.get('deliverables', [])
            if isinstance(deliverables, list):
                for deliverable in deliverables:
                    if isinstance(deliverable, dict):
                        clean_deliverable = {
                            "title": deliverable.get('title', 'Untitled'),
                            "description": deliverable.get('description', ''),
                            "timeline": deliverable.get('timeline', 'Not specified'),
                            "status": deliverable.get('status', 'Pending')
                        }
                        export_data["deliverables"].append(clean_deliverable)

            # Process standard clauses with validation
            standard_clauses = data.get('clauses', {}).get('standard', [])
            if isinstance(standard_clauses, list):
                for clause in standard_clauses:
                    if isinstance(clause, dict):
                        clean_clause = {
                            "title": clause.get('title', 'Untitled'),
                            "content": clause.get('content', ''),
                            "payment_term": self.serialize_value(clause.get('payment_term')),
                            "start_date": self.serialize_date(clause.get('start_date')),
                            "end_date": self.serialize_date(clause.get('end_date')),
                            "contractual_parties": self.serialize_value(clause.get('contractual_parties'))
                        }
                        export_data["clauses"]["standard"].append(clean_clause)

            # Process advanced clauses with validation
            advanced_clauses = data.get('clauses', {}).get('advanced', [])
            if isinstance(advanced_clauses, list):
                for clause in advanced_clauses:
                    if isinstance(clause, dict):
                        clean_clause = {
                            "title": clause.get('title', 'Untitled'),
                            "content": clause.get('content', ''),
                            "minimum_commitment": self.serialize_value(clause.get('minimum_commitment')),
                            "volume_discounts": self.serialize_value(clause.get('volume_discounts')),
                            "governing_law": self.serialize_value(clause.get('governing_law'))
                        }
                        export_data["clauses"]["advanced"].append(clean_clause)

            # Process extracted terms categories with validation
            categorized_terms = data.get('categorized_terms', {})
            if isinstance(categorized_terms, dict):
                for category, terms in categorized_terms.items():
                    if isinstance(terms, list):
                        export_data["extracted_terms"][category] = []
                        for term in terms:
                            if isinstance(term, dict):
                                clean_term = {
                                    "term": term.get('term', 'Untitled Term'),
                                    "description": term.get('description', ''),
                                    "risk": term.get('risk', 'UNKNOWN'),
                                    "compliance": term.get('compliance', 'UNKNOWN')
                                }
                                export_data["extracted_terms"][category].append(clean_term)

            # Process statistics with validation
            stats = data.get('statistics', {})
            if isinstance(stats, dict):
                if 'risk_distribution' in stats and isinstance(stats['risk_distribution'], dict):
                    export_data["statistics"]["risk_distribution"] = {
                        "HIGH": stats['risk_distribution'].get('HIGH', 0),
                        "MEDIUM": stats['risk_distribution'].get('MEDIUM', 0),
                        "LOW": stats['risk_distribution'].get('LOW', 0)
                    }

                if 'compliance_distribution' in stats and isinstance(stats['compliance_distribution'], dict):
                    export_data["statistics"]["compliance_distribution"] = {
                        "COMPLIANT": stats['compliance_distribution'].get('COMPLIANT', 0),
                        "NON_COMPLIANT": stats['compliance_distribution'].get('NON_COMPLIANT', 0)
                    }

                export_data["statistics"]["total_terms"] = stats.get('total_terms', 0)

            # Create improved custom JSON encoder for reliable serialization
            class CustomJSONEncoder(json.JSONEncoder):
                def default(self, obj):
                    if isinstance(obj, (datetime, date)):
                        return obj.isoformat()
                    if isinstance(obj, Decimal):
                        return float(obj)
                    if isinstance(obj, uuid.UUID):
                        return str(obj)
                    if hasattr(obj, 'isoformat'):
                        return obj.isoformat()
                    if obj is None:
                        return None

                    try:
                        return super().default(obj)
                    except TypeError:
                        return str(obj)

            # Create response with proper encoding
            json_str = json.dumps(export_data, cls=CustomJSONEncoder, indent=2, ensure_ascii=False)
            response = HttpResponse(json_str, content_type='application/json; charset=utf-8')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.json"'
            return response

        except Exception as e:
            logger.error(f"JSON export error: {str(e)}", exc_info=True)

            # Return a valid JSON error response
            error_data = {
                "error": True,
                "message": str(e),
                "timestamp": str(timezone.now())
            }

            response = HttpResponse(
                json.dumps(error_data, indent=2, ensure_ascii=False),
                content_type='application/json; charset=utf-8'
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}_error.json"'
            return response


    def serialize_date(self, date_value):
        """Safely serialize date values with improved type checking"""
        if date_value is None:
            return None

        try:
            if isinstance(date_value, (datetime, date)):
                return date_value.isoformat()
            elif isinstance(date_value, str):
                # Try to parse as date if it looks like a date
                if re.match(r'\d{4}-\d{2}-\d{2}', date_value):
                    try:
                        parsed_date = datetime.fromisoformat(date_value.replace('Z', '+00:00'))
                        return parsed_date.isoformat()
                    except (ValueError, TypeError):
                        pass
                return date_value
            return str(date_value)
        except Exception:
            return str(date_value) if date_value else None
    

    def serialize_value(self, value):
        """Safely serialize any value with improved type handling"""
        if value is None:
            return None

        try:
            if isinstance(value, (str, int, float, bool)):
                return value
            elif isinstance(value, (dict, list)):
                # Test if JSON serializable
                json.dumps(value)
                return value
            elif hasattr(value, 'isoformat'):  # For datetime, date, etc.
                return value.isoformat()
            else:
                return str(value)
        except Exception:
            # Fall back to string representation
            return str(value)
    

    def format_summary_section(self, section):
        """Helper method to format summary sections"""
        if not section:
            return {'title': '', 'content': ''}

        return {
            'title': section.get('title', ''),
            'content': section.get('content', ''),
            'metadata': {
                'last_updated': self.format_date(section.get('last_updated')),
                'version': section.get('version', '1.0'),
                'status': section.get('status', 'active')
            }
        }

    def format_key_deliverables(self, deliverables):
        """Helper method to format key deliverables"""
        if not deliverables:
            return {'items': []}

        if isinstance(deliverables, dict):
            return {
                'items': [
                    {
                        'content': item.get('content', ''),
                        'status': item.get('status', 'pending'),
                        'due_date': self.format_date(item.get('due_date')),
                        'dependencies': item.get('dependencies', []),
                        'acceptance_criteria': item.get('acceptance_criteria', [])
                    }
                    for item in deliverables.get('items', [])
                ],
                'completion_status': deliverables.get('completion_status', 0),
                'last_updated': self.format_date(deliverables.get('last_updated'))
            }
        return {'items': []}

    def format_date(self, date_value):
        """Helper method to format dates"""
        if not date_value:
            return None
        try:
            if isinstance(date_value, str):
                return date_value
            return date_value.isoformat() if hasattr(date_value, 'isoformat') else str(date_value)
        except Exception:
            return None

    def json_serializer(self, obj):
        """Custom JSON serializer for handling special types"""
        try:
            if isinstance(obj, (datetime, date)):
                return obj.isoformat()
            if isinstance(obj, Decimal):
                return float(obj)
            if isinstance(obj, uuid.UUID):
                return str(obj)
            if obj is None:
                return ''
            return str(obj)
        except Exception as e:
            logger.error(f"Error in JSON serialization: {str(e)}")
            return ''
    

    def export_csv(self, data, filename):
        """Export data as CSV with all sections"""
        try:
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.csv"'
            writer = csv.writer(response)
            
            # Write metadata
            writer.writerow(['CONTRACT ANALYSIS REPORT'])
            writer.writerow(['Generated Date', data['metadata']['generated_date']])
            writer.writerow(['Contract Title', data['metadata']['contract_title']])
            writer.writerow(['Status', data['metadata']['status']])
            writer.writerow([])
            
            # Write summary sections
            writer.writerow(['ANALYSIS SUMMARY'])
            for section, content in data['summary_sections'].items():
                if isinstance(content, dict) and 'content' in content:
                    writer.writerow([section.replace('_', ' ').title()])
                    writer.writerow([content['content']])
                    writer.writerow([])
            
            # Write deliverables
            writer.writerow(['KEY DELIVERABLES'])
            writer.writerow(['Title', 'Description', 'Timeline'])
            for deliverable in data['deliverables']:
                writer.writerow([
                    deliverable['title'],
                    deliverable['description'],
                    deliverable.get('timeline', 'Not specified')
                ])
            writer.writerow([])
            
            # Write extracted terms
            writer.writerow(['EXTRACTED TERMS'])
            for category, terms in data['extracted_terms'].items():
                writer.writerow([category.replace('_', ' ').title()])
                writer.writerow(['Term', 'Description', 'Risk', 'Compliance'])
                for term in terms:
                    writer.writerow([
                        term['term'],
                        term['description'],
                        term['risk'],
                        term['compliance']
                    ])
                writer.writerow([])
            
            # Write statistics
            writer.writerow(['STATISTICS'])
            writer.writerow(['Risk Distribution'])
            risk_stats = data['statistics']['risk_distribution']
            for risk_level, count in risk_stats.items():
                writer.writerow([f'{risk_level} Risk', count])
            writer.writerow([])
            
            writer.writerow(['Compliance Distribution'])
            compliance_stats = data['statistics']['compliance_distribution']
            for status, count in compliance_stats.items():
                writer.writerow([status, count])
            
            return response
            
        except Exception as e:
            logger.error(f"Error creating CSV export: {str(e)}")
            raise Exception(f"Failed to create CSV export: {str(e)}")

    
    def export_pdf(self, data, filename):
        """Export data as PDF with complete formatting"""
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        story = []
        styles = getSampleStyleSheet()
        
        try:
            # Add title
            title = Paragraph("Contract Analysis Report", styles['Title'])
            story.append(title)
            story.append(Spacer(1, 12))
            
            # Add metadata
            story.append(Paragraph(f"Generated on: {data['metadata']['generated_date']}", styles['Normal']))
            story.append(Paragraph(f"Contract: {data['metadata']['contract_title']}", styles['Normal']))
            story.append(Spacer(1, 12))
            
            # Add summary sections
            for section_name, content in data['summary_sections'].items():
                if isinstance(content, dict) and 'content' in content:
                    story.append(Paragraph(
                        section_name.replace('_', ' ').title(),
                        styles['Heading1']
                    ))
                    story.append(Paragraph(content['content'], styles['Normal']))
                    story.append(Spacer(1, 12))
            
            # Add deliverables section
            story.append(Paragraph("Key Deliverables", styles['Heading1']))
            for deliverable in data['deliverables']:
                story.append(Paragraph(deliverable['title'], styles['Heading2']))
                story.append(Paragraph(f"Description: {deliverable['description']}", styles['Normal']))
                if 'timeline' in deliverable:
                    story.append(Paragraph(f"Timeline: {deliverable['timeline']}", styles['Normal']))
                story.append(Spacer(1, 12))

            # Add contract clauses
            story.append(Paragraph("Contract Clauses", styles['Heading1']))
            
            # Standard clauses
            story.append(Paragraph("Standard Clauses", styles['Heading2']))
            for clause in data['clauses']['standard']:
                story.append(Paragraph(clause['title'], styles['Heading3']))
                story.append(Paragraph(clause['content'], styles['Normal']))
                if clause.get('payment_term'):
                    story.append(Paragraph(f"Payment Terms: {clause['payment_term']}", styles['Normal']))
                if clause.get('start_date'):
                    story.append(Paragraph(f"Start Date: {clause['start_date']}", styles['Normal']))
                if clause.get('end_date'):
                    story.append(Paragraph(f"End Date: {clause['end_date']}", styles['Normal']))
                story.append(Spacer(1, 12))

            # Advanced clauses
            story.append(Paragraph("Advanced Clauses", styles['Heading2']))
            for clause in data['clauses']['advanced']:
                story.append(Paragraph(clause['title'], styles['Heading3']))
                story.append(Paragraph(clause['content'], styles['Normal']))
                if clause.get('minimum_commitment'):
                    story.append(Paragraph(f"Minimum Commitment: {clause['minimum_commitment']}", styles['Normal']))
                if clause.get('volume_discounts'):
                    story.append(Paragraph(f"Volume Discounts: {clause['volume_discounts']}", styles['Normal']))
                story.append(Spacer(1, 12))

            # Add extracted terms
            story.append(Paragraph("Extracted Terms Analysis", styles['Heading1']))
            for category, terms in data['extracted_terms'].items():
                story.append(Paragraph(
                    category.replace('_', ' ').title(),
                    styles['Heading2']
                ))
                
                # Create table for terms
                term_data = [[
                    Paragraph("Term", styles['Heading4']),
                    Paragraph("Description", styles['Heading4']),
                    Paragraph("Risk", styles['Heading4']),
                    Paragraph("Compliance", styles['Heading4'])
                ]]
                
                for term in terms:
                    term_data.append([
                        Paragraph(term['term'], styles['Normal']),
                        Paragraph(term['description'], styles['Normal']),
                        Paragraph(term['risk'], styles['Normal']),
                        Paragraph(term['compliance'], styles['Normal'])
                    ])
                
                table = Table(term_data, colWidths=[100, 200, 80, 100])
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 12),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.white),
                    ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 1), (-1, -1), 10),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ]))
                story.append(table)
                story.append(Spacer(1, 12))

            # Add statistics
            story.append(Paragraph("Analytics", styles['Heading1']))
            
            # Risk distribution table
            story.append(Paragraph("Risk Distribution", styles['Heading2']))
            risk_data = [
                ['Risk Level', 'Count'],
                ['High', data['statistics']['risk_distribution']['HIGH']],
                ['Medium', data['statistics']['risk_distribution']['MEDIUM']],
                ['Low', data['statistics']['risk_distribution']['LOW']]
            ]
            risk_table = Table(risk_data)
            risk_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            story.append(risk_table)
            story.append(Spacer(1, 12))

            # Compliance distribution table
            story.append(Paragraph("Compliance Distribution", styles['Heading2']))
            compliance_data = [
                ['Status', 'Count'],
                ['Compliant', data['statistics']['compliance_distribution']['COMPLIANT']],
                ['Non-Compliant', data['statistics']['compliance_distribution']['NON_COMPLIANT']]
            ]
            compliance_table = Table(compliance_data)
            compliance_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            story.append(compliance_table)
            story.append(Spacer(1, 12))

            # Add processing metadata
            story.append(Paragraph("Processing Information", styles['Heading1']))
            metadata = data['processing_metadata']
            story.append(Paragraph(f"Last Analyzed: {metadata['last_analyzed']}", styles['Normal']))
            story.append(Paragraph(f"Processing Duration: {metadata['processing_duration']}", styles['Normal']))
            story.append(Paragraph(f"Model Name: {metadata['model_name']}", styles['Normal']))
            story.append(Paragraph(f"Model Version: {metadata['model_version']}", styles['Normal']))
            story.append(Paragraph(f"Completion Percentage: {data['metadata']['completion_percentage']}%", styles['Normal']))

            # Build PDF
            doc.build(story)
            pdf_value = buffer.getvalue()
            buffer.close()

            # Create response
            response = HttpResponse(content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.pdf"'
            response.write(pdf_value)
            return response

        except Exception as e:
            logger.error(f"Error creating PDF export: {str(e)}")
            raise Exception(f"Failed to create PDF export: {str(e)}")


    
# Handle the Files sharing via email
class ShareExportView(View):
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    
    def post(self, request, contract_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            recipient_email = request.POST.get('email')
            export_format = request.POST.get('format', 'docx').lower()

            if not recipient_email:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Recipient email address is required'
                }, status=400)

            # Create an instance of ExportDataView
            export_view = ExportDataView()
            export_view.request = request  # Pass the request object

            # Get the contract data using ExportDataView's method
            data = export_view.gather_all_contract_data(contract)

            # Create exported document record
            export_doc = ExportedDocument.objects.create(
                contract=contract,
                format=export_format,
                expiry_date=timezone.now() + timedelta(hours=48),
                email_recipient=recipient_email
            )

            # Generate file based on format using ExportDataView's methods
            if export_format == 'docx':
                response = export_view.export_docx(data, contract.file_name)
            elif export_format == 'csv':
                response = export_view.export_csv(data, contract.file_name)
            else:
                response = export_view.export_json(data, contract.file_name)

            # Save file to exported document
            file_name = f"{contract.file_name}_analysis.{export_format}"
            export_doc.file.save(file_name, ContentFile(response.content))

            # Send email
            self.send_share_email(request, export_doc, recipient_email)

            return JsonResponse({
                'status': 'success',
                'message': 'Export shared successfully'
            })

        except Exception as e:
            logger.error(f"Error sharing export: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


    def send_share_email(self, request, export_doc, recipient_email):
        """Send share email with download link"""
        try:
            context = {
                'contract_title': export_doc.contract.title or export_doc.contract.file_name,
                'expiry_date': export_doc.expiry_date,
                'download_url': request.build_absolute_uri(
                    reverse('pages:download_export', kwargs={
                        'pk': export_doc.pk,
                        'token': export_doc.download_token
                    })
                ),
                'format': export_doc.format.upper()
            }

            html_content = render_to_string('emails/export_share.html', context)
            text_content = strip_tags(html_content)

            email = EmailMultiAlternatives(
                subject=f'Contract Analysis Export - {export_doc.contract.title or export_doc.contract.file_name}',
                body=text_content,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient_email]
            )
            email.attach_alternative(html_content, "text/html")
            email.send()

        except Exception as e:
            logger.error(f"Error sending share email: {str(e)}")
            raise
        

# Handle the download functionality for the export of files
class DownloadExportView(View):
    """Handle secure download of shared exports"""

    def get_content_type(self, format):
        """Get the correct content type for the file format"""
        content_types = {
            'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'csv': 'text/csv',
            'json': 'application/json'
        }
        return content_types.get(format, 'application/octet-stream')

    def get(self, request, pk, token):
        try:
            export = get_object_or_404(ExportedDocument, pk=pk, download_token=token)
            
            # Check if expired
            if not export.is_download_allowed():
                if not export.is_expired:
                    export.is_expired = True
                    export.save()
                return HttpResponse(
                    "This download link has expired.",
                    content_type='text/plain',
                    status=410
                )
            
            # Check if file exists
            if not export.file:
                return HttpResponse(
                    "File not found.",
                    content_type='text/plain',
                    status=404
                )

            try:
                # Increment download count
                export.download_count += 1
                export.save()

                # Get the correct content type
                content_type = self.get_content_type(export.format)

                # Create file response
                response = FileResponse(
                    export.file.open('rb'),
                    content_type=content_type
                )

                # Set filename with proper extension
                filename = os.path.basename(export.file.name)
                response['Content-Disposition'] = f'attachment; filename="{filename}"'
                
                # Set cache control headers
                response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
                response['Pragma'] = 'no-cache'
                response['Expires'] = '0'

                return response

            except IOError as e:
                logger.error(f"File read error for export {pk}: {str(e)}")
                return HttpResponse(
                    "Error reading file.",
                    content_type='text/plain',
                    status=500
                )
            
        except ExportedDocument.DoesNotExist:
            return HttpResponse(
                "Export not found.",
                content_type='text/plain',
                status=404
            )
        except Exception as e:
            logger.error(f"Download error for export {pk}: {str(e)}")
            return HttpResponse(
                "An error occurred while downloading the file.",
                content_type='text/plain',
                status=500
            )
        

# handle an outo delete of expired files
class ExportCleanupView(View):
    """Handle export cleanup operations and notifications"""
    
    @classmethod
    @shared_task
    def cleanup_expired_exports(cls):
        """Periodic task to clean up expired exports"""
        logger.info("Starting cleanup of expired exports")
        try:
            expired_exports = ExportedDocument.objects.filter(
                expiry_date__lt=timezone.now(),
                is_expired=False
            )
            
            cleanup_count = 0
            for export in expired_exports:
                try:
                    if export.file:
                        export.file.delete(save=False)
                    export.is_expired = True
                    export.save()
                    cleanup_count += 1
                    logger.info(f"Cleaned up expired export: {export.id}")
                except Exception as e:
                    logger.error(f"Error cleaning up export {export.id}: {str(e)}")
                    continue

            return {
                'status': 'success',
                'cleaned_count': cleanup_count,
                'message': f"Successfully cleaned up {cleanup_count} expired exports"
            }

        except Exception as e:
            logger.error(f"Error during export cleanup: {str(e)}")
            return {
                'status': 'error',
                'cleaned_count': 0,
                'message': str(e)
            }

    def get(self, request):
        """Get list of expiring exports"""
        expiring_exports = self.get_expiring_soon_exports()
        context = {
            'expiring_exports': expiring_exports,
            'expiry_hours': 24
        }
        return render(request, 'contracts/expiring_list.html', context)

    def post(self, request):
        """Handle manual cleanup or notification sending"""
        action = request.POST.get('action')
        
        if action == 'cleanup':
            result = self.cleanup_expired_exports()
            messages.success(request, result['message'])
        elif action == 'notify':
            self.notify_expiring_exports()
            messages.success(request, 'Expiry notifications sent')
            
        return redirect('export_cleanup')

    @classmethod
    def get_expiring_soon_exports(cls, hours_threshold=24):
        """Get exports that will expire soon"""
        expiry_threshold = timezone.now() + timedelta(hours=hours_threshold)
        return ExportedDocument.objects.filter(
            expiry_date__lt=expiry_threshold,
            expiry_date__gt=timezone.now(),
            is_expired=False
        )

    @classmethod
    def notify_expiring_exports(cls):
        """Notify users about exports expiring soon"""
        expiring_exports = cls.get_expiring_soon_exports()
        
        for export in expiring_exports:
            try:
                if export.email_recipient:
                    context = {
                        'contract_title': export.contract.title,
                        'expiry_date': export.expiry_date,
                        'download_url': export.shared_url,
                        'hours_remaining': (export.expiry_date - timezone.now()).hours
                    }
                    
                    email_html = render_to_string('contracts/export_expiring.html', context)
                    email_text = strip_tags(email_html)
                    
                    email_message = EmailMessage(
                        subject=f'Export Expiring Soon - {export.contract.title}',
                        body=email_text,
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        to=[export.email_recipient]
                    )
                    email_message.attach_alternative(email_html, "text/html")
                    email_message.send()
                    
                    logger.info(f"Sent expiry notification for export {export.id}")
            except Exception as e:
                logger.error(f"Error sending notification for export {export.id}: {str(e)}")

        


# Class for handling the context of thye clauses and key deliverable
class ContractContextView(View):
    """Handle contract context conversations"""

    def get(self, request, contract_id):
        """Return conversation history"""
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Get conversation history from session
            history = request.session.get(f'conversation_history_{contract_id}', [])
            
            return JsonResponse({
                'status': 'success',
                'history': history
            })
            
        except Exception as e:
            logger.error(f"Error getting conversation history: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    

    def post(self, request, contract_id):
        """Handle new conversation messages"""
        try:
            logger.info(f"Processing context message for contract: {contract_id}")
            contract = get_object_or_404(Contract, id=contract_id)
            combined_text = self.combine_inputs(contract)
            message = request.POST.get('message', '').strip()

            if not message:
                logger.warning("Empty message received")
                raise ValidationError("Message is required")

            # Log message
            logger.info(f"Received message: {message[:50]}...")

            # Clean input message
            message = self.clean_text(message)
            logger.info(f"Cleaned message: {message[:50]}...")

            # Get conversation history
            history = request.session.get(f'conversation_history_{contract_id}', [])
            logger.info(f"Retrieved history with {len(history)} messages")

            # Add user message to history
            history.append({
                'role': 'user',
                'content': message,
                'timestamp': timezone.now().isoformat()
            })

            xsummary = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "Distill all the information in the contract into a concise summary for CPO, procurement while focusing on the key clauses and deliverables, financial terms, and other important details. Do not use special characters such as #, @, *, &, <, >, |, in your responses. Use clean, plain text only. Avoid using markdown formatting."},
                        {"role": "user", "content": combined_text[:8000]}
                    ],
                    max_tokens=2500,
                    temperature=0.2
                )

            summary = xsummary.choices[0].message.content

            # Create conversation prompt with context
            prompt = f"""
            Context: This is a contract analysis conversation.
            Contract Title: <title>{contract.title}</title>
            Contract Type: <contract_type>{contract.file_type}</contract_type>
            Contract Summary: <contract_summary>{summary}</contract_summary>
            Previous Messages: <previous_messages>{json.dumps(history[-8:])}</previous_messages> 

            User Question: <user_question>{message}</user_question>

            Please provide a helpful response regarding the contract details.
            Be clear and concise in your response. Focus on facts and data.
            If you reference specific parts of the contract, explain their significance.

            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, in your responses.
            Use clean, plain text only. Avoid using markdown formatting.
            """

            logger.info("Making API call to OpenAI")
            # Get AI response with error handling
            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a helpful contract analysis assistant with expertise in legal documents. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, in your responses. Use clean, plain text only. Avoid using markdown formatting."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=500,
                    temperature=0.2
                )
                logger.info("Successfully received API response")
            except Exception as api_error:
                logger.error(f"OpenAI API error: {str(api_error)}")
                # Return a fallback response
                return JsonResponse({
                    'status': 'error',
                    'message': "I'm having trouble connecting to my knowledge base. Please try again."
                }, status=500)

            assistant_message = response.choices[0].message.content
            logger.info(f"Assistant response: {assistant_message[:50]}...")

            # Clean the response text
            assistant_message = self.clean_text(assistant_message)
            logger.info(f"Cleaned response: {assistant_message[:50]}...")

            # Add assistant response to history
            history.append({
                'role': 'assistant',
                'content': assistant_message,
                'timestamp': timezone.now().isoformat()
            })

            # Update session history (keep last 50 messages)
            request.session[f'conversation_history_{contract_id}'] = history[-50:]
            logger.info("Updated session with new conversation history")

            # Store feedback for learning
            try:
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback=f"Context Conversation: <context>{message}</context>",
                    original_content=message,
                    regenerated_content=assistant_message,
                    successful=True
                )
                logger.info("Stored feedback successfully")
            except Exception as feedback_error:
                logger.error(f"Error storing feedback: {str(feedback_error)}")
                # Don't fail the whole request if feedback storage fails

            return JsonResponse({
                'status': 'success',
                'response': assistant_message
            })

        except Exception as e:
            logger.error(f"Error handling context message: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': f"An error occurred: {str(e)}"
            }, status=500)


    def clean_text(self, text):
        """Clean text of special characters"""
        if not text:
            return ''

        # Convert non-string values to string
        if not isinstance(text, str):
            text = str(text)

        # Replace problematic characters
        replacements = {
            '\u2019': "'",  # Right single quotation mark
            '\u201c': '"',  # Left double quotation mark
            '\u201d': '"',  # Right double quotation mark
            '\u2018': "'",  # Left single quotation mark
            '\u2013': '-',  # En dash
            '\u2014': '--', # Em dash
            '\u00a0': ' ',  # Non-breaking space
            '\r': '',       # Carriage return
            '#': '',        # Hash
            '@': '',        # At sign
            '*': '',        # Asterisk
            '&': 'and',     # Ampersand
            '<': 'less than', # Less than
            '>': 'greater than', # Greater than
            '|': '',        # Pipe
            '\\': '',       # Backslash
        }

        for char, replacement in replacements.items():
            text = text.replace(char, replacement)

        # Remove other control characters
        text = ''.join(ch for ch in text if ch >= ' ' or ch in ['\n', '\t'])

        return text


#Handle the rethink functionality
class ContractRethinkView(View):
    """Handle contract rethinking analysis"""
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    

    def post(self, request, contract_id):
        """Generate alternative analysis"""
        try:
            contract = get_object_or_404(Contract, id=contract_id)

            # Get original text and current analysis
            combined_text = self.combine_inputs(contract)
            current_analysis = cache.get(f'contract_summary_{contract_id}')

            # Create rethink prompt
            prompt = f"""
            Please provide a fresh, alternative analysis of this contract.
            Current Analysis: <text>{json.dumps(current_analysis) if current_analysis else 'Not available'}</text>

            Focus on:
            1. Alternative interpretations of key clauses
            2. Different risk perspectives
            3. New potential implications
            4. Additional considerations
            5. Contrasting viewpoints from the current analysis

            Structure your response with clear sections and bullet points.
            Highlight any significant departures from the current analysis.

            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses.
            Use clean, plain text only. Keep your response concise and focused.

            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """

            # Get AI response
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system", 
                        "content": "You are a contract analysis expert specializing in providing alternative perspectives and challenging conventional interpretations. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."
                    },
                    {"role": "user", "content": prompt}
                ],
                max_tokens=1500,
                temperature=0.8
            )

            analysis = response.choices[0].message.content

            # Clean the response text
            analysis = self.clean_text(analysis)

            # Format the response with HTML
            formatted_analysis = f"""
            <div class="rethink-analysis">
                <div class="alert alert-warning">
                    <i class="fas fa-lightbulb me-2"></i>
                    <strong>Alternative Perspective</strong>
                </div>
                <div class="analysis-content">
                    {analysis}
                </div>
                <div class="alert alert-info mt-3">
                    <i class="fas fa-info-circle me-2"></i>
                    This analysis provides an alternative viewpoint and may highlight different aspects of the contract.
                </div>
            </div>
            """

            # Store rethink history
            rethink_history = request.session.get(f'rethink_history_{contract_id}', [])
            rethink_history.append({
                'timestamp': timezone.now().isoformat(),
                'analysis': analysis
            })
            request.session[f'rethink_history_{contract_id}'] = rethink_history[-5:]  # Keep last 5 rethinks

            # Store feedback for learning
            ContractLearningFeedback.objects.create(
                contract=contract,
                feedback="Rethink Analysis Requested",
                original_content=json.dumps(current_analysis) if current_analysis else '',
                regenerated_content=analysis,
                successful=True
            )

            return JsonResponse({
                'status': 'success',
                'analysis': formatted_analysis
            })

        except Exception as e:
            logger.error(f"Error handling rethink: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
        

    def clean_text(self, text):
        """Clean text of special characters"""
        if not text:
            return ''

        # Convert non-string values to string
        if not isinstance(text, str):
            text = str(text)

        # Replace problematic characters
        replacements = {
            '\u2019': "'",  # Right single quotation mark
            '\u201c': '"',  # Left double quotation mark
            '\u201d': '"',  # Right double quotation mark
            '\u2018': "'",  # Left single quotation mark
            '\u2013': '-',  # En dash
            '\u2014': '--', # Em dash
            '\u00a0': ' ',  # Non-breaking space
            '\r': '',       # Carriage return
            '#': '',        # Hash
            '@': '',        # At sign
            '*': '',        # Asterisk
            '&': 'and',     # Ampersand
            '<': 'less than', # Less than
            '>': 'greater than', # Greater than
            '|': '',        # Pipe
            '\\': '',       # Backslash
        }

        for char, replacement in replacements.items():
            text = text.replace(char, replacement)

        # Remove other control characters
        text = ''.join(ch for ch in text if ch >= ' ' or ch in ['\n', '\t'])

        return text


    def combine_inputs(self, contract):
        """Combines contract file content with any text messages"""
        combined_parts = []
        
        if contract.file:
            try:
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    combined_parts.append(("DOCUMENT CONTENT:", file_text))
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
        
        if contract.text_message:
            combined_parts.append(("TEXT MESSAGE:", contract.text_message))
            
        return "\n\n".join([f"{header}\n{content}" for header, content in combined_parts])

    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX file"""
        if file_path.lower().endswith('.pdf'):
            return self.extract_from_pdf(file_path)
        elif file_path.lower().endswith('.docx'):
            return self.extract_from_docx(file_path)
        return None

    def extract_from_pdf(self, file_path):
        """Extract text from PDF"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                pdf = PdfReader(file)
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
            return "\n".join(text_content)
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            return None

    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return "\n".join([paragraph.text for paragraph in doc.paragraphs])
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            return None


#Feedback and rating
class ContractRatingView(View):
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    
    def post(self, request, contract_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            data = json.loads(request.body)
            
            rating = data.get('rating')
            feedback = data.get('feedback', '').strip()

            if not rating or not str(rating).isdigit() or int(rating) not in range(1, 6):
                return JsonResponse({
                    'status': 'error',
                    'message': 'Please select a valid rating (1-5)'
                }, status=400)

            # Store feedback
            ContractLearningFeedback.objects.create(
                contract=contract,
                rating=int(rating),
                user_feedback=feedback,
                feedback='',
                original_content=contract.preview_text or '',
                regenerated_content='',
                successful=True
            )

            # Custom messages based on rating
            messages = {
                1: "Thanks for your feedback. We'll work on improving.",
                2: "Thanks for letting us know. We'll strive to do better.",
                3: "Thanks! Your feedback helps us improve.",
                4: "Great! Thanks for your positive feedback!",
                5: "Excellent! We're glad you're satisfied!"
            }

            return JsonResponse({
                'status': 'success',
                'message': messages.get(int(rating), "Thank you for your feedback!")
            })

        except json.JSONDecodeError:
            return JsonResponse({
                'status': 'error',
                'message': 'Invalid data format'
            }, status=400)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
        

# Handle regeneration process
class RegenerateView(View):
    """Handle complete regeneration of analysis"""
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    
    def post(self, request, contract_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            feedback = request.POST.get('feedback', '')
            combined_text = self.combine_inputs(contract)
            
            prompt = f"""
            Regenerate complete contract analysis based on this feedback:
            {feedback}
            
            Consider:
            1. Address user feedback directly
            2. Maintain structured analysis format
            3. Focus on key terms and clauses
            4. Update risk assessments
            
            Original Contract:
            <contract_text>{combined_text[:4000]}</contract_text>
            """
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )
            
            new_analysis = response.choices[0].message.content
            
            # Store new analysis
            formatted_summary = self.format_summary_sections(new_analysis)
            request.session[f'summary_{contract_id}'] = formatted_summary
            cache.set(f'contract_summary_{contract_id}', formatted_summary, timeout=3600)
            
            # Store feedback
            ContractLearningFeedback.objects.create(
                contract=contract,
                feedback=feedback,
                original_content=contract.preview_text,
                regenerated_content=new_analysis,
                successful=True
            )
            
            return JsonResponse({
                'status': 'success',
                'message': 'Analysis regenerated successfully',
                'summary': formatted_summary
            })
            
        except Exception as e:
            logger.error(f"Error in regeneration: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


    def handle_regenerate_all(self, request, contract):
        """
        Handle complete regeneration of analysis including summary and extracted terms.
        This method provides a thorough regeneration of all contract analysis components.
        """
        try:
            # Get combined text from contract
            combined_text = self.combine_inputs(contract)
            if not combined_text:
                raise ValueError("No text could be extracted from contract")

            with transaction.atomic():
                # Store original state for history
                original_summary = request.session.get(f'summary_{contract.id}', {})
                original_terms = list(ExtractedData.objects.filter(contract=contract).values())

                # Generate new summary with enhanced prompt
                new_summary = self.generate_initial_summary(combined_text)

                # Generate new analysis for all terms
                extracted_data = self.extract_and_assess(combined_text, contract.id)

                # Update database records
                ExtractedData.objects.filter(contract=contract).delete()

                # Create new term records
                if 'terms' in extracted_data:
                    for term in extracted_data['terms']:
                        ExtractedData.objects.create(
                            contract=contract,
                            term=term.get('term', ''),
                            description=term.get('description', ''),
                            risk=term.get('risk', 'LOW'),
                            compliance=term.get('compliance', 'COMPLIANT'),
                            category=term.get('category', 'general_terms'),
                            annotations=json.dumps({
                                'analysis_date': timezone.now().isoformat(),
                                'confidence_score': 0.8,
                                'source': 'ai_extraction_regenerate'
                            })
                        )

                # Store new summary in session and cache
                request.session[f'summary_{contract.id}'] = new_summary
                cache.set(f'contract_summary_{contract.id}', new_summary, timeout=3600)

                # Store regeneration history
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback="Complete regeneration of analysis and terms",
                    original_content=json.dumps({
                        'summary': original_summary,
                        'terms': original_terms
                    }),
                    regenerated_content=json.dumps({
                        'summary': new_summary,
                        'terms': extracted_data.get('terms', [])
                    }),
                    successful=True
                )

                return JsonResponse({
                    'status': 'success',
                    'message': 'Analysis and terms regenerated successfully'
                })

        except Exception as e:
            logger.error(f"Error in regenerate all: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

        

# Handle Editing of the section within  a category
class SectionEditView(View):
    def post(self, request, contract_id, section_key):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            data = json.loads(request.body)
            content = data.get('content')
            
            if not content:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Content is required'
                }, status=400)

            # Get existing summary from session
            summary = request.session.get(f'summary_{contract_id}', {})
            
            # Create the section if it doesn't exist
            if not isinstance(summary, dict):
                summary = {}
            
            if section_key not in summary:
                summary[section_key] = {}
            
            # Update the content
            if isinstance(summary[section_key], dict):
                summary[section_key]['content'] = content
            else:
                summary[section_key] = {'content': content}

            # Save back to session
            request.session[f'summary_{contract_id}'] = summary
            
            return JsonResponse({
                'status': 'success',
                'message': 'Section updated successfully'
            })
            
        except Exception as e:
            logger.error(f"Error in section edit: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
        


# SectionRedo
class SectionRedoView(View):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)
    
    def combine_inputs(self, contract):
        """Combine contract data into a unified text block."""
        extracted_texts = ExtractedData.objects.filter(contract=contract).values_list('description', flat=True)
        return "\n".join(extracted_texts)
    
    def post(self, request, contract_id, section_key):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            combined_text = self.combine_inputs(contract)  # Use combine_inputs to gather data

            # Create specific prompt for this section
            prompt = f"""
            Please regenerate the {section_key.replace('_', ' ').title()} section.
            Focus on providing fresh insights and analysis.
            
            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )

            new_content = response.choices[0].message.content
            
            # Update session
            summary = request.session.get(f'summary_{contract_id}', {})
            if not isinstance(summary, dict):
                summary = {}
            
            summary[section_key] = {'content': new_content}
            request.session[f'summary_{contract_id}'] = summary

            return JsonResponse({
                'status': 'success',
                'content': new_content
            })

        except Exception as e:
            logger.error(f"Error redoing section: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)



class TermEditView(View):
    def post(self, request, contract_id, term_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            term = get_object_or_404(ExtractedData, id=term_id, contract=contract)
            
            # Parse JSON data
            try:
                data = json.loads(request.body)
            except json.JSONDecodeError:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Invalid JSON data'
                }, status=400)
            
            # Validate fields
            field_map = {
                'term': 'term',
                'description': 'description',
                'risk': 'risk',
                'compliance': 'compliance'
            }
            
            for field, model_field in field_map.items():
                if field in data:
                    value = data[field]
                    if not value:
                        return JsonResponse({
                            'status': 'error',
                            'message': f'{field} cannot be empty'
                        }, status=400)
                    
                    # Validate specific fields
                    if field == 'risk' and value not in ['HIGH', 'MEDIUM', 'LOW']:
                        return JsonResponse({
                            'status': 'error',
                            'message': 'Invalid risk level'
                        }, status=400)
                    if field == 'compliance' and value not in ['COMPLIANT', 'NON-COMPLIANT']:
                        return JsonResponse({
                            'status': 'error',
                            'message': 'Invalid compliance status'
                        }, status=400)
                    
                    setattr(term, model_field, value)
            
            term.save()
            
            return JsonResponse({
                'status': 'success',
                'term': {
                    'id': term.id,
                    'term': term.term,
                    'description': term.description,
                    'risk': term.risk,
                    'compliance': term.compliance
                }
            })
            
        except (Contract.DoesNotExist, ExtractedData.DoesNotExist):
            return JsonResponse({
                'status': 'error',
                'message': 'Term not found'
            }, status=404)
        except Exception as e:
            logger.error(f"Error in term edit: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


class CategoryRedoView(View):
    """Handle redoing all terms in a category"""
    def post(self, request, contract_id, category):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            combined_text = self.combine_inputs(contract)
            
            prompt = f"""
            Regenerate analysis for all terms in the {category} category.
            For each term provide:
            1. Brief description
            2. Risk assessment (HIGH/MEDIUM/LOW)
            3. Compliance status (COMPLIANT/NON-COMPLIANT)
            
            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )
            
            with transaction.atomic():
                # Store original terms for history
                original_terms = list(ExtractedData.objects.filter(
                    contract=contract,
                    category=category
                ).values())
                
                # Update terms
                terms = ExtractedData.objects.filter(contract=contract, category=category)
                updated_terms = []
                
                for term in terms:
                    term.description = self.extract_description(response.choices[0].message.content)
                    term.risk = self.extract_risk(response.choices[0].message.content)
                    term.compliance = self.extract_compliance(response.choices[0].message.content)
                    term.save()
                    updated_terms.append(model_to_dict(term))
                
                # Store regeneration history
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback=f"Category redone: {category}",
                    original_content=json.dumps(original_terms),
                    regenerated_content=json.dumps(updated_terms),
                    successful=True
                )
            
            return JsonResponse({
                'status': 'success',
                'terms': updated_terms
            })
            
        except Exception as e:
            logger.error(f"Error in category redo: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


    
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []

        if contract.file:
            try:
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    combined_parts.append(("DOCUMENT CONTENT:", file_text))
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")

        return "\n\n".join([f"{header}\n{content}" for header, content in combined_parts])

    def extract_file_content(self, file_path):
        if file_path.lower().endswith('.pdf'):
            return self.extract_from_pdf(file_path)
        elif file_path.lower().endswith('.docx'):
            return self.extract_from_docx(file_path)
        return None

    def extract_from_pdf(self, file_path):
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                pdf = PdfReader(file)
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
            return "\n".join(text_content)
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            return None

    def extract_from_docx(self, file_path):
        try:
            doc = DocxDocument(file_path)
            return "\n".join([paragraph.text for paragraph in doc.paragraphs])
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            return None
        

 
class ContractAnalyticsView(TemplateView):
    template_name = 'contracts/analytics.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            # Get filter parameters with defaults
            time_range = self.request.GET.get('time_range', '7')  # Default to 7 days
            current_date = timezone.now()
            start_date = current_date - timezone.timedelta(days=int(time_range))
            
            # Get basic metrics
            total_contracts = Contract.objects.count()
            completed_contracts = Contract.objects.filter(status='completed').count()
            pending_contracts = Contract.objects.filter(status='pending').count()
            
            # Get extracted data for analytics within time range
            extracted_data = ExtractedData.objects.filter(
                contract__uploaded_at__range=[start_date, current_date]
            )
            total_terms = extracted_data.count()

            # Calculate metrics for each risk category
            risk_metrics = {
                'HIGH': extracted_data.filter(risk='HIGH').count(),
                'MEDIUM': extracted_data.filter(risk='MEDIUM').count(),
                'LOW': extracted_data.filter(risk='LOW').count()
            }

            # Calculate compliance metrics
            compliance_metrics = {
                'COMPLIANT': extracted_data.filter(compliance='COMPLIANT').count(),
                'NON_COMPLIANT': extracted_data.filter(compliance='NON-COMPLIANT').count()
            }

            # Calculate compliance rate
            total_reviewed = compliance_metrics['COMPLIANT'] + compliance_metrics['NON_COMPLIANT']
            compliance_rate = (compliance_metrics['COMPLIANT'] / total_reviewed * 100) if total_reviewed > 0 else 0

            # Generate risk chart data
            risk_chart_data = {
                'HIGH': risk_metrics['HIGH'],
                'MEDIUM': risk_metrics['MEDIUM'],
                'LOW': risk_metrics['LOW']
            }

            # Log risk chart data for debugging
            logger.debug(f"Risk chart data: {risk_chart_data}")

            # Generate compliance trend data
            compliance_trend = (
                ExtractedData.objects
                .filter(contract__uploaded_at__range=[start_date, current_date])
                .annotate(date=TruncDate('contract__uploaded_at'))
                .values('date')
                .annotate(
                    total=Count('id'),
                    compliant=Count('id', filter=Q(compliance='COMPLIANT')),
                    compliance_rate=Cast(
                        Cast(Count('id', filter=Q(compliance='COMPLIANT')), models.FloatField()) * 100 /
                        Cast(Count('id'), models.FloatField()),
                        models.FloatField()
                    )
                )
                .order_by('date')
            )

            # Format compliance trend data for Chart.js
            compliance_trend_data = {
                'labels': [entry['date'].strftime('%Y-%m-%d') for entry in compliance_trend],
                'datasets': [{
                    'label': 'Compliance Rate',
                    'data': [entry['compliance_rate'] for entry in compliance_trend],
                    'borderColor': 'rgba(13, 110, 253, 0.8)',
                    'backgroundColor': 'rgba(13, 110, 253, 0.1)',
                    'tension': 0.4,
                    'fill': True
                }]
            }

            # Calculate category distribution with full metrics
            category_data = []
            for category, _ in CATEGORY_CHOICES:
                category_terms = extracted_data.filter(category=category)
                total_cat_terms = category_terms.count()
                if total_cat_terms > 0:
                    category_data.append({
                        'category': category.replace('_', ' ').title(),
                        'count': total_cat_terms,
                        'high_risk': category_terms.filter(risk='HIGH').count(),
                        'non_compliant': category_terms.filter(compliance='NON-COMPLIANT').count(),
                        'percentage': (total_cat_terms / total_terms * 100) if total_terms > 0 else 0
                    })

            # Get term frequency data with risk and compliance info
            term_data = list(extracted_data.values('term')
                           .annotate(
                               count=Count('id'),
                               risk=F('risk'),
                               compliance=F('compliance')
                           )
                           .values('term', 'count', 'risk', 'compliance')
                           .order_by('-count')[:10])

            # Add percentage to term data
            for term in term_data:
                term['percentage'] = (term['count'] / total_terms * 100) if total_terms > 0 else 0
                # Ensure term has a valid risk value
                if not term.get('risk'):
                    term['risk'] = 'LOW'
                # Ensure term has valid compliance value
                if not term.get('compliance'):
                    term['compliance'] = 'COMPLIANT'
            
            # Log term data for debugging
            logger.debug(f"Term data: {term_data}")

            # Get recent analytics entries
            recent_analytics = ContractAnalytics.objects.annotate(
                name=Concat(Value('Analytics Report '), Cast('id', CharField())),
                date_extracted=F('created_at')
            ).values('id', 'name', 'date_extracted').order_by('-date_extracted')[:10]

            # Update context with all calculated data
            context.update({
                'recent_analytics': recent_analytics,
                'total_contracts': total_contracts,
                'completed_contracts': completed_contracts,
                'pending_contracts': pending_contracts,
                'compliance_rate': compliance_rate,
                'time_range': time_range,
                'metrics': {
                    'total_contracts': total_contracts,
                    'completed_contracts': completed_contracts,
                    'pending_contracts': pending_contracts,
                    'high_risk_terms': risk_metrics['HIGH'],
                    'medium_risk_terms': risk_metrics['MEDIUM'],
                    'low_risk_terms': risk_metrics['LOW'],
                    'high_risk_percentage': (risk_metrics['HIGH'] / total_terms * 100) if total_terms > 0 else 0,
                    'medium_risk_percentage': (risk_metrics['MEDIUM'] / total_terms * 100) if total_terms > 0 else 0,
                    'low_risk_percentage': (risk_metrics['LOW'] / total_terms * 100) if total_terms > 0 else 0,
                    'compliance_rate': compliance_rate
                },
                'chart_data': {
                    'risk_distribution': json.dumps(risk_chart_data),
                    'compliance_trend': json.dumps(compliance_trend_data)
                },
                'category_data': category_data,
                'term_data': term_data
            })

            return context
            
        except Exception as e:
            logger.error(f"Error in analytics view: {str(e)}", exc_info=True)
            return self.get_error_context()

    def get_error_context(self):
        """Return empty context for error cases"""
        return {
            'total_contracts': 0,
            'completed_contracts': 0,
            'pending_contracts': 0,
            'compliance_rate': 0,
            'metrics': {
                'high_risk_terms': 0,
                'medium_risk_terms': 0,
                'low_risk_terms': 0,
                'high_risk_percentage': 0,
                'medium_risk_percentage': 0,
                'low_risk_percentage': 0,
                'compliance_rate': 0
            },
            'chart_data': {
                'risk_distribution': json.dumps({
                    'labels': ['High Risk', 'Medium Risk', 'Low Risk'],
                    'datasets': [{'data': [0, 0, 0], 'backgroundColor': []}]
                }),
                'compliance_trend': json.dumps({
                    'labels': [],
                    'datasets': [{'data': [], 'label': 'Compliance Rate'}]
                })
            },
            'category_data': [],
            'term_data': []
        }

    def post(self, request, *args, **kwargs):
        """Handle deletion of analytics entries"""
        try:
            analytics_id = request.POST.get('id')
            if analytics_id:
                analytics = ContractAnalytics.objects.get(id=analytics_id)
                analytics.delete()
                messages.success(request, "Analytics entry deleted successfully")
            return redirect('pages:contract_analytics')
        except ContractAnalytics.DoesNotExist:
            messages.error(request, "Analytics entry not found")
            return redirect('pages:contract_analytics')
        except Exception as e:
            logger.error(f"Error deleting analytics: {str(e)}")
            messages.error(request, f"Error deleting analytics: {str(e)}")
            return redirect('pages:contract_analytics')

    def get(self, request, *args, **kwargs):
        """Handle viewing individual analytics entries and exports"""
        if request.GET.get('export'):
            return self.export_analytics(request.GET.get('export'))
        return super().get(request, *args, **kwargs)

    def export_analytics(self, export_format):
        """Handle analytics data export"""
        try:
            data = self.get_context_data()
            
            if export_format == 'excel':
                response = HttpResponse(
                    content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                )
                response['Content-Disposition'] = 'attachment; filename="analytics_report.xlsx"'
                
                wb = Workbook()
                ws = wb.active
                ws.title = "Analytics Report"
                
                # Add summary data
                ws.append(['Contract Analytics Report'])
                ws.append(['Generated Date', timezone.now().strftime('%Y-%m-%d %H:%M:%S')])
                ws.append([])
                
                # Add metrics
                ws.append(['Metrics'])
                for key, value in data['metrics'].items():
                    ws.append([key.replace('_', ' ').title(), value])
                
                wb.save(response)
                return response
                
            elif export_format == 'csv':
                response = HttpResponse(content_type='text/csv')
                response['Content-Disposition'] = 'attachment; filename="analytics_report.csv"'
                
                writer = csv.writer(response)
                writer.writerow(['Contract Analytics Report'])
                writer.writerow(['Generated Date', timezone.now().strftime('%Y-%m-%d %H:%M:%S')])
                writer.writerow([])
                
                # Write metrics
                writer.writerow(['Metrics'])
                for key, value in data['metrics'].items():
                    writer.writerow([key.replace('_', ' ').title(), value])
                
                return response
            
            else:
                raise ValueError(f"Unsupported export format: {export_format}")
                
        except Exception as e:
            logger.error(f"Error exporting analytics: {str(e)}")
            messages.error(self.request, f"Error exporting analytics: {str(e)}")
            return redirect('pages:contract_analytics')
        

 
# Handling contract statistics
class ContractStatisticsView(View):
    """Handles file statistics, AI model statistics, and extraction statistics in a single class."""

    def get_file_statistics(self, contract):
        """Retrieve file-related statistics from FileStatistics model."""
        file_stats = contract.file_statistics
        if not file_stats:
            return {}

        return {
            'file_name': file_stats.file_name,
            'file_size': file_stats.file_size,
            'uploaded_at': file_stats.uploaded_at,
            'status': file_stats.status,
            'completion_percentage': file_stats.completion_percentage
        }

    def get_ai_model_statistics(self, contract):
        """Retrieve AI model usage statistics."""
        analytics = ContractAnalytics.objects.filter(contract=contract).first()
        if analytics:
            return {
                'model': analytics.model_name,
                'version': analytics.model_version,
                'total_tokens': analytics.total_tokens,
                'total_requests': analytics.total_requests,
                'last_updated': analytics.last_updated
            }
        return {}

    def get_extraction_statistics(self, contract):
        """Retrieve extraction statistics, including categorized data counts."""
        extraction_stats = ExtractedData.objects.filter(contract=contract)
        total_items = extraction_stats.count()
        categories_count = extraction_stats.values('category').distinct().count()
        items_per_category = list(extraction_stats.values('category').annotate(count=Count('id')))

        return {
            'total_items': total_items,
            'categories_count': categories_count,
            'items_per_category': items_per_category
        }

    def get(self, request, contract_id):
        """Handle GET request and return all relevant statistics."""
        contract = get_object_or_404(Contract, id=contract_id)

        response_data = {
            'file_statistics': self.get_file_statistics(contract),
            'ai_model_statistics': self.get_ai_model_statistics(contract),
            'extraction_statistics': self.get_extraction_statistics(contract),
        }

        return JsonResponse(response_data)

class ContractStatusView(View):
    """Checks if a contract exists and has a valid status and readiness for step 2"""
    
    def get(self, request, contract_id):
        try:
            # Check if contract exists
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Check if file exists
            if not contract.file or not os.path.exists(contract.file.path):
                return JsonResponse({
                    'status': 'error',
                    'message': 'Contract file not found. Please upload the file again.',
                    'contract_status': 'failed',
                    'ready_for_step2': False
                }, status=400)
            
            # Determine if contract is ready for step 2
            # Contract must be completed and have extracted data
            extracted_data = ExtractedData.objects.filter(contract=contract).exists()
            ready_for_step2 = contract.status == 'completed' and extracted_data
            
            # Calculate processing percentage
            processing_percentage = 100 if ready_for_step2 else self._calculate_processing_percentage(contract)
            
            # Return successful response with contract status and readiness information
            return JsonResponse({
                'status': 'success',
                'contract_status': contract.status,
                'file_exists': True,
                'file_name': contract.file_name,
                'ready_for_step2': ready_for_step2,
                'processing_percentage': processing_percentage,
                'message': 'Contract is ready for step 2' if ready_for_step2 else 'Contract is still processing'
            })
            
        except Contract.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Contract not found. Please upload a file.',
                'contract_status': 'failed',
                'ready_for_step2': False
            }, status=404)
        except Exception as e:
            logger.error(f"Error checking contract status: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': 'An error occurred while checking the contract status.',
                'contract_status': 'failed',
                'ready_for_step2': False
            }, status=500)
    
    def _calculate_processing_percentage(self, contract):
        """
        Calculate the processing percentage based on contract state
        """
        if contract.status == 'pending':
            return 10
        elif contract.status == 'processing':
            # Check for specific processing stages
            extracted_data = ExtractedData.objects.filter(contract=contract)
            
            if extracted_data.exists():
                # Calculate percentage based on number of extracted items
                total_items = contract.processed_terms_count or 100  # Default to 100 if not set
                current_items = extracted_data.count()
                return min(90, int((current_items / total_items) * 100))
            
            # Default processing percentage
            return 50
        elif contract.status == 'completed':
            return 100
        elif contract.status == 'failed':
            return 0
        else:
            return 25  # Default percentage for unknown status




    def post(self, request):
        try:
            # Get the company name from the request
            data = json.loads(request.body)
            company_name = data.get('company_name')
            
            if not company_name:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Company name is required'
                }, status=400)
            
            # Call the Perplexity API
            perplexity_response = self.call_perplexity_api(company_name)
            
            return JsonResponse({
                'status': 'success',
                'choices': perplexity_response.get('choices', []),
                'response': perplexity_response.get('choices', [{}])[0].get('message', {}).get('content', '')
            })
            
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
    
    def call_perplexity_api(self, company_name):
        """Call the Perplexity AI API to get company information."""
        url = "https://api.perplexity.ai/chat/completions"
        
        payload = {
            "temperature": 0.2,
            "top_p": 0.9,
            "return_images": False,
            "return_related_questions": False,
            "top_k": 0,
            "stream": False,
            "presence_penalty": 0,
            "frequency_penalty": 1,
            "model": "sonar",
            "messages": [
                {
                    "content": f"Compile information about company: {company_name}",
                    "role": "user"
                },
                {
                    "role": "system",
                    "content": "you're c-suite researcher paid to obtain financial and other information about the mentioned company - financial, dates, important persons, stock info - for procurement and C-suite"
                }
            ]
        }
        
        headers = {
            "Authorization": "Bearer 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",
            "Content-Type": "application/json"
        }
        
        response = requests.post(url, json=payload, headers=headers)
        
        # Check for successful response
        if response.status_code == 200:
            return response.json()
        else:
            raise Exception(f"Perplexity API error: {response.status_code} - {response.text}")

class RecentContractsView(ListView):
    model = Contract
    template_name = 'contracts/recent_contracts.html'
    context_object_name = 'contracts'
    paginate_by = 10

    def get_queryset(self):
        if self.request.user.is_authenticated and not self.request.session.get('is_trial_session'):
            return Contract.objects.filter(user=self.request.user).order_by('-uploaded_at')
        return Contract.objects.none()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.is_authenticated and not self.request.session.get('is_trial_session'):
            context['total_contracts'] = Contract.objects.filter(user=self.request.user).count()
            context['completed_count'] = Contract.objects.filter(user=self.request.user, status='completed').count()
        
       
#Contract Extraction        
class ContractExtractionView(View):
    """Handles contract extraction, multi-step processing for deliverables, clauses, and summary review."""

    template_name_step1 = 'contracts/extraction_step1.html'
    template_name_step2 = 'contracts/extraction_step2.html'

    def serialize_for_session(self, obj):
        """Helper to make objects session-friendly"""
        if isinstance(obj, dict):
            return {k: self.serialize_for_session(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self.serialize_for_session(item) for item in obj]
        elif isinstance(obj, (datetime, date)):
            return obj.isoformat()
        elif hasattr(obj, '_asdict'):
            return self.serialize_for_session(obj._asdict())
        elif isinstance(obj, (int, float, str, bool, type(None))):
            return obj
        else:
            return str(obj)
    
    def save_partner_info_to_db(self, contract, partner_info):
        """Save partner info to database for persistence"""
        try:
            # Create or update a ContractClause for partner info
            clause, created = ContractClause.objects.update_or_create(
                contract=contract,
                title='Partner Information',
                defaults={
                    'clause_type': 'standard',
                    'content': json.dumps(partner_info),
                    'contractual_parties': partner_info.get('company_name', '')
                }
            )
            return clause
        except Exception as e:
            logger.error(f"Error saving partner info to DB: {str(e)}")
            return None

    def save_deliverables_to_db(self, contract, deliverables):
        """Save deliverables to database for persistence"""
        try:
            for deliverable in deliverables:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='standard',
                    title=deliverable.get('title', 'Unnamed Deliverable'),
                    content=deliverable.get('description', ''),
                    key_deliverables={
                        'items': [deliverable],
                        'status': 'pending'
                    }
                )
            return True
        except Exception as e:
            logger.error(f"Error saving deliverables to DB: {str(e)}")
            return False

    def save_clauses_to_db(self, contract, standard_clauses, advanced_clauses):
        """Save clauses to database for persistence"""
        try:
            # Save standard clauses
            for clause in standard_clauses:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='standard',
                    title=clause.get('title', 'Unnamed Clause'),
                    content=clause.get('content', ''),
                    payment_term=clause.get('payment_term'),
                    start_date=clause.get('start_date'),
                    end_date=clause.get('end_date'),
                    contractual_parties=clause.get('contractual_parties'),
                    key_deliverables=clause.get('key_deliverables', {})
                )
            
            # Save advanced clauses
            for clause in advanced_clauses:
                ContractClause.objects.create(
                    contract=contract,
                    clause_type='advanced',
                    title=clause.get('title', 'Unnamed Clause'),
                    content=clause.get('content', ''),
                    minimum_commitment=clause.get('minimum_commitment'),
                    volume_discounts=clause.get('volume_discounts'),
                    governing_law=clause.get('governing_law')
                )
            return True
        except Exception as e:
            logger.error(f"Error saving clauses to DB: {str(e)}")
            return False
                    

    def get(self, request, contract_id):
        contract = get_object_or_404(Contract, id=contract_id)
        step = request.GET.get('step', '1')
    
        try:
            context = {
                'contract': contract,
                'CONTRACT_ID': contract_id  
            }
            combined_text = self.combine_inputs(contract)
            if not combined_text:
                raise Exception("No text could be extracted from the contract")
    
            if step == '1':
                # Extract partner information from the actual contract text
                partner_info = self.extract_partner_info(combined_text)
                context.update({'partner_info': partner_info})
    
                # Store partner info in session with serialization
                request.session[f'partner_info_{contract_id}'] = self.serialize_for_session(partner_info)
                
                # Also save to database for persistence across steps
                self.save_partner_info_to_db(contract, partner_info)
    
                # Extract deliverables with enhanced focus
                deliverables = self.extract_deliverables(combined_text, contract_id)
                
                # Store deliverables in session with serialization
                request.session[f'deliverables_{contract_id}'] = self.serialize_for_session(deliverables)
                
                # Also save deliverables to database
                self.save_deliverables_to_db(contract, deliverables)
    
                # Extract standard clauses without duplication
                standard_clauses = []
                payment_term_added = False
    
                raw_clauses = self.extract_standard_clauses(combined_text)
    
                for clause in raw_clauses:
                    # Skip if this is a duplicate payment term
                    if 'payment' in clause.get('title', '').lower():
                        if not payment_term_added:
                            standard_clauses.append(clause)
                            payment_term_added = True
                        continue  # Skip duplicate payment terms
                    standard_clauses.append(clause)
    
                # Extract advanced clauses
                advanced_clauses = self.extract_advanced_clauses(combined_text)
    
                # Store clauses in session with serialization
                request.session[f'standard_clauses_{contract_id}'] = self.serialize_for_session(standard_clauses)
                request.session[f'advanced_clauses_{contract_id}'] = self.serialize_for_session(advanced_clauses)
                
                # Also save both types of clauses to database
                self.save_clauses_to_db(contract, standard_clauses, advanced_clauses)
    
                context.update({
                    'partner_info': partner_info,
                    'deliverables': deliverables,
                    'standard_clauses': standard_clauses,
                    'advanced_clauses': advanced_clauses
                })
    
                return render(request, self.template_name_step1, context)
        
            # Step 2: Generate or Fetch Summary and Extracted Data
            elif step == '2':
                try:
                    # First check if we have any extracted data
                    extracted_data = ExtractedData.objects.filter(contract=contract)

                    # Get or create file statistics
                    file_stats, created = FileStatistics.objects.get_or_create(
                        contract=contract,
                        defaults={
                            'file_name': contract.file_name,
                            'file_size': contract.file_size,
                            'status': contract.status
                        }
                    )

                    # Update file statistics
                    file_stats.update_completion_stats()

                    # Get AI model stats from analytics
                    analytics = ContractAnalytics.objects.filter(contract=contract).first()
                    ai_stats = {}
                    if analytics:
                        ai_stats = {
                            'model': analytics.model_name,
                            'version': analytics.model_version,
                            'total_tokens': analytics.total_tokens,
                            'total_requests': analytics.total_requests,
                            'average_response_time': analytics.average_response_time
                        }

                    # Calculate extraction statistics
                    total_items = extracted_data.count()
                    categories_count = extracted_data.values('category').distinct().count()
                    
                    # Get items per category with proper formatting
                    items_per_category = []
                    for category, _ in CATEGORY_CHOICES:
                        count = extracted_data.filter(category=category).count()
                        if count > 0:
                            items_per_category.append({
                                'category': category.replace('_', ' '),
                                'count': count
                            })

                    # Calculate completion stats
                    extracted_data = ExtractedData.objects.filter(contract=contract)
                    total_items = extracted_data.count()
                    completed_items = extracted_data.filter(
                        Q(risk__isnull=False) & 
                        Q(compliance__isnull=False) & 
                        Q(description__isnull=False)
                    ).count()

                    completion_percentage = (completed_items / total_items * 100) if total_items > 0 else 0        

                    # Update extraction stats
                    extraction_stats = {
                        'total_items': total_items,
                        'categories_count': extracted_data.values('category').distinct().count(),
                        'items_per_category': items_per_category,
                        'successful_extractions': completed_items,
                        'failed_extractions': total_items - completed_items,
                        'extraction_duration': file_stats.extraction_duration,
                        'completion_percentage': completion_percentage
                    }

                    # If no extracted data exists, extract and save it
                    if not extracted_data.exists():
                        # Extract data using existing extract_and_assess method
                        analysis_result = self.extract_and_assess(combined_text, contract.id)

                        # Store the extracted terms
                        if 'terms' in analysis_result:
                            for term_data in analysis_result['terms']:
                                ExtractedData.objects.create(
                                    contract=contract,
                                    term=term_data.get('term', ''),
                                    description=term_data.get('description', ''),
                                    risk=term_data.get('risk', 'LOW'),
                                    compliance=term_data.get('compliance', 'COMPLIANT'),
                                    category=term_data.get('category', 'document_identification')
                                )

                        # Update statistics after extraction
                        total_items = extracted_data.count()
                        categories_count = extracted_data.values('category').distinct().count()
                        
                        # Recalculate items per category
                        items_per_category = []
                        for category, _ in CATEGORY_CHOICES:
                            count = extracted_data.filter(category=category).count()
                            if count > 0:
                                items_per_category.append({
                                    'category': category.replace('_', ' '),
                                    'count': count
                                })

                        extraction_stats.update({
                            'total_items': total_items,
                            'categories_count': categories_count,
                            'items_per_category': items_per_category
                        })

                    # Get or generate summary
                    if step == '2':
                         
                        summary = cache.get(f'contract_summary_{contract_id}')
                        if not summary:
                            summary = request.session.get(f'summary_{contract_id}')
                            if not summary:
                                combined_text = self.combine_inputs(contract)
                                summary = self.generate_initial_summary(combined_text)
                                if summary:
                                    cache.set(f'contract_summary_{contract_id}', summary, timeout=3600)
                                    request.session[f'summary_{contract_id}'] = summary

                    # Get the categorized terms
                    categorized_terms = self.organize_terms_by_category(
                        extracted_data.values(
                            'id', 'term', 'description', 'risk', 'compliance', 'category'
                        )
                    )

                    # Update context with all data including statistics
                    context.update({
                        'summary_sections': {
                            'executive_summary': {'title': 'Executive Summary', 'content': summary.get('executive_summary', '')},
                            'key_clauses': {'title': 'Key Clauses and Terms', 'content': summary.get('key_clauses', '')},
                            'financial_obligations': {'title': 'Financial Obligations', 'content': summary.get('financial_obligations', '')},
                            'risk_factors': {'title': 'Risk Factors', 'content': summary.get('risk_factors', '')},
                            'compliance_requirements': {'title': 'Compliance Requirements', 'content': summary.get('compliance_requirements', '')},
                            'important_deadlines': {'title': 'Important Deadlines', 'content': summary.get('important_deadlines', '')},
                            'recommendations': {'title': 'Recommendations', 'content': summary.get('recommendations', '')}
                        },
                        'categorized_terms': categorized_terms,
                        'has_data': True,
                        'total_terms': total_items,
                        'risk_distribution': {
                            'HIGH': extracted_data.filter(risk='HIGH').count(),
                            'MEDIUM': extracted_data.filter(risk='MEDIUM').count(),
                            'LOW': extracted_data.filter(risk='LOW').count()
                        },
                        'compliance_distribution': {
                            'COMPLIANT': extracted_data.filter(compliance='COMPLIANT').count(),
                            'NON-COMPLIANT': extracted_data.filter(compliance='NON-COMPLIANT').count()
                        },
                        # Include all statistics in context
                        'file_statistics': file_stats,
                        'ai_stats': ai_stats,
                        'extraction_stats': extraction_stats,
                        # Add contract clauses for reference
                        'standard_clauses': ContractClause.objects.filter(contract=contract, clause_type='standard'),
                        'advanced_clauses': ContractClause.objects.filter(contract=contract, clause_type='advanced'),
                        # Add deliverables
                        'deliverables': ContractClause.objects.filter(contract=contract, key_deliverables__isnull=False)
                    })

                    # Update contract status
                    contract.status = 'completed'
                    contract.save()

                    # Log the data for debugging
                    logger.info(f"Contract {contract_id} processing completed")
                    logger.info(f"Total terms extracted: {total_items}")
                    logger.info(f"Categories populated: {list(categorized_terms.keys())}")

                    return render(request, self.template_name_step2, context)

                except Exception as e:
                    logger.error(f"Error in step 2 processing: {str(e)}", exc_info=True)
                    raise

        except Exception as e:
            logger.error(f"Error in contract extraction: {str(e)}", exc_info=True)
            return render(request, 'contracts/error.html', {'error': str(e)})
        
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all pafrts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    



    def post(self, request, contract_id):
        contract = get_object_or_404(Contract, id=contract_id)
        action = request.POST.get('action', '')

        try:
            with transaction.atomic():
                # Handle regenerate and extract actions
                if action in ['extract', 'regenerate']:
                    combined_text = self.combine_inputs(contract)
                    if not combined_text:
                        return JsonResponse({'status': 'error', 'message': "No text extracted"}, status=400)

                    # Generate summary first
                    summary = self.generate_initial_summary(combined_text)
                    if not summary:
                        return JsonResponse({'status': 'error', 'message': "Failed to generate summary"}, status=400)

                    extracted_data = self.extract_and_assess(combined_text, contract_id)
                    deliverables = self.extract_deliverables(combined_text, contract_id)

                    # Clear existing data with checks
                    ExtractedData.objects.filter(contract=contract).delete()
                    ContractClause.objects.filter(contract=contract).delete()

                    # Store summary sections
                    formatted_summary = {
                        'executive_summary': {'title': 'Executive Summary', 'content': summary.get('executive_summary', '')},
                        'key_clauses': {'title': 'Key Clauses and Terms', 'content': summary.get('key_clauses', '')},
                        'financial_obligations': {'title': 'Financial Obligations', 'content': summary.get('financial_obligations', '')},
                        'risk_factors': {'title': 'Risk Factors', 'content': summary.get('risk_factors', '')},
                        'compliance_requirements': {'title': 'Compliance Requirements', 'content': summary.get('compliance_requirements', '')},
                        'important_deadlines': {'title': 'Important Deadlines', 'content': summary.get('important_deadlines', '')},
                        'recommendations': {'title': 'Recommendations', 'content': summary.get('recommendations', '')}
                    }

                    # Store in both cache and session
                    cache.set(f'contract_summary_{contract_id}', formatted_summary, timeout=3600)
                    request.session[f'summary_{contract_id}'] = formatted_summary

                    # Store extracted terms with better validation
                    if 'terms' in extracted_data and isinstance(extracted_data['terms'], (list, tuple)):
                        for term in extracted_data['terms']:
                            if isinstance(term, dict):
                                # Add error handling for term creation
                                try:
                                    ExtractedData.objects.create(
                                        contract=contract,
                                        term=term.get('term', ''),
                                        description=term.get('description', 'No description available'),
                                        risk=term.get('risk', 'LOW').upper(),
                                        compliance=term.get('compliance', 'COMPLIANT').upper(),
                                        category=term.get('category', 'document_identification'),
                                        annotations=json.dumps({
                                            'analysis_date': timezone.now().isoformat(),
                                            'confidence_score': 0.8,
                                            'source': 'ai_extraction'
                                        })
                                    )
                                except Exception as e:
                                    logger.error(f"Error creating term: {str(e)}")
                                    continue

                    # Store deliverables with validation
                    if deliverables and isinstance(deliverables, (list, tuple)):
                        for deliverable in deliverables:
                            if isinstance(deliverable, dict):
                                ContractClause.objects.create(
                                    contract=contract,
                                    clause_type='standard',
                                    title=deliverable.get('title', ''),
                                    content=deliverable.get('description', ''),
                                    key_deliverables={'items': [deliverable]}
                                )

                    # Update contract status
                    contract.status = 'completed'
                    contract.save()

                    # Store in session with validation
                    if isinstance(extracted_data, dict) and 'terms' in extracted_data:
                        request.session[f'extracted_items_{contract_id}'] = extracted_data['terms']

                    return JsonResponse({'status': 'success', 'message': 'Extraction completed'})

                # Handle redo all terms action with improved error handling
                elif action == 'redo_all_terms':
                    terms = ExtractedData.objects.filter(contract=contract)
                    combined_text = self.combine_inputs(contract)

                    if not terms.exists():
                        return JsonResponse({'status': 'error', 'message': 'No terms found to redo'}, status=404)

                    if not combined_text:
                        return JsonResponse({'status': 'error', 'message': 'Failed to extract contract text'}, status=400)

                    updated_terms = []
                    for term in terms:
                        try:
                            processed_term = self.process_term_response(
                                combined_text, 
                                term.term, 
                                term.category
                            )
                            if processed_term:
                                term.description = processed_term.get('description', term.description)
                                term.risk = processed_term.get('risk', term.risk)
                                term.compliance = processed_term.get('compliance', term.compliance)
                                term.save()
                                updated_terms.append(model_to_dict(term))
                        except Exception as e:
                            logger.error(f"Error processing term {term.id}: {str(e)}")
                            continue

                    return JsonResponse({
                        'status': 'success',
                        'message': 'All terms regenerated successfully',
                        'terms': updated_terms
                    })

                # Redo term with improved validation
                elif action == 'redo_term':
                    try:
                        term_id = request.POST.get('term_id')
                        if not term_id:
                            return JsonResponse({'status': 'error', 'message': 'Term ID is required'}, status=400)

                        term = ExtractedData.objects.get(id=term_id, contract=contract)
                        combined_text = self.combine_inputs(contract)

                        if not combined_text:
                            return JsonResponse({'status': 'error', 'message': 'Failed to extract contract text'}, status=400)

                        prompt = f"""
                        Regenerate analysis for this term:
                        Term: {term.term}
                        Category: {term.category}

                        Provide:
                        1. Brief description (2-3 sentences)
                        2. Risk assessment (HIGH/MEDIUM/LOW)
                        3. Compliance status (COMPLIANT/NON-COMPLIANT)

                        Contract Text:
                        <contract_text>{combined_text[:2000]}</contract_text>
                        """

                        response = client.chat.completions.create(
                            model="gpt-4o-mini",
                            messages=[
                                {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                                {"role": "user", "content": prompt}
                            ],
                            max_tokens=800,
                            temperature=0.2
                        )

                        new_content = response.choices[0].message.content
                        if not new_content:
                            return JsonResponse({'status': 'error', 'message': 'Failed to generate new content'}, status=500)

                        # Update term with new data and validation
                        term.description = self.extract_description(new_content) or term.description
                        term.risk = self.extract_risk_level(new_content) or term.risk
                        term.compliance = self.extract_compliance_status(new_content) or term.compliance
                        term.save()

                        return JsonResponse({
                            'status': 'success',
                            'term': {
                                'id': term.id,
                                'term': term.term,
                                'description': term.description,
                                'risk': term.risk,
                                'compliance': term.compliance
                            }
                        })

                    except ExtractedData.DoesNotExist:
                        return JsonResponse({'status': 'error', 'message': 'Term not found'}, status=404)
                    except Exception as e:
                        logger.error(f"Error in redo term: {str(e)}")
                        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

                # Handle section edit action with improved validation
                elif action == 'section_edit':
                    section_key = request.POST.get('section_key')
                    content = request.POST.get('content')

                    if not section_key or not content:
                        return JsonResponse({'status': 'error', 'message': 'Missing required fields'}, status=400)

                    summary = request.session.get(f'summary_{contract_id}', {})
                    if not isinstance(summary, dict):
                        summary = {}

                    if section_key not in summary:
                        summary[section_key] = {}

                    if isinstance(summary[section_key], dict):
                        summary[section_key]['content'] = content
                    else:
                        summary[section_key] = {'content': content}

                    request.session[f'summary_{contract_id}'] = summary
                    return JsonResponse({'status': 'success', 'message': 'Section updated successfully'})

                return JsonResponse({'status': 'error', 'message': f'Unknown action: {action}'})

        except Exception as e:
            logger.error(f"Error in post action {action}: {str(e)}")
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


    def extract_contract_details(self, text):
        try:
            logger.info("Starting contract details extraction")
            logger.debug(f"Input text sample: {text[:200]}...")

            # Log API request
            prompt = f"""
            Extract the following contract details:
            - Contract title/name
            - Company names (all parties)
            - Company addresses
            - Contact information (phone, email)
            - Specific party roles

            Format as exact JSON:
            {
                "company_name": "",
                "company_address": "",
                "phone": "",
                "email": "",
                "role": ""
            }

            Contract Text:
            <contract_text>{text[:2000]}</contract_text>
            """

            logger.info("Making OpenAI API call")
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:2000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            # Log response
            logger.info("Received OpenAI response")
            logger.debug(f"Raw response: {response.choices[0].message.content}")

            # Parse response 
            content = response.choices[0].message.content

            # Attempt to parse as JSON
            try:
                details = json.loads(content)
                logger.info("Successfully parsed JSON response")
            except json.JSONDecodeError:
                logger.warning("Failed to parse JSON, falling back to regex")
                # Fallback to regex parsing
                details = {
                    'company_name': re.search(r'"company_name":\s*"([^"]+)"', content),
                    'company_address': re.search(r'"company_address":\s*"([^"]+)"', content),
                    'phone': re.search(r'"phone":\s*"([^"]+)"', content),
                    'email': re.search(r'"email":\s*"([^"]+)"', content)
                }
                details = {k: v.group(1) if v else "Not found in contract" for k, v in details.items()}

            logger.info(f"Extracted details: {details}")
            return details

        except Exception as e:
            logger.error(f"Error extracting contract details: {str(e)}", exc_info=True)
            return {
                'company_name': "Error extracting company name",
                'company_address': "Error extracting address",
                'phone': "Error extracting phone",
                'email': "Error extracting email"
            }
        
        

    def parse_contract_details(self, content):
        details = {
            'title': '',
            'contract_type': '',
            'parties': '',
            'value': '',
            'duration': ''
        }
    
        lines = content.split('\n')
        current_field = None
    
        for line in lines:
            line = line.strip()
            if ':' in line:
                key, value = line.split(':', 1)
                key = key.lower().strip()
                value = value.strip()

                if 'title' in key:
                    details['title'] = value
                elif 'type' in key:
                    details['contract_type'] = value
                elif 'parties' in key:
                    details['parties'] = value
                elif 'value' in key:
                    details['value'] = value
                elif 'duration' in key:
                    details['duration'] = value
                
        return details  

    
    def organize_terms_by_category(self, extracted_items):
        """Organize extracted terms into categories"""
        categories = {
            'Document Identification': [],
            'Commercial Details': [],
            'Duration Renewals': [],
            'Supplier Compliance': [],
            'Risk Liability': [],
            'Operational Technical': [],
            'Special Considerations': []
        }
    
        category_mapping = {
            'document_identification': 'Document Identification',
            'commercial_details': 'Commercial Details',
            'duration_renewals': 'Duration Renewals',
            'supplier_compliance': 'Supplier Compliance',
            'risk_liability': 'Risk Liability',
            'operational_technical': 'Operational Technical',
            'special_considerations': 'Special Considerations'
        }

        for item in extracted_items:
            logger.debug(f"Processing item: {item}")
            if isinstance(item, dict):
                category = item.get('category', '').lower().replace(' ', '_')
                if category in category_mapping:
                    display_category = category_mapping[category]
                    categories[display_category].append(item)
                    logger.debug(f"Added item to category {display_category}")
    
        return categories
        
       
    def extract_partner_info(self, text):
        """Extract partner information from contract text"""
        try:
            prompt = f"""
            Extract the following partner information from the contract:
            - Company Name
            - Company Address
            - Phone Number
            - Email Address

            Format the response exactly as:
            Company: [name]
            Address: [full address]
            Phone: [phone number]
            Email: [email]

            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \ in your responses.
            Use clean, plain text only.

            Contract Text:
            <contract_text>{text[:2000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:2000])}
                ],
                max_tokens=500,
                temperature=0.3
            )

            content = response.choices[0].message.content

            # Clean the response text
            content = self.clean_text(content)

            # Parse response using regex
            partner_info = {
                'company_name': re.search(r'Company:\s*(.+?)(?:\n|$)', content),
                'address': re.search(r'Address:\s*(.+?)(?:\n|$)', content),
                'phone': re.search(r'Phone:\s*(.+?)(?:\n|$)', content),
                'email': re.search(r'Email:\s*(.+?)(?:\n|$)', content)
            }

            # Clean up extracted data
            partner_info = {
                k: self.clean_text(v.group(1).strip()) if v else 'Not specified'
                for k, v in partner_info.items()
            }

            return partner_info

        except Exception as e:
            logger.error(f"Error extracting partner info: {str(e)}")
            return {
                'company_name': 'Not specified',
                'address': 'Not specified',
                'phone': 'Not specified',
                'email': 'Not specified'
            }
    

    def identify_term_type(self, text):
        """Identifies the type of term from the text"""
        lower_text = text.lower()
        if any(word in lower_text for word in ['payment', 'fee', 'cost', 'price']):
            return "Financial Term"
        elif any(word in lower_text for word in ['terminate', 'termination', 'cancel']):
            return "Termination Clause"
        elif any(word in lower_text for word in ['warrant', 'warranty', 'guarantee']):
            return "Warranty"
        else:
            return "General Term"


#Export data
class ExportDataView(View):
    def get(self, request, contract_id, export_format):
        self.request = request  # Store request object for later use
        try:
            # Log the request for debugging
            logger.info(f"Export request - Contract ID: {contract_id}, Format: {export_format}")

            if export_format == 'null' or not export_format:
                logger.error("Invalid export format specified")
                return JsonResponse({
                    'status': 'error',
                    'message': 'Invalid export format'
                }, status=400)

            contract = get_object_or_404(Contract, id=contract_id)
            logger.info(f"Contract found: {contract.title or contract.file_name}")

            # Get data with detailed logging
            try:
                data = self.gather_all_contract_data(contract)
                logger.info(f"Data gathered successfully, sections: {list(data.keys())}")
            except Exception as data_e:
                logger.error(f"Error gathering data: {str(data_e)}", exc_info=True)
                return JsonResponse({
                    'status': 'error',
                    'message': f'Error gathering data: {str(data_e)}'
                }, status=500)

            # Route to appropriate exporter
            try:
                if export_format == 'docx':
                    logger.info("Starting DOCX export")
                    return self.export_docx(data, contract.file_name)
                elif export_format == 'pdf':
                    logger.info("Starting PDF export")
                    return self.export_pdf(data, contract.file_name)
                elif export_format == 'csv':
                    logger.info("Starting CSV export")
                    return self.export_csv(data, contract.file_name)
                elif export_format == 'json':
                    logger.info("Starting JSON export")
                    return self.export_json(data, contract.file_name)
                else:
                    logger.error(f"Unsupported format: {export_format}")
                    return JsonResponse({
                        'status': 'error',
                        'message': f'Unsupported export format: {export_format}'
                    }, status=400)
            except Exception as export_e:
                logger.error(f"Export error for {export_format}: {str(export_e)}", exc_info=True)
                return JsonResponse({
                    'status': 'error',
                    'message': f'Export error: {str(export_e)}'
                }, status=500)

        except Exception as e:
            logger.error(f"General export error: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    
    def export_docx(self, data, filename):
        doc = Document()
        try:
            # Add title and document properties
            title = doc.add_heading('Contract Analysis Report', 0)
            title.alignment = WD_ALIGN_PARAGRAPH.CENTER

            # Add metadata section with consistent formatting
            doc.add_paragraph(f"Generated on: {data['metadata']['generated_date']}")
            doc.add_paragraph(f"Contract: {data['metadata']['contract_title']}")
            doc.add_paragraph(f"Status: {data['metadata']['status'].title()}")
            doc.add_paragraph()

            # Add Partner Information with better validation
            doc.add_heading('Partner Information', 1)
            partner_table = doc.add_table(rows=4, cols=2)
            partner_table.style = 'Table Grid'

            # Fill partner information table with validated data
            partner_info = data.get('partner_info', {})
            partner_rows = [
                ('Company Name', partner_info.get('company_name', 'Not specified')),
                ('Address', partner_info.get('address', 'Not specified')),
                ('Phone', partner_info.get('phone', 'Not specified')),
                ('Email', partner_info.get('email', 'Not specified'))
            ]

            for i, (label, value) in enumerate(partner_rows):
                row = partner_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = self.clean_text(str(value))

            # Set consistent column widths
            for row in partner_table.rows:
                row.cells[0].width = Pt(150)
                row.cells[1].width = Pt(350)

            doc.add_paragraph()

            # Add Executive Summary and Key Sections with better structure
            for section_key, section in data['summary_sections'].items():
                if section and isinstance(section, dict) and section.get('content'):
                    title_text = section.get('title', section_key.replace('_', ' ').title())
                    doc.add_heading(title_text, 1)
                    doc.add_paragraph(self.clean_text(section['content']))
                    doc.add_paragraph()

            # Add Key Deliverables Section with proper validation
            doc.add_heading('Key Deliverables', 1)
            if data.get('deliverables') and len(data['deliverables']) > 0:
                deliverables_table = doc.add_table(rows=1, cols=4)
                deliverables_table.style = 'Table Grid'

                # Add header row with proper formatting
                header_cells = deliverables_table.rows[0].cells
                header_cells[0].text = 'Title'
                header_cells[1].text = 'Description'
                header_cells[2].text = 'Timeline'
                header_cells[3].text = 'Status'

                # Make headers bold
                for cell in header_cells:
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.bold = True

                # Add deliverable rows with proper data cleaning
                for deliverable in data['deliverables']:
                    if not isinstance(deliverable, dict):
                        continue

                    row_cells = deliverables_table.add_row().cells
                    row_cells[0].text = self.clean_text(deliverable.get('title', 'Untitled'))
                    row_cells[1].text = self.clean_text(deliverable.get('description', ''))
                    row_cells[2].text = self.clean_text(deliverable.get('timeline', 'Not specified'))
                    row_cells[3].text = self.clean_text(deliverable.get('status', 'Pending'))

                # Apply consistent column widths
                for row in deliverables_table.rows:
                    row.cells[0].width = Pt(120)
                    row.cells[1].width = Pt(250)
                    row.cells[2].width = Pt(80)
                    row.cells[3].width = Pt(80)
            else:
                doc.add_paragraph("No deliverables found")

            doc.add_paragraph()

            # Contract Clauses Section with better structure
            doc.add_heading('Contract Clauses', 1)

            # Standard Clauses with proper validation
            doc.add_heading('Standard Clauses', 2)
            if data['clauses'].get('standard') and len(data['clauses']['standard']) > 0:
                for clause in data['clauses']['standard']:
                    if not isinstance(clause, dict):
                        continue

                    # Add clause title with validation
                    title = self.clean_text(clause.get('title', 'Untitled Clause'))
                    doc.add_heading(title, 3)

                    # Add clause content with validation
                    content = self.clean_text(clause.get('content', ''))
                    if content:
                        doc.add_paragraph(content)

                    # Create terms table with consistent structure
                    terms_table = doc.add_table(rows=1, cols=2)
                    terms_table.style = 'Table Grid'
                    header_cells = terms_table.rows[0].cells
                    header_cells[0].text = 'Term'
                    header_cells[1].text = 'Value'

                    # Format headers
                    for cell in header_cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

                    # Set consistent column widths
                    for row in terms_table.rows:
                        row.cells[0].width = Pt(150)
                        row.cells[1].width = Pt(350)

                    # Add relevant terms with validation
                    term_data = []
                    if clause.get('payment_term'):
                        term_data.append(('Payment Terms', clause['payment_term']))
                    if clause.get('start_date'):
                        term_data.append(('Start Date', str(clause['start_date'])))
                    if clause.get('end_date'):
                        term_data.append(('End Date', str(clause['end_date'])))
                    if clause.get('contractual_parties'):
                        term_data.append(('Contractual Parties', clause['contractual_parties']))

                    for term, value in term_data:
                        row = terms_table.add_row().cells
                        row[0].text = term
                        row[1].text = self.clean_text(value)

                    doc.add_paragraph()
            else:
                doc.add_paragraph("No standard clauses found")

            doc.add_paragraph()

            # Advanced Clauses with validation
            doc.add_heading('Advanced Clauses', 2)
            if data['clauses'].get('advanced') and len(data['clauses']['advanced']) > 0:
                for clause in data['clauses']['advanced']:
                    if not isinstance(clause, dict):
                        continue

                    # Add clause title
                    title = self.clean_text(clause.get('title', 'Untitled Clause'))
                    doc.add_heading(title, 3)

                    # Add clause content
                    content = self.clean_text(clause.get('content', ''))
                    if content:
                        doc.add_paragraph(content)

                    # Create terms table with consistent structure
                    terms_table = doc.add_table(rows=1, cols=2)
                    terms_table.style = 'Table Grid'
                    header_cells = terms_table.rows[0].cells
                    header_cells[0].text = 'Term'
                    header_cells[1].text = 'Value'

                    # Format headers
                    for cell in header_cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

                    # Set consistent column widths
                    for row in terms_table.rows:
                        row.cells[0].width = Pt(150)
                        row.cells[1].width = Pt(350)

                    # Add relevant terms with validation
                    term_data = []
                    if clause.get('minimum_commitment'):
                        term_data.append(('Minimum Commitment', clause['minimum_commitment']))
                    if clause.get('volume_discounts'):
                        term_data.append(('Volume Discounts', clause['volume_discounts']))
                    if clause.get('governing_law'):
                        term_data.append(('Governing Law', clause['governing_law']))

                    for term, value in term_data:
                        row = terms_table.add_row().cells
                        row[0].text = term
                        row[1].text = self.clean_text(value)

                    doc.add_paragraph()
            else:
                doc.add_paragraph("No advanced clauses found")

            doc.add_paragraph()

            # Add Extracted Terms by Category with better organization
            doc.add_heading('Extracted Terms Analysis', 1)

            # Process each category with validation
            for category, terms in data.get('categorized_terms', {}).items():
                if terms and len(terms) > 0:
                    doc.add_heading(category, 2)
                    terms_table = doc.add_table(rows=1, cols=4)
                    terms_table.style = 'Table Grid'

                    # Add header row
                    header_cells = terms_table.rows[0].cells
                    header_cells[0].text = 'Term'
                    header_cells[1].text = 'Description'
                    header_cells[2].text = 'Risk'
                    header_cells[3].text = 'Compliance'

                    # Make headers bold
                    for cell in header_cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

                    # Set column widths
                    for row in terms_table.rows:
                        row.cells[0].width = Pt(100)
                        row.cells[1].width = Pt(300)
                        row.cells[2].width = Pt(50)
                        row.cells[3].width = Pt(80)

                    # Add term rows with validation
                    for term in terms:
                        if not isinstance(term, dict):
                            continue

                        row_cells = terms_table.add_row().cells
                        row_cells[0].text = self.clean_text(term.get('term', ''))
                        row_cells[1].text = self.clean_text(term.get('description', ''))
                        row_cells[2].text = self.clean_text(term.get('risk', 'UNKNOWN'))
                        row_cells[3].text = self.clean_text(term.get('compliance', 'UNKNOWN'))

                        # Apply color to risk level
                        if term.get('risk') == 'HIGH':
                            for paragraph in row_cells[2].paragraphs:
                                for run in paragraph.runs:
                                    run.font.color.rgb = RGBColor(255, 0, 0)  # Red
                        elif term.get('risk') == 'MEDIUM':
                            for paragraph in row_cells[2].paragraphs:
                                for run in paragraph.runs:
                                    run.font.color.rgb = RGBColor(255, 165, 0)  # Orange
                        elif term.get('risk') == 'LOW':
                            for paragraph in row_cells[2].paragraphs:
                                for run in paragraph.runs:
                                    run.font.color.rgb = RGBColor(0, 128, 0)  # Green

                    doc.add_paragraph()
                else:
                    doc.add_paragraph(f"No terms found for {category}")
                    doc.add_paragraph()

            # Add Risk Analysis section with validation
            doc.add_heading('Risk Analysis', 1)
            risk_data = data.get('statistics', {}).get('risk_distribution', {})
            risk_table = doc.add_table(rows=4, cols=2)
            risk_table.style = 'Table Grid'

            risk_rows = [
                ('Risk Level', 'Count'),
                ('High', risk_data.get('HIGH', 0)),
                ('Medium', risk_data.get('MEDIUM', 0)),
                ('Low', risk_data.get('LOW', 0))
            ]

            for i, (label, value) in enumerate(risk_rows):
                row = risk_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = str(value)

                # Make headers bold
                if i == 0:
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

            doc.add_paragraph()

            # Add Compliance Analysis section with validation
            doc.add_heading('Compliance Analysis', 1)
            compliance_data = data.get('statistics', {}).get('compliance_distribution', {})
            compliance_table = doc.add_table(rows=3, cols=2)
            compliance_table.style = 'Table Grid'

            compliance_rows = [
                ('Status', 'Count'),
                ('Compliant', compliance_data.get('COMPLIANT', 0)),
                ('Non-Compliant', compliance_data.get('NON_COMPLIANT', 0))
            ]

            for i, (label, value) in enumerate(compliance_rows):
                row = compliance_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = str(value)

                # Make headers bold
                if i == 0:
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

            doc.add_paragraph()

            # Add Processing Metadata with validation
            doc.add_heading('Processing Information', 1)
            meta_table = doc.add_table(rows=6, cols=2)
            meta_table.style = 'Table Grid'

            meta_rows = [
                ('Generation Date', data.get('metadata', {}).get('generated_date', 'N/A')),
                ('Last Analyzed', data.get('processing_metadata', {}).get('last_analyzed', 'N/A')),
                ('Processing Duration', data.get('processing_metadata', {}).get('processing_duration', 'N/A')),
                ('AI Model', data.get('processing_metadata', {}).get('model_name', 'N/A')),
                ('Model Version', data.get('processing_metadata', {}).get('model_version', 'N/A')),
                ('Completion Percentage', f"{data.get('metadata', {}).get('completion_percentage', 0)}%")
            ]

            for i, (label, value) in enumerate(meta_rows):
                row = meta_table.rows[i]
                row.cells[0].text = label
                row.cells[1].text = str(value)

                # Set consistent column widths
                row.cells[0].width = Pt(150)
                row.cells[1].width = Pt(350)

            # Create response
            response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.docx"'
            doc.save(response)
            return response

        except Exception as e:
            logger.error(f"Error creating DOCX export: {str(e)}", exc_info=True)
            raise Exception(f"Failed to create DOCX export: {str(e)}")



    def clean_text(self, text):
        """Clean and sanitize text for export with improved Unicode handling"""
        if text is None:
            return ''

        # Convert non-string values to string
        if not isinstance(text, str):
            text = str(text)

        # Replace problematic characters
        replacements = {
            '\u2019': "'",  # Right single quotation mark
            '\u201c': '"',  # Left double quotation mark
            '\u201d': '"',  # Right double quotation mark
            '\u2018': "'",  # Left single quotation mark
            '\u2013': '-',  # En dash
            '\u2014': '--', # Em dash
            '\u00a0': ' ',  # Non-breaking space
            '\r': '',       # Carriage return
            '\u00AD': '',   # Soft hyphen
            '\u2026': '...', # Ellipsis
            '\u200b': '',   # Zero-width space
            '\u200e': '',   # Left-to-right mark
            '\u200f': '',   # Right-to-left mark
            '\ufeff': '',   # Byte order mark
        }

        for char, replacement in replacements.items():
            text = text.replace(char, replacement)

        # Remove control characters except newlines and tabs
        text = ''.join(ch for ch in text if (ch >= ' ' or ch in ['\n', '\t']))

        # Normalize whitespace (consolidate multiple spaces but preserve paragraphs)
        text = re.sub(r'[ \t]+', ' ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)

        return text.strip()


    def export_json(self, data, filename):
        """Export data as JSON with proper structure and reliable serialization"""
        try:
            # Prepare comprehensive export data structure with proper validation
            export_data = {
                "metadata": {
                    "report_type": "Contract Analysis Report",
                    "generated_date": data.get('metadata', {}).get('generated_date', timezone.now().strftime('%Y-%m-%d %H:%M:%S')),
                    "contract_title": data.get('metadata', {}).get('contract_title', 'Unknown Contract'),
                    "file_name": data.get('metadata', {}).get('file_name', ''),
                    "file_type": data.get('metadata', {}).get('file_type', ''),
                    "status": data.get('metadata', {}).get('status', 'Unknown'),
                    "completion_percentage": data.get('metadata', {}).get('completion_percentage', 0)
                },
                "partner_info": {
                    "company_name": data.get('partner_info', {}).get('company_name', 'Not specified'),
                    "address": data.get('partner_info', {}).get('address', 'Not specified'),
                    "phone": data.get('partner_info', {}).get('phone', 'Not specified'),
                    "email": data.get('partner_info', {}).get('email', 'Not specified')
                },
                "summary_sections": {},
                "deliverables": [],
                "clauses": {
                    "standard": [],
                    "advanced": []
                },
                "extracted_terms": {},
                "statistics": {
                    "risk_distribution": {
                        "HIGH": 0,
                        "MEDIUM": 0, 
                        "LOW": 0
                    },
                    "compliance_distribution": {
                        "COMPLIANT": 0,
                        "NON_COMPLIANT": 0
                    },
                    "total_terms": 0
                },
                "processing_metadata": {
                    "last_analyzed": data.get('processing_metadata', {}).get('last_analyzed', 'N/A'),
                    "processing_duration": data.get('processing_metadata', {}).get('processing_duration', 'N/A'),
                    "model_name": data.get('processing_metadata', {}).get('model_name', 'N/A'),
                    "model_version": data.get('processing_metadata', {}).get('model_version', 'N/A')
                }
            }

            # Process summary sections with validation
            summary_sections = data.get('summary_sections', {})
            if isinstance(summary_sections, dict):
                for section_key, section in summary_sections.items():
                    if isinstance(section, dict):
                        export_data["summary_sections"][section_key] = {
                            "title": section.get('title', section_key.replace('_', ' ').title()),
                            "content": section.get('content', '')
                        }

            # Process deliverables with validation
            deliverables = data.get('deliverables', [])
            if isinstance(deliverables, list):
                for deliverable in deliverables:
                    if isinstance(deliverable, dict):
                        clean_deliverable = {
                            "title": deliverable.get('title', 'Untitled'),
                            "description": deliverable.get('description', ''),
                            "timeline": deliverable.get('timeline', 'Not specified'),
                            "status": deliverable.get('status', 'Pending')
                        }
                        export_data["deliverables"].append(clean_deliverable)

            # Process standard clauses with validation
            standard_clauses = data.get('clauses', {}).get('standard', [])
            if isinstance(standard_clauses, list):
                for clause in standard_clauses:
                    if isinstance(clause, dict):
                        clean_clause = {
                            "title": clause.get('title', 'Untitled'),
                            "content": clause.get('content', ''),
                            "payment_term": self.serialize_value(clause.get('payment_term')),
                            "start_date": self.serialize_date(clause.get('start_date')),
                            "end_date": self.serialize_date(clause.get('end_date')),
                            "contractual_parties": self.serialize_value(clause.get('contractual_parties'))
                        }
                        export_data["clauses"]["standard"].append(clean_clause)

            # Process advanced clauses with validation
            advanced_clauses = data.get('clauses', {}).get('advanced', [])
            if isinstance(advanced_clauses, list):
                for clause in advanced_clauses:
                    if isinstance(clause, dict):
                        clean_clause = {
                            "title": clause.get('title', 'Untitled'),
                            "content": clause.get('content', ''),
                            "minimum_commitment": self.serialize_value(clause.get('minimum_commitment')),
                            "volume_discounts": self.serialize_value(clause.get('volume_discounts')),
                            "governing_law": self.serialize_value(clause.get('governing_law'))
                        }
                        export_data["clauses"]["advanced"].append(clean_clause)

            # Process extracted terms categories with validation
            categorized_terms = data.get('categorized_terms', {})
            if isinstance(categorized_terms, dict):
                for category, terms in categorized_terms.items():
                    if isinstance(terms, list):
                        export_data["extracted_terms"][category] = []
                        for term in terms:
                            if isinstance(term, dict):
                                clean_term = {
                                    "term": term.get('term', 'Untitled Term'),
                                    "description": term.get('description', ''),
                                    "risk": term.get('risk', 'UNKNOWN'),
                                    "compliance": term.get('compliance', 'UNKNOWN')
                                }
                                export_data["extracted_terms"][category].append(clean_term)

            # Process statistics with validation
            stats = data.get('statistics', {})
            if isinstance(stats, dict):
                if 'risk_distribution' in stats and isinstance(stats['risk_distribution'], dict):
                    export_data["statistics"]["risk_distribution"] = {
                        "HIGH": stats['risk_distribution'].get('HIGH', 0),
                        "MEDIUM": stats['risk_distribution'].get('MEDIUM', 0),
                        "LOW": stats['risk_distribution'].get('LOW', 0)
                    }

                if 'compliance_distribution' in stats and isinstance(stats['compliance_distribution'], dict):
                    export_data["statistics"]["compliance_distribution"] = {
                        "COMPLIANT": stats['compliance_distribution'].get('COMPLIANT', 0),
                        "NON_COMPLIANT": stats['compliance_distribution'].get('NON_COMPLIANT', 0)
                    }

                export_data["statistics"]["total_terms"] = stats.get('total_terms', 0)

            # Create improved custom JSON encoder for reliable serialization
            class CustomJSONEncoder(json.JSONEncoder):
                def default(self, obj):
                    if isinstance(obj, (datetime, date)):
                        return obj.isoformat()
                    if isinstance(obj, Decimal):
                        return float(obj)
                    if isinstance(obj, uuid.UUID):
                        return str(obj)
                    if hasattr(obj, 'isoformat'):
                        return obj.isoformat()
                    if obj is None:
                        return None

                    try:
                        return super().default(obj)
                    except TypeError:
                        return str(obj)

            # Create response with proper encoding
            json_str = json.dumps(export_data, cls=CustomJSONEncoder, indent=2, ensure_ascii=False)
            response = HttpResponse(json_str, content_type='application/json; charset=utf-8')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.json"'
            return response

        except Exception as e:
            logger.error(f"JSON export error: {str(e)}", exc_info=True)

            # Return a valid JSON error response
            error_data = {
                "error": True,
                "message": str(e),
                "timestamp": str(timezone.now())
            }

            response = HttpResponse(
                json.dumps(error_data, indent=2, ensure_ascii=False),
                content_type='application/json; charset=utf-8'
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}_error.json"'
            return response


    def serialize_date(self, date_value):
        """Safely serialize date values with improved type checking"""
        if date_value is None:
            return None

        try:
            if isinstance(date_value, (datetime, date)):
                return date_value.isoformat()
            elif isinstance(date_value, str):
                # Try to parse as date if it looks like a date
                if re.match(r'\d{4}-\d{2}-\d{2}', date_value):
                    try:
                        parsed_date = datetime.fromisoformat(date_value.replace('Z', '+00:00'))
                        return parsed_date.isoformat()
                    except (ValueError, TypeError):
                        pass
                return date_value
            return str(date_value)
        except Exception:
            return str(date_value) if date_value else None
    

    def serialize_value(self, value):
        """Safely serialize any value with improved type handling"""
        if value is None:
            return None

        try:
            if isinstance(value, (str, int, float, bool)):
                return value
            elif isinstance(value, (dict, list)):
                # Test if JSON serializable
                json.dumps(value)
                return value
            elif hasattr(value, 'isoformat'):  # For datetime, date, etc.
                return value.isoformat()
            else:
                return str(value)
        except Exception:
            # Fall back to string representation
            return str(value)
    

    def format_summary_section(self, section):
        """Helper method to format summary sections"""
        if not section:
            return {'title': '', 'content': ''}

        return {
            'title': section.get('title', ''),
            'content': section.get('content', ''),
            'metadata': {
                'last_updated': self.format_date(section.get('last_updated')),
                'version': section.get('version', '1.0'),
                'status': section.get('status', 'active')
            }
        }

    def format_key_deliverables(self, deliverables):
        """Helper method to format key deliverables"""
        if not deliverables:
            return {'items': []}

        if isinstance(deliverables, dict):
            return {
                'items': [
                    {
                        'content': item.get('content', ''),
                        'status': item.get('status', 'pending'),
                        'due_date': self.format_date(item.get('due_date')),
                        'dependencies': item.get('dependencies', []),
                        'acceptance_criteria': item.get('acceptance_criteria', [])
                    }
                    for item in deliverables.get('items', [])
                ],
                'completion_status': deliverables.get('completion_status', 0),
                'last_updated': self.format_date(deliverables.get('last_updated'))
            }
        return {'items': []}

    def format_date(self, date_value):
        """Helper method to format dates"""
        if not date_value:
            return None
        try:
            if isinstance(date_value, str):
                return date_value
            return date_value.isoformat() if hasattr(date_value, 'isoformat') else str(date_value)
        except Exception:
            return None

    def json_serializer(self, obj):
        """Custom JSON serializer for handling special types"""
        try:
            if isinstance(obj, (datetime, date)):
                return obj.isoformat()
            if isinstance(obj, Decimal):
                return float(obj)
            if isinstance(obj, uuid.UUID):
                return str(obj)
            if obj is None:
                return ''
            return str(obj)
        except Exception as e:
            logger.error(f"Error in JSON serialization: {str(e)}")
            return ''
    

    def export_csv(self, data, filename):
        """Export data as CSV with all sections"""
        try:
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.csv"'
            writer = csv.writer(response)
            
            # Write metadata
            writer.writerow(['CONTRACT ANALYSIS REPORT'])
            writer.writerow(['Generated Date', data['metadata']['generated_date']])
            writer.writerow(['Contract Title', data['metadata']['contract_title']])
            writer.writerow(['Status', data['metadata']['status']])
            writer.writerow([])
            
            # Write summary sections
            writer.writerow(['ANALYSIS SUMMARY'])
            for section, content in data['summary_sections'].items():
                if isinstance(content, dict) and 'content' in content:
                    writer.writerow([section.replace('_', ' ').title()])
                    writer.writerow([content['content']])
                    writer.writerow([])
            
            # Write deliverables
            writer.writerow(['KEY DELIVERABLES'])
            writer.writerow(['Title', 'Description', 'Timeline'])
            for deliverable in data['deliverables']:
                writer.writerow([
                    deliverable['title'],
                    deliverable['description'],
                    deliverable.get('timeline', 'Not specified')
                ])
            writer.writerow([])
            
            # Write extracted terms
            writer.writerow(['EXTRACTED TERMS'])
            for category, terms in data['extracted_terms'].items():
                writer.writerow([category.replace('_', ' ').title()])
                writer.writerow(['Term', 'Description', 'Risk', 'Compliance'])
                for term in terms:
                    writer.writerow([
                        term['term'],
                        term['description'],
                        term['risk'],
                        term['compliance']
                    ])
                writer.writerow([])
            
            # Write statistics
            writer.writerow(['STATISTICS'])
            writer.writerow(['Risk Distribution'])
            risk_stats = data['statistics']['risk_distribution']
            for risk_level, count in risk_stats.items():
                writer.writerow([f'{risk_level} Risk', count])
            writer.writerow([])
            
            writer.writerow(['Compliance Distribution'])
            compliance_stats = data['statistics']['compliance_distribution']
            for status, count in compliance_stats.items():
                writer.writerow([status, count])
            
            return response
            
        except Exception as e:
            logger.error(f"Error creating CSV export: {str(e)}")
            raise Exception(f"Failed to create CSV export: {str(e)}")

    
    def export_pdf(self, data, filename):
        """Export data as PDF with complete formatting"""
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        story = []
        styles = getSampleStyleSheet()
        
        try:
            # Add title
            title = Paragraph("Contract Analysis Report", styles['Title'])
            story.append(title)
            story.append(Spacer(1, 12))
            
            # Add metadata
            story.append(Paragraph(f"Generated on: {data['metadata']['generated_date']}", styles['Normal']))
            story.append(Paragraph(f"Contract: {data['metadata']['contract_title']}", styles['Normal']))
            story.append(Spacer(1, 12))
            
            # Add summary sections
            for section_name, content in data['summary_sections'].items():
                if isinstance(content, dict) and 'content' in content:
                    story.append(Paragraph(
                        section_name.replace('_', ' ').title(),
                        styles['Heading1']
                    ))
                    story.append(Paragraph(content['content'], styles['Normal']))
                    story.append(Spacer(1, 12))
            
            # Add deliverables section
            story.append(Paragraph("Key Deliverables", styles['Heading1']))
            for deliverable in data['deliverables']:
                story.append(Paragraph(deliverable['title'], styles['Heading2']))
                story.append(Paragraph(f"Description: {deliverable['description']}", styles['Normal']))
                if 'timeline' in deliverable:
                    story.append(Paragraph(f"Timeline: {deliverable['timeline']}", styles['Normal']))
                story.append(Spacer(1, 12))

            # Add contract clauses
            story.append(Paragraph("Contract Clauses", styles['Heading1']))
            
            # Standard clauses
            story.append(Paragraph("Standard Clauses", styles['Heading2']))
            for clause in data['clauses']['standard']:
                story.append(Paragraph(clause['title'], styles['Heading3']))
                story.append(Paragraph(clause['content'], styles['Normal']))
                if clause.get('payment_term'):
                    story.append(Paragraph(f"Payment Terms: {clause['payment_term']}", styles['Normal']))
                if clause.get('start_date'):
                    story.append(Paragraph(f"Start Date: {clause['start_date']}", styles['Normal']))
                if clause.get('end_date'):
                    story.append(Paragraph(f"End Date: {clause['end_date']}", styles['Normal']))
                story.append(Spacer(1, 12))

            # Advanced clauses
            story.append(Paragraph("Advanced Clauses", styles['Heading2']))
            for clause in data['clauses']['advanced']:
                story.append(Paragraph(clause['title'], styles['Heading3']))
                story.append(Paragraph(clause['content'], styles['Normal']))
                if clause.get('minimum_commitment'):
                    story.append(Paragraph(f"Minimum Commitment: {clause['minimum_commitment']}", styles['Normal']))
                if clause.get('volume_discounts'):
                    story.append(Paragraph(f"Volume Discounts: {clause['volume_discounts']}", styles['Normal']))
                story.append(Spacer(1, 12))

            # Add extracted terms
            story.append(Paragraph("Extracted Terms Analysis", styles['Heading1']))
            for category, terms in data['extracted_terms'].items():
                story.append(Paragraph(
                    category.replace('_', ' ').title(),
                    styles['Heading2']
                ))
                
                # Create table for terms
                term_data = [[
                    Paragraph("Term", styles['Heading4']),
                    Paragraph("Description", styles['Heading4']),
                    Paragraph("Risk", styles['Heading4']),
                    Paragraph("Compliance", styles['Heading4'])
                ]]
                
                for term in terms:
                    term_data.append([
                        Paragraph(term['term'], styles['Normal']),
                        Paragraph(term['description'], styles['Normal']),
                        Paragraph(term['risk'], styles['Normal']),
                        Paragraph(term['compliance'], styles['Normal'])
                    ])
                
                table = Table(term_data, colWidths=[100, 200, 80, 100])
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 12),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.white),
                    ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 1), (-1, -1), 10),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ]))
                story.append(table)
                story.append(Spacer(1, 12))

            # Add statistics
            story.append(Paragraph("Analytics", styles['Heading1']))
            
            # Risk distribution table
            story.append(Paragraph("Risk Distribution", styles['Heading2']))
            risk_data = [
                ['Risk Level', 'Count'],
                ['High', data['statistics']['risk_distribution']['HIGH']],
                ['Medium', data['statistics']['risk_distribution']['MEDIUM']],
                ['Low', data['statistics']['risk_distribution']['LOW']]
            ]
            risk_table = Table(risk_data)
            risk_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            story.append(risk_table)
            story.append(Spacer(1, 12))

            # Compliance distribution table
            story.append(Paragraph("Compliance Distribution", styles['Heading2']))
            compliance_data = [
                ['Status', 'Count'],
                ['Compliant', data['statistics']['compliance_distribution']['COMPLIANT']],
                ['Non-Compliant', data['statistics']['compliance_distribution']['NON_COMPLIANT']]
            ]
            compliance_table = Table(compliance_data)
            compliance_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            story.append(compliance_table)
            story.append(Spacer(1, 12))

            # Add processing metadata
            story.append(Paragraph("Processing Information", styles['Heading1']))
            metadata = data['processing_metadata']
            story.append(Paragraph(f"Last Analyzed: {metadata['last_analyzed']}", styles['Normal']))
            story.append(Paragraph(f"Processing Duration: {metadata['processing_duration']}", styles['Normal']))
            story.append(Paragraph(f"Model Name: {metadata['model_name']}", styles['Normal']))
            story.append(Paragraph(f"Model Version: {metadata['model_version']}", styles['Normal']))
            story.append(Paragraph(f"Completion Percentage: {data['metadata']['completion_percentage']}%", styles['Normal']))

            # Build PDF
            doc.build(story)
            pdf_value = buffer.getvalue()
            buffer.close()

            # Create response
            response = HttpResponse(content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{filename}_analysis.pdf"'
            response.write(pdf_value)
            return response

        except Exception as e:
            logger.error(f"Error creating PDF export: {str(e)}")
            raise Exception(f"Failed to create PDF export: {str(e)}")


    
# Handle the Files sharing via email
class ShareExportView(View):
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    
    def post(self, request, contract_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            recipient_email = request.POST.get('email')
            export_format = request.POST.get('format', 'docx').lower()

            if not recipient_email:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Recipient email address is required'
                }, status=400)

            # Create an instance of ExportDataView
            export_view = ExportDataView()
            export_view.request = request  # Pass the request object

            # Get the contract data using ExportDataView's method
            data = export_view.gather_all_contract_data(contract)

            # Create exported document record
            export_doc = ExportedDocument.objects.create(
                contract=contract,
                format=export_format,
                expiry_date=timezone.now() + timedelta(hours=48),
                email_recipient=recipient_email
            )

            # Generate file based on format using ExportDataView's methods
            if export_format == 'docx':
                response = export_view.export_docx(data, contract.file_name)
            elif export_format == 'csv':
                response = export_view.export_csv(data, contract.file_name)
            else:
                response = export_view.export_json(data, contract.file_name)

            # Save file to exported document
            file_name = f"{contract.file_name}_analysis.{export_format}"
            export_doc.file.save(file_name, ContentFile(response.content))

            # Send email
            self.send_share_email(request, export_doc, recipient_email)

            return JsonResponse({
                'status': 'success',
                'message': 'Export shared successfully'
            })

        except Exception as e:
            logger.error(f"Error sharing export: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


    def send_share_email(self, request, export_doc, recipient_email):
        """Send share email with download link"""
        try:
            context = {
                'contract_title': export_doc.contract.title or export_doc.contract.file_name,
                'expiry_date': export_doc.expiry_date,
                'download_url': request.build_absolute_uri(
                    reverse('pages:download_export', kwargs={
                        'pk': export_doc.pk,
                        'token': export_doc.download_token
                    })
                ),
                'format': export_doc.format.upper()
            }

            html_content = render_to_string('emails/export_share.html', context)
            text_content = strip_tags(html_content)

            email = EmailMultiAlternatives(
                subject=f'Contract Analysis Export - {export_doc.contract.title or export_doc.contract.file_name}',
                body=text_content,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient_email]
            )
            email.attach_alternative(html_content, "text/html")
            email.send()

        except Exception as e:
            logger.error(f"Error sending share email: {str(e)}")
            raise
        

# Handle the download functionality for the export of files
class DownloadExportView(View):
    """Handle secure download of shared exports"""

    def get_content_type(self, format):
        """Get the correct content type for the file format"""
        content_types = {
            'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'csv': 'text/csv',
            'json': 'application/json'
        }
        return content_types.get(format, 'application/octet-stream')

    def get(self, request, pk, token):
        try:
            export = get_object_or_404(ExportedDocument, pk=pk, download_token=token)
            
            # Check if expired
            if not export.is_download_allowed():
                if not export.is_expired:
                    export.is_expired = True
                    export.save()
                return HttpResponse(
                    "This download link has expired.",
                    content_type='text/plain',
                    status=410
                )
            
            # Check if file exists
            if not export.file:
                return HttpResponse(
                    "File not found.",
                    content_type='text/plain',
                    status=404
                )

            try:
                # Increment download count
                export.download_count += 1
                export.save()

                # Get the correct content type
                content_type = self.get_content_type(export.format)

                # Create file response
                response = FileResponse(
                    export.file.open('rb'),
                    content_type=content_type
                )

                # Set filename with proper extension
                filename = os.path.basename(export.file.name)
                response['Content-Disposition'] = f'attachment; filename="{filename}"'
                
                # Set cache control headers
                response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
                response['Pragma'] = 'no-cache'
                response['Expires'] = '0'

                return response

            except IOError as e:
                logger.error(f"File read error for export {pk}: {str(e)}")
                return HttpResponse(
                    "Error reading file.",
                    content_type='text/plain',
                    status=500
                )
            
        except ExportedDocument.DoesNotExist:
            return HttpResponse(
                "Export not found.",
                content_type='text/plain',
                status=404
            )
        except Exception as e:
            logger.error(f"Download error for export {pk}: {str(e)}")
            return HttpResponse(
                "An error occurred while downloading the file.",
                content_type='text/plain',
                status=500
            )
        

# handle an outo delete of expired files
class ExportCleanupView(View):
    """Handle export cleanup operations and notifications"""
    
    @classmethod
    @shared_task
    def cleanup_expired_exports(cls):
        """Periodic task to clean up expired exports"""
        logger.info("Starting cleanup of expired exports")
        try:
            expired_exports = ExportedDocument.objects.filter(
                expiry_date__lt=timezone.now(),
                is_expired=False
            )
            
            cleanup_count = 0
            for export in expired_exports:
                try:
                    if export.file:
                        export.file.delete(save=False)
                    export.is_expired = True
                    export.save()
                    cleanup_count += 1
                    logger.info(f"Cleaned up expired export: {export.id}")
                except Exception as e:
                    logger.error(f"Error cleaning up export {export.id}: {str(e)}")
                    continue

            return {
                'status': 'success',
                'cleaned_count': cleanup_count,
                'message': f"Successfully cleaned up {cleanup_count} expired exports"
            }

        except Exception as e:
            logger.error(f"Error during export cleanup: {str(e)}")
            return {
                'status': 'error',
                'cleaned_count': 0,
                'message': str(e)
            }

    def get(self, request):
        """Get list of expiring exports"""
        expiring_exports = self.get_expiring_soon_exports()
        context = {
            'expiring_exports': expiring_exports,
            'expiry_hours': 24
        }
        return render(request, 'contracts/expiring_list.html', context)

    def post(self, request):
        """Handle manual cleanup or notification sending"""
        action = request.POST.get('action')
        
        if action == 'cleanup':
            result = self.cleanup_expired_exports()
            messages.success(request, result['message'])
        elif action == 'notify':
            self.notify_expiring_exports()
            messages.success(request, 'Expiry notifications sent')
            
        return redirect('export_cleanup')

    @classmethod
    def get_expiring_soon_exports(cls, hours_threshold=24):
        """Get exports that will expire soon"""
        expiry_threshold = timezone.now() + timedelta(hours=hours_threshold)
        return ExportedDocument.objects.filter(
            expiry_date__lt=expiry_threshold,
            expiry_date__gt=timezone.now(),
            is_expired=False
        )

    @classmethod
    def notify_expiring_exports(cls):
        """Notify users about exports expiring soon"""
        expiring_exports = cls.get_expiring_soon_exports()
        
        for export in expiring_exports:
            try:
                if export.email_recipient:
                    context = {
                        'contract_title': export.contract.title,
                        'expiry_date': export.expiry_date,
                        'download_url': export.shared_url,
                        'hours_remaining': (export.expiry_date - timezone.now()).hours
                    }
                    
                    email_html = render_to_string('contracts/export_expiring.html', context)
                    email_text = strip_tags(email_html)
                    
                    email_message = EmailMessage(
                        subject=f'Export Expiring Soon - {export.contract.title}',
                        body=email_text,
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        to=[export.email_recipient]
                    )
                    email_message.attach_alternative(email_html, "text/html")
                    email_message.send()
                    
                    logger.info(f"Sent expiry notification for export {export.id}")
            except Exception as e:
                logger.error(f"Error sending notification for export {export.id}: {str(e)}")

        


# Class for handling the context of thye clauses and key deliverable
class ContractContextView(View):
    """Handle contract context conversations"""

    def get(self, request, contract_id):
        """Return conversation history"""
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Get conversation history from session
            history = request.session.get(f'conversation_history_{contract_id}', [])
            
            return JsonResponse({
                'status': 'success',
                'history': history
            })
            
        except Exception as e:
            logger.error(f"Error getting conversation history: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
        

# Handle regeneration process
class RegenerateView(View):
    """Handle complete regeneration of analysis"""
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                # Convert voice message to text using OpenAI Whisper
                voice_file_path = contract.voice_message.path
                with open(voice_file_path, 'rb') as audio_file:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_file,
                        response_format="text"
                    )
                    if transcript:
                        logger.info("Successfully transcribed voice message")
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    
    def post(self, request, contract_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            feedback = request.POST.get('feedback', '')
            combined_text = self.combine_inputs(contract)
            
            prompt = f"""
            Regenerate complete contract analysis based on this feedback:
            {feedback}
            
            Consider:
            1. Address user feedback directly
            2. Maintain structured analysis format
            3. Focus on key terms and clauses
            4. Update risk assessments
            
            Original Contract:
            <contract_text>{combined_text[:4000]}</contract_text>
            """
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )
            
            new_analysis = response.choices[0].message.content
            
            # Store new analysis
            formatted_summary = self.format_summary_sections(new_analysis)
            request.session[f'summary_{contract_id}'] = formatted_summary
            cache.set(f'contract_summary_{contract_id}', formatted_summary, timeout=3600)
            
            # Store feedback
            ContractLearningFeedback.objects.create(
                contract=contract,
                feedback=feedback,
                original_content=contract.preview_text,
                regenerated_content=new_analysis,
                successful=True
            )
            
            return JsonResponse({
                'status': 'success',
                'message': 'Analysis regenerated successfully',
                'summary': formatted_summary
            })
            
        except Exception as e:
            logger.error(f"Error in regeneration: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


    def handle_regenerate_all(self, request, contract):
        """
        Handle complete regeneration of analysis including summary and extracted terms.
        This method provides a thorough regeneration of all contract analysis components.
        """
        try:
            # Get combined text from contract
            combined_text = self.combine_inputs(contract)
            if not combined_text:
                raise ValueError("No text could be extracted from contract")

            with transaction.atomic():
                # Store original state for history
                original_summary = request.session.get(f'summary_{contract.id}', {})
                original_terms = list(ExtractedData.objects.filter(contract=contract).values())

                # Generate new summary with enhanced prompt
                new_summary = self.generate_initial_summary(combined_text)

                # Generate new analysis for all terms
                extracted_data = self.extract_and_assess(combined_text, contract.id)

                # Update database records
                ExtractedData.objects.filter(contract=contract).delete()

                # Create new term records
                if 'terms' in extracted_data:
                    for term in extracted_data['terms']:
                        ExtractedData.objects.create(
                            contract=contract,
                            term=term.get('term', ''),
                            description=term.get('description', ''),
                            risk=term.get('risk', 'LOW'),
                            compliance=term.get('compliance', 'COMPLIANT'),
                            category=term.get('category', 'general_terms'),
                            annotations=json.dumps({
                                'analysis_date': timezone.now().isoformat(),
                                'confidence_score': 0.8,
                                'source': 'ai_extraction_regenerate'
                            })
                        )

                # Store new summary in session and cache
                request.session[f'summary_{contract.id}'] = new_summary
                cache.set(f'contract_summary_{contract.id}', new_summary, timeout=3600)

                # Store regeneration history
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback="Complete regeneration of analysis and terms",
                    original_content=json.dumps({
                        'summary': original_summary,
                        'terms': original_terms
                    }),
                    regenerated_content=json.dumps({
                        'summary': new_summary,
                        'terms': extracted_data.get('terms', [])
                    }),
                    successful=True
                )

                return JsonResponse({
                    'status': 'success',
                    'message': 'Analysis and terms regenerated successfully'
                })

        except Exception as e:
            logger.error(f"Error in regenerate all: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

        

# Handle Editing of the section within  a category
class SectionEditView(View):
    def post(self, request, contract_id, section_key):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            data = json.loads(request.body)
            content = data.get('content')
            
            if not content:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Content is required'
                }, status=400)

            # Get existing summary from session
            summary = request.session.get(f'summary_{contract_id}', {})
            
            # Create the section if it doesn't exist
            if not isinstance(summary, dict):
                summary = {}
            
            if section_key not in summary:
                summary[section_key] = {}
            
            # Update the content
            if isinstance(summary[section_key], dict):
                summary[section_key]['content'] = content
            else:
                summary[section_key] = {'content': content}

            # Save back to session
            request.session[f'summary_{contract_id}'] = summary
            
            return JsonResponse({
                'status': 'success',
                'message': 'Section updated successfully'
            })
            
        except Exception as e:
            logger.error(f"Error in section edit: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
        


# SectionRedo
class SectionRedoView(View):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)
    
    def combine_inputs(self, contract):
        """Combine contract data into a unified text block."""
        extracted_texts = ExtractedData.objects.filter(contract=contract).values_list('description', flat=True)
        return "\n".join(extracted_texts)
    
    def post(self, request, contract_id, section_key):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            combined_text = self.combine_inputs(contract)  # Use combine_inputs to gather data

            # Create specific prompt for this section
            prompt = f"""
            Please regenerate the {section_key.replace('_', ' ').title()} section.
            Focus on providing fresh insights and analysis.
            
            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )

            new_content = response.choices[0].message.content
            
            # Update session
            summary = request.session.get(f'summary_{contract_id}', {})
            if not isinstance(summary, dict):
                summary = {}
            
            summary[section_key] = {'content': new_content}
            request.session[f'summary_{contract_id}'] = summary

            return JsonResponse({
                'status': 'success',
                'content': new_content
            })

        except Exception as e:
            logger.error(f"Error redoing section: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)



class TermEditView(View):
    def post(self, request, contract_id, term_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            term = get_object_or_404(ExtractedData, id=term_id, contract=contract)
            
            # Parse JSON data
            try:
                data = json.loads(request.body)
            except json.JSONDecodeError:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Invalid JSON data'
                }, status=400)
            
            # Validate fields
            field_map = {
                'term': 'term',
                'description': 'description',
                'risk': 'risk',
                'compliance': 'compliance'
            }
            
            for field, model_field in field_map.items():
                if field in data:
                    value = data[field]
                    if not value:
                        return JsonResponse({
                            'status': 'error',
                            'message': f'{field} cannot be empty'
                        }, status=400)
                    
                    # Validate specific fields
                    if field == 'risk' and value not in ['HIGH', 'MEDIUM', 'LOW']:
                        return JsonResponse({
                            'status': 'error',
                            'message': 'Invalid risk level'
                        }, status=400)
                    if field == 'compliance' and value not in ['COMPLIANT', 'NON-COMPLIANT']:
                        return JsonResponse({
                            'status': 'error',
                            'message': 'Invalid compliance status'
                        }, status=400)
                    
                    setattr(term, model_field, value)
            
            term.save()
            
            return JsonResponse({
                'status': 'success',
                'term': {
                    'id': term.id,
                    'term': term.term,
                    'description': term.description,
                    'risk': term.risk,
                    'compliance': term.compliance
                }
            })
            
        except (Contract.DoesNotExist, ExtractedData.DoesNotExist):
            return JsonResponse({
                'status': 'error',
                'message': 'Term not found'
            }, status=404)
        except Exception as e:
            logger.error(f"Error in term edit: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


class CategoryRedoView(View):
    """Handle redoing all terms in a category"""
    def post(self, request, contract_id, category):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            combined_text = self.combine_inputs(contract)
            
            prompt = f"""
            Regenerate analysis for all terms in the {category} category.
            For each term provide:
            1. Brief description
            2. Risk assessment (HIGH/MEDIUM/LOW)
            3. Compliance status (COMPLIANT/NON-COMPLIANT)
            
            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )
            
            with transaction.atomic():
                # Store original terms for history
                original_terms = list(ExtractedData.objects.filter(
                    contract=contract,
                    category=category
                ).values())
                
                # Update terms
                terms = ExtractedData.objects.filter(contract=contract, category=category)
                updated_terms = []
                
                for term in terms:
                    term.description = self.extract_description(response.choices[0].message.content)
                    term.risk = self.extract_risk(response.choices[0].message.content)
                    term.compliance = self.extract_compliance(response.choices[0].message.content)
                    term.save()
                    updated_terms.append(model_to_dict(term))
                
                # Store regeneration history
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback=f"Category redone: {category}",
                    original_content=json.dumps(original_terms),
                    regenerated_content=json.dumps(updated_terms),
                    successful=True
                )
            
            return JsonResponse({
                'status': 'success',
                'terms': updated_terms
            })
            
        except Exception as e:
            logger.error(f"Error in category redo: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)


    
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []

        if contract.file:
            try:
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    combined_parts.append(("DOCUMENT CONTENT:", file_text))
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")

        return "\n\n".join([f"{header}\n{content}" for header, content in combined_parts])

    def extract_file_content(self, file_path):
        if file_path.lower().endswith('.pdf'):
            return self.extract_from_pdf(file_path)
        elif file_path.lower().endswith('.docx'):
            return self.extract_from_docx(file_path)
        return None

    def extract_from_pdf(self, file_path):
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                pdf = PdfReader(file)
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
            return "\n".join(text_content)
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            return None

    def extract_from_docx(self, file_path):
        try:
            doc = DocxDocument(file_path)
            return "\n".join([paragraph.text for paragraph in doc.paragraphs])
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            return None
        

 
class ContractAnalyticsView(TemplateView):
    template_name = 'contracts/analytics.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            # Get filter parameters with defaults
            time_range = self.request.GET.get('time_range', '7')  # Default to 7 days
            current_date = timezone.now()
            start_date = current_date - timezone.timedelta(days=int(time_range))
            
            # Get basic metrics
            total_contracts = Contract.objects.count()
            completed_contracts = Contract.objects.filter(status='completed').count()
            pending_contracts = Contract.objects.filter(status='pending').count()
            
            # Get extracted data for analytics within time range
            extracted_data = ExtractedData.objects.filter(
                contract__uploaded_at__range=[start_date, current_date]
            )
            total_terms = extracted_data.count()

            # Calculate metrics for each risk category
            risk_metrics = {
                'HIGH': extracted_data.filter(risk='HIGH').count(),
                'MEDIUM': extracted_data.filter(risk='MEDIUM').count(),
                'LOW': extracted_data.filter(risk='LOW').count()
            }

            # Calculate compliance metrics
            compliance_metrics = {
                'COMPLIANT': extracted_data.filter(compliance='COMPLIANT').count(),
                'NON_COMPLIANT': extracted_data.filter(compliance='NON-COMPLIANT').count()
            }

            # Calculate compliance rate
            total_reviewed = compliance_metrics['COMPLIANT'] + compliance_metrics['NON_COMPLIANT']
            compliance_rate = (compliance_metrics['COMPLIANT'] / total_reviewed * 100) if total_reviewed > 0 else 0

            # Generate risk chart data
            risk_chart_data = {
                'HIGH': risk_metrics['HIGH'],
                'MEDIUM': risk_metrics['MEDIUM'],
                'LOW': risk_metrics['LOW']
            }

            # Log risk chart data for debugging
            logger.debug(f"Risk chart data: {risk_chart_data}")

            # Generate compliance trend data
            compliance_trend = (
                ExtractedData.objects
                .filter(contract__uploaded_at__range=[start_date, current_date])
                .annotate(date=TruncDate('contract__uploaded_at'))
                .values('date')
                .annotate(
                    total=Count('id'),
                    compliant=Count('id', filter=Q(compliance='COMPLIANT')),
                    compliance_rate=Cast(
                        Cast(Count('id', filter=Q(compliance='COMPLIANT')), models.FloatField()) * 100 /
                        Cast(Count('id'), models.FloatField()),
                        models.FloatField()
                    )
                )
                .order_by('date')
            )

            # Format compliance trend data for Chart.js
            compliance_trend_data = {
                'labels': [entry['date'].strftime('%Y-%m-%d') for entry in compliance_trend],
                'datasets': [{
                    'label': 'Compliance Rate',
                    'data': [entry['compliance_rate'] for entry in compliance_trend],
                    'borderColor': 'rgba(13, 110, 253, 0.8)',
                    'backgroundColor': 'rgba(13, 110, 253, 0.1)',
                    'tension': 0.4,
                    'fill': True
                }]
            }

            # Calculate category distribution with full metrics
            category_data = []
            for category, _ in CATEGORY_CHOICES:
                category_terms = extracted_data.filter(category=category)
                total_cat_terms = category_terms.count()
                if total_cat_terms > 0:
                    category_data.append({
                        'category': category.replace('_', ' ').title(),
                        'count': total_cat_terms,
                        'high_risk': category_terms.filter(risk='HIGH').count(),
                        'non_compliant': category_terms.filter(compliance='NON-COMPLIANT').count(),
                        'percentage': (total_cat_terms / total_terms * 100) if total_terms > 0 else 0
                    })

            # Get term frequency data with risk and compliance info
            term_data = list(extracted_data.values('term')
                           .annotate(
                               count=Count('id'),
                               risk=F('risk'),
                               compliance=F('compliance')
                           )
                           .values('term', 'count', 'risk', 'compliance')
                           .order_by('-count')[:10])

            # Add percentage to term data
            for term in term_data:
                term['percentage'] = (term['count'] / total_terms * 100) if total_terms > 0 else 0
                # Ensure term has a valid risk value
                if not term.get('risk'):
                    term['risk'] = 'LOW'
                # Ensure term has valid compliance value
                if not term.get('compliance'):
                    term['compliance'] = 'COMPLIANT'
            
            # Log term data for debugging
            logger.debug(f"Term data: {term_data}")

            # Get recent analytics entries
            recent_analytics = ContractAnalytics.objects.annotate(
                name=Concat(Value('Analytics Report '), Cast('id', CharField())),
                date_extracted=F('created_at')
            ).values('id', 'name', 'date_extracted').order_by('-date_extracted')[:10]

            # Update context with all calculated data
            context.update({
                'recent_analytics': recent_analytics,
                'total_contracts': total_contracts,
                'completed_contracts': completed_contracts,
                'pending_contracts': pending_contracts,
                'compliance_rate': compliance_rate,
                'time_range': time_range,
                'metrics': {
                    'total_contracts': total_contracts,
                    'completed_contracts': completed_contracts,
                    'pending_contracts': pending_contracts,
                    'high_risk_terms': risk_metrics['HIGH'],
                    'medium_risk_terms': risk_metrics['MEDIUM'],
                    'low_risk_terms': risk_metrics['LOW'],
                    'high_risk_percentage': (risk_metrics['HIGH'] / total_terms * 100) if total_terms > 0 else 0,
                    'medium_risk_percentage': (risk_metrics['MEDIUM'] / total_terms * 100) if total_terms > 0 else 0,
                    'low_risk_percentage': (risk_metrics['LOW'] / total_terms * 100) if total_terms > 0 else 0,
                    'compliance_rate': compliance_rate
                },
                'chart_data': {
                    'risk_distribution': json.dumps(risk_chart_data),
                    'compliance_trend': json.dumps(compliance_trend_data)
                },
                'category_data': category_data,
                'term_data': term_data
            })

            return context
            
        except Exception as e:
            logger.error(f"Error in analytics view: {str(e)}", exc_info=True)
            return self.get_error_context()

    def get_error_context(self):
        """Return empty context for error cases"""
        return {
            'total_contracts': 0,
            'completed_contracts': 0,
            'pending_contracts': 0,
            'compliance_rate': 0,
            'metrics': {
                'high_risk_terms': 0,
                'medium_risk_terms': 0,
                'low_risk_terms': 0,
                'high_risk_percentage': 0,
                'medium_risk_percentage': 0,
                'low_risk_percentage': 0,
                'compliance_rate': 0
            },
            'chart_data': {
                'risk_distribution': json.dumps({
                    'labels': ['High Risk', 'Medium Risk', 'Low Risk'],
                    'datasets': [{'data': [0, 0, 0], 'backgroundColor': []}]
                }),
                'compliance_trend': json.dumps({
                    'labels': [],
                    'datasets': [{'data': [], 'label': 'Compliance Rate'}]
                })
            },
            'category_data': [],
            'term_data': []
        }

    def post(self, request, *args, **kwargs):
        """Handle deletion of analytics entries"""
        try:
            analytics_id = request.POST.get('id')
            if analytics_id:
                analytics = ContractAnalytics.objects.get(id=analytics_id)
                analytics.delete()
                messages.success(request, "Analytics entry deleted successfully")
            return redirect('pages:contract_analytics')
        except ContractAnalytics.DoesNotExist:
            messages.error(request, "Analytics entry not found")
            return redirect('pages:contract_analytics')
        except Exception as e:
            logger.error(f"Error deleting analytics: {str(e)}")
            messages.error(request, f"Error deleting analytics: {str(e)}")
            return redirect('pages:contract_analytics')

    def get(self, request, *args, **kwargs):
        """Handle viewing individual analytics entries and exports"""
        if request.GET.get('export'):
            return self.export_analytics(request.GET.get('export'))
        return super().get(request, *args, **kwargs)

    def export_analytics(self, export_format):
        """Handle analytics data export"""
        try:
            data = self.get_context_data()
            
            if export_format == 'excel':
                response = HttpResponse(
                    content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                )
                response['Content-Disposition'] = 'attachment; filename="analytics_report.xlsx"'
                
                wb = Workbook()
                ws = wb.active
                ws.title = "Analytics Report"
                
                # Add summary data
                ws.append(['Contract Analytics Report'])
                ws.append(['Generated Date', timezone.now().strftime('%Y-%m-%d %H:%M:%S')])
                ws.append([])
                
                # Add metrics
                ws.append(['Metrics'])
                for key, value in data['metrics'].items():
                    ws.append([key.replace('_', ' ').title(), value])
                
                wb.save(response)
                return response
                
            elif export_format == 'csv':
                response = HttpResponse(content_type='text/csv')
                response['Content-Disposition'] = 'attachment; filename="analytics_report.csv"'
                
                writer = csv.writer(response)
                writer.writerow(['Contract Analytics Report'])
                writer.writerow(['Generated Date', timezone.now().strftime('%Y-%m-%d %H:%M:%S')])
                writer.writerow([])
                
                # Write metrics
                writer.writerow(['Metrics'])
                for key, value in data['metrics'].items():
                    writer.writerow([key.replace('_', ' ').title(), value])
                
                return response
            
            else:
                raise ValueError(f"Unsupported export format: {export_format}")
                
        except Exception as e:
            logger.error(f"Error exporting analytics: {str(e)}")
            messages.error(self.request, f"Error exporting analytics: {str(e)}")
            return redirect('pages:contract_analytics')
        

 
# Handling contract statistics
class ContractStatisticsView(View):
    """Handles file statistics, AI model statistics, and extraction statistics in a single class."""

    def get_file_statistics(self, contract):
        """Retrieve file-related statistics from FileStatistics model."""
        file_stats = contract.file_statistics
        if not file_stats:
            return {}

        return {
            'file_name': file_stats.file_name,
            'file_size': file_stats.file_size,
            'uploaded_at': file_stats.uploaded_at,
            'status': file_stats.status,
            'completion_percentage': file_stats.completion_percentage
        }

    def get_ai_model_statistics(self, contract):
        """Retrieve AI model usage statistics."""
        analytics = ContractAnalytics.objects.filter(contract=contract).first()
        if analytics:
            return {
                'model': analytics.model_name,
                'version': analytics.model_version,
                'total_tokens': analytics.total_tokens,
                'total_requests': analytics.total_requests,
                'last_updated': analytics.last_updated
            }
        return {}

    def get_extraction_statistics(self, contract):
        """Retrieve extraction statistics, including categorized data counts."""
        extraction_stats = ExtractedData.objects.filter(contract=contract)
        total_items = extraction_stats.count()
        categories_count = extraction_stats.values('category').distinct().count()
        items_per_category = list(extraction_stats.values('category').annotate(count=Count('id')))

        return {
            'total_items': total_items,
            'categories_count': categories_count,
            'items_per_category': items_per_category
        }

    def get(self, request, contract_id):
        """Handle GET request and return all relevant statistics."""
        contract = get_object_or_404(Contract, id=contract_id)

        response_data = {
            'file_statistics': self.get_file_statistics(contract),
            'ai_model_statistics': self.get_ai_model_statistics(contract),
            'extraction_statistics': self.get_extraction_statistics(contract),
        }

        return JsonResponse(response_data)

class ContractStatusView(View):
    """Checks if a contract exists and has a valid status and readiness for step 2"""
    
    def get(self, request, contract_id):
        try:
            # Check if contract exists
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Check if file exists
            if not contract.file or not os.path.exists(contract.file.path):
                return JsonResponse({
                    'status': 'error',
                    'message': 'Contract file not found. Please upload the file again.',
                    'contract_status': 'failed',
                    'ready_for_step2': False
                }, status=400)
            
            # Determine if contract is ready for step 2
            # You might need to adjust this logic based on your specific requirements
            ready_for_step2 = contract.status == 'complete'
            
            # Calculate processing percentage (example implementation)
            # Adjust this based on your actual processing stages
            processing_percentage = 100 if ready_for_step2 else self._calculate_processing_percentage(contract)
            
            # Return successful response with contract status and readiness information
            return JsonResponse({
                'status': 'success',
                'contract_status': contract.status,
                'file_exists': True,
                'file_name': contract.file_name,
                'ready_for_step2': ready_for_step2,
                'processing_percentage': processing_percentage,
                'message': 'Contract is ready for step 2' if ready_for_step2 else 'Contract is still processing'
            })
            
        except Contract.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Contract not found. Please upload a file.',
                'contract_status': 'failed',
                'ready_for_step2': False
            }, status=404)
        except Exception as e:
            logger.error(f"Error checking contract status: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': 'An error occurred while checking the contract status.',
                'contract_status': 'failed',
                'ready_for_step2': False
            }, status=500)
    
    def _calculate_processing_percentage(self, contract):
        """
        Calculate the processing percentage based on contract state
        Implement your own logic based on your processing stages
        """
        # Example implementation - replace with your actual logic
        if contract.status == 'uploaded':
            return 10
        elif contract.status == 'processing':
            # You could check for specific processing stages
            # and return different percentages
            
            # For example, check if partner info is extracted
            if hasattr(contract, 'partner_info') and contract.partner_info:
                return 30
                
            # Check if deliverables are extracted
            if hasattr(contract, 'deliverables') and contract.deliverables.exists():
                return 60
                
            # Check if clauses are extracted
            if hasattr(contract, 'clauses') and contract.clauses.exists():
                return 80
                
            # Default processing percentage
            return 50
        elif contract.status == 'analyzing':
            return 75
        elif contract.status == 'complete':
            return 100
        else:
            return 25  # Default percentage for unknown status




    def post(self, request):
        try:
            # Get the company name from the request
            data = json.loads(request.body)
            company_name = data.get('company_name')
            
            if not company_name:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Company name is required'
                }, status=400)
            
            # Call the Perplexity API
            perplexity_response = self.call_perplexity_api(company_name)
            
            return JsonResponse({
                'status': 'success',
                'choices': perplexity_response.get('choices', []),
                'response': perplexity_response.get('choices', [{}])[0].get('message', {}).get('content', '')
            })
            
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
    
    def call_perplexity_api(self, company_name):
        """Call the Perplexity AI API to get company information."""
        url = "https://api.perplexity.ai/chat/completions"
        
        payload = {
            "temperature": 0.2,
            "top_p": 0.9,
            "return_images": False,
            "return_related_questions": False,
            "top_k": 0,
            "stream": False,
            "presence_penalty": 0,
            "frequency_penalty": 1,
            "model": "sonar",
            "messages": [
                {
                    "content": f"Compile information about company: {company_name}",
                    "role": "user"
                },
                {
                    "role": "system",
                    "content": "you're c-suite researcher paid to obtain financial and other information about the mentioned company - financial, dates, important persons, stock info - for procurement and C-suite"
                }
            ]
        }
        
        headers = {
            "Authorization": "Bearer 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",
            "Content-Type": "application/json"
        }
        
        response = requests.post(url, json=payload, headers=headers)
        
        # Check for successful response
        if response.status_code == 200:
            return response.json()
        else:
            raise Exception(f"Perplexity API error: {response.status_code} - {response.text}")
