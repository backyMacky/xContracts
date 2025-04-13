# Standard library imports
from decimal import Decimal
import difflib
import json
import logging
import os
import re
import uuid
import asyncio
from django.urls import reverse
import datetime, time
from datetime import date
from datetime import timezone
from dateutil.parser import parse as parse_date
import asyncio
import aiohttp
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone, timedelta 

# Django imports
from django.conf import settings
from django.forms import model_to_dict
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse
from django.views import View
from django.db import transaction
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.utils import timezone 
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.db.models import Count, Q, F, Value, CharField
from django.db.models.functions import TruncDate
import requests

# Third-party libraries
import fitz  # PyMuPDF for PDF handling
from PyPDF2 import PdfReader
from docx import Document as DocxDocument
from openai import OpenAI

# Initialize OpenAI API
from config.settings.base import OPENAI_API_KEY
client = OpenAI(api_key=OPENAI_API_KEY)

# Local imports
from rizz.pages.models import (
    CATEGORY_CHOICES,
    AnonymizedContractMetadata,
    Contract,
    ContractAnalytics,
    ContractClause,
    ContractDeliverable,
    ContractLearningFeedback,
    ExtractedData,
    FileStatistics,
    GlossaryTerm
)

# Set up logger
logger = logging.getLogger(__name__)


# Contract extraction 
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
        # Perform access check first
        access_result = self.check_file_access(request, contract_id)
    
        if not access_result.get('access_granted'):
            # Redirect to access denied page
            return redirect(access_result.get('redirect_url'))
    
        # Get the contract from the access check result
        contract = access_result.get('contract')
        step = request.GET.get('step', '1')
    
        try:
            context = {
                'contract': contract,
                'CONTRACT_ID': contract_id  
            }
            
            # For both steps, first check if we already have processed data in the database
            if step == '1':
                # Check if we already have partner info and deliverables in the database
                partner_info_clause = ContractClause.objects.filter(
                    contract=contract,
                    title='Partner Information'
                ).first()
                
                deliverables = ContractClause.objects.filter(
                    contract=contract,
                    key_deliverables__isnull=False
                )
                
                standard_clauses = ContractClause.objects.filter(
                    contract=contract,
                    clause_type='standard'
                ).exclude(title='Partner Information').exclude(key_deliverables__isnull=False)
                
                advanced_clauses = ContractClause.objects.filter(
                    contract=contract,
                    clause_type='advanced'
                )
                
                # Check if we already have company insights in the session
                company_insights = request.session.get(f'company_insights_{contract_id}')
                
                # If we have all the needed data, use it instead of re-extracting
                if partner_info_clause and deliverables.exists() and standard_clauses.exists():
                    # Extract partner info from the clause
                    try:
                        partner_info = json.loads(partner_info_clause.content)
                    except (json.JSONDecodeError, TypeError):
                        partner_info = {
                            'company_name': partner_info_clause.contractual_parties or 'Not specified',
                            'address': 'Not specified',
                            'phone': 'Not specified',
                            'email': 'Not specified'
                        }
                    
                    # Process deliverables
                    deliverables_data = []
                    for deliv in deliverables:
                        if isinstance(deliv.key_deliverables, dict) and 'items' in deliv.key_deliverables:
                            for item in deliv.key_deliverables['items']:
                                if isinstance(item, dict):
                                    deliverables_data.append({
                                        'title': item.get('title', deliv.title),
                                        'description': item.get('description', deliv.content),
                                        'timeline': item.get('timeline', 'Not specified'),
                                        'status': item.get('status', 'pending')
                                    })
                        else:
                            deliverables_data.append({
                                'title': deliv.title,
                                'description': deliv.content,
                                'timeline': 'Not specified',
                                'status': 'pending'
                            })
                    
                    # Process standard clauses
                    standard_clauses_data = []
                    for clause in standard_clauses:
                        standard_clauses_data.append({
                            'title': clause.title,
                            'content': clause.content,
                            'payment_term': clause.payment_term,
                            'start_date': clause.start_date,
                            'end_date': clause.end_date,
                            'contractual_parties': clause.contractual_parties
                        })
                    
                    # Process advanced clauses
                    advanced_clauses_data = []
                    for clause in advanced_clauses:
                        advanced_clauses_data.append({
                            'title': clause.title,
                            'content': clause.content,
                            'minimum_commitment': clause.minimum_commitment,
                            'volume_discounts': clause.volume_discounts,
                            'governing_law': clause.governing_law
                        })
                    
                    # Store in session for compatibility with existing code
                    request.session[f'partner_info_{contract_id}'] = self.serialize_for_session(partner_info)
                    request.session[f'deliverables_{contract_id}'] = self.serialize_for_session(deliverables_data)
                    request.session[f'standard_clauses_{contract_id}'] = self.serialize_for_session(standard_clauses_data)
                    request.session[f'advanced_clauses_{contract_id}'] = self.serialize_for_session(advanced_clauses_data)
                    
                    # Update context
                    context.update({
                        'partner_info': partner_info,
                        'deliverables': deliverables_data,
                        'standard_clauses': standard_clauses_data,
                        'advanced_clauses': advanced_clauses_data
                    })
                    
                    # Add company insights to context if available
                    if company_insights:
                        context.update({'company_insights': company_insights})
                    # If no company insights in session but we have company name, get them now
                    elif partner_info.get('company_name') and partner_info.get('company_name') != 'Not specified':
                        from rizz.pages.views.contracts import ContractStatusView
                        status_view = ContractStatusView()
                        company_name = partner_info.get('company_name')
                        insights = status_view.call_perplexity_api(company_name, contract_id)
                        request.session[f'company_insights_{contract_id}'] = self.serialize_for_session(insights)
                        context.update({'company_insights': insights})
                    
                    logger.info(f"Using existing Step 1 data from database for contract {contract_id}")
                    return render(request, self.template_name_step1, context)
                
                # If we don't have the data, extract it from the contract text
                combined_text = self.combine_inputs(contract)
                if not combined_text:
                    raise Exception("No text could be extracted from the contract")
                
                # Extract partner information
                partner_info = self.extract_partner_info(combined_text)
                context.update({'partner_info': partner_info})
    
                # Get company insights if we have a company name
                if partner_info.get('company_name') and partner_info.get('company_name') != 'Not specified':
                    # Import the view to use its method
                    from rizz.pages.views.contracts import ContractStatusView
                    status_view = ContractStatusView()
                    company_name = partner_info.get('company_name')
                    
                    # Get company insights
                    insights = status_view.call_perplexity_api(company_name, contract_id)
                    
                    # Store in session and add to context
                    request.session[f'company_insights_{contract_id}'] = self.serialize_for_session(insights)
                    context.update({'company_insights': insights})
                    
                    logger.info(f"Successfully extracted company insights for {company_name}")
    
                # Store partner info
                request.session[f'partner_info_{contract_id}'] = self.serialize_for_session(partner_info)
                self.save_partner_info_to_db(contract, partner_info)
    
                # Extract deliverables
                deliverables = self.extract_deliverables(combined_text, contract_id)
                request.session[f'deliverables_{contract_id}'] = self.serialize_for_session(deliverables)
                self.save_deliverables_to_db(contract, deliverables)
    
                # Extract standard clauses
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
    
                # Store clauses
                request.session[f'standard_clauses_{contract_id}'] = self.serialize_for_session(standard_clauses)
                request.session[f'advanced_clauses_{contract_id}'] = self.serialize_for_session(advanced_clauses)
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
    
                    # Calculate statistics from existing database data
                    total_items = extracted_data.count()
                    
                    # Check if data needs to be extracted
                    if not extracted_data.exists():
                        # Only in this case do we need to extract data
                        combined_text = self.combine_inputs(contract)
                        if not combined_text:
                            raise Exception("No text could be extracted from the contract")
                            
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
                        
                        # Recalculate total_items after extraction
                        extracted_data = ExtractedData.objects.filter(contract=contract)
                        total_items = extracted_data.count()
                        
                        logger.info(f"Extracted data for contract {contract_id}")
                    else:
                        logger.info(f"Using existing extracted data for contract {contract_id}")
    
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
    
                    # Get or generate summary - first check database or cache/session
                    summary = cache.get(f'contract_summary_{contract_id}')
                    if not summary:
                        summary = request.session.get(f'summary_{contract_id}')
                        if not summary:
                            # Only if we don't have summary, generate it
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
    
                    # Update contract status if it's not already completed
                    if contract.status != 'completed':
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


    def post(self, request, contract_id, **kwargs):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Check if term_id was passed in URL kwargs
            term_id = kwargs.get('term_id')
            action = kwargs.get('action')
    
            # Determine if this is a JSON request or form data request
            if request.content_type and 'application/json' in request.content_type:
                try:
                    data = json.loads(request.body)
                    action = data.get('action', '')
                    term_id = data.get('term_id')
                    feedback = data.get('feedback', '')
                    section_key = data.get('section_key')
                    content = data.get('content')
                    category = data.get('category')
                except json.JSONDecodeError:
                    logger.error("Failed to parse JSON data")
                    return JsonResponse({'status': 'error', 'message': "Invalid JSON data"}, status=400)
            else:
                # Get from POST form data
                action = request.POST.get('action', '')
                term_id = request.POST.get('term_id')
                feedback = request.POST.get('feedback', '')
                section_key = request.POST.get('section_key')
                content = request.POST.get('content')
                category = request.POST.get('category')

            logger.info(f"Processing action: {action} for contract: {contract_id}")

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

                    # Store in session with validation - FIX: Serialize datetime objects
                    if isinstance(extracted_data, dict) and 'terms' in extracted_data:
                        # Ensure all data is JSON serializable
                        serializable_terms = self.serialize_for_session(extracted_data['terms'])
                        request.session[f'extracted_items_{contract_id}'] = serializable_terms

                    return JsonResponse({'status': 'success', 'message': 'Extraction completed'})

                # Handle redo all terms action with improved error handling
                elif action == 'redo_all_terms':
                    logger.info(f"Processing redo_all_terms for contract: {contract_id}")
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
                                # FIX: Ensure model_to_dict output is JSON serializable
                                term_dict = model_to_dict(term)
                                term_dict = self.serialize_for_session(term_dict)
                                updated_terms.append(term_dict)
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
                    logger.info(f"Processing redo_term for contract: {contract_id}, term: {term_id}")
                    try:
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

                        # FIX: Ensure response is JSON serializable
                        term_dict = {
                            'id': term.id,
                            'term': term.term,
                            'description': term.description,
                            'risk': term.risk,
                            'compliance': term.compliance
                        }

                        return JsonResponse({
                            'status': 'success',
                            'term': term_dict
                        })

                    except ExtractedData.DoesNotExist:
                        return JsonResponse({'status': 'error', 'message': 'Term not found'}, status=404)
                    except Exception as e:
                        logger.error(f"Error in redo term: {str(e)}")
                        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
                
                # Handle redo category action
                elif action == 'redo_category' and category:
                    logger.info(f"Processing redo_category for contract: {contract_id}, category: {category}")
                    terms = ExtractedData.objects.filter(contract=contract, category=category)
                    combined_text = self.combine_inputs(contract)

                    if not terms.exists():
                        return JsonResponse({'status': 'error', 'message': f'No terms found for category: {category}'}, status=404)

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
                            logger.error(f"Error processing category term {term.id}: {str(e)}")
                            continue

                    return JsonResponse({
                        'status': 'success',
                        'message': f'Category {category} regenerated successfully',
                        'terms': updated_terms
                    })

                # Handle section edit action with improved validation
                elif action == 'section_edit':
                    logger.info(f"Processing section_edit for contract: {contract_id}, section: {section_key}")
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

                # Unknown action
                else:
                    logger.warning(f"Unknown action: {action}")
                    return JsonResponse({'status': 'error', 'message': f'Unknown action: {action}'}, status=400)

        except Exception as e:
            logger.error(f"Error in post action {action if 'action' in locals() else 'unknown'}: {str(e)}", exc_info=True)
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
        """Extract partner information from contract text with company insights"""
        try:
            # Original partner info extraction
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

            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |,  in your responses.
            Use clean, plain text only.

            Contract Text:
            <contract_text>{text[:4000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt.format(text=text[:6000])}
                ],
                max_tokens=550,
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

            # Now get company insights if we have a company name
            if partner_info['company_name'] and partner_info['company_name'] != 'Not specified':
                try:
                    # Get company insights using the method from contracts.py
                    company_info = self.get_company_insights(partner_info['company_name'])
                    if company_info:
                        partner_info['company_insights'] = company_info
                except Exception as insight_error:
                    logger.error(f"Error getting company insights: {str(insight_error)}")
                    # Continue even if insights fail - we'll still have basic info

            return partner_info

        except Exception as e:
            logger.error(f"Error extracting partner info: {str(e)}")
            return {
                'company_name': 'Not specified',
                'address': 'Not specified',
                'phone': 'Not specified',
                'email': 'Not specified'
            }

    def get_company_insights(self, company_name):
        """Get company insights using Perplexity API with OpenAI fallback"""
        try:
            # Copy the implementation from ContractStatusView.call_perplexity_api in contracts.py
            url = "https://api.perplexity.ai/chat/completions"
            
            payload = {
                "model": "sonar",
                "messages": [
                    {
                        "role": "system",
                        "content": "You're a financial research assistant providing detailed information about companies. Format your response as factual statements organized by categories: Company Overview, Financial Information, Key Leadership, Industry Position, and Recent Developments. do not include special character in your response"
                    },
                    {
                        "role": "user",
                        "content": f"Provide comprehensive company information about {company_name}. Include founding date, headquarters, business model, products/services, revenue/profit figures, market position, competitive landscape, and recent news. please do not include special character in your responses."
                    }
                ],
                "temperature": 0.2,
                "max_tokens": 1000,
                "top_p": 0.9,
                "stream": False
            }
            
            # Import settings if needed
            from django.conf import settings
            
            # Get API key from settings
            PERPLEXITY_API_KEY = getattr(settings, 'PERPLEXITY_API_KEY', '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')
            
            headers = {
                "Authorization": f"Bearer {PERPLEXITY_API_KEY}",
                "Content-Type": "application/json",
                "Accept": "application/json"
            }
            
            max_retries = 2
            retry_delay = 1  # seconds
            
            # Try Perplexity API
            for attempt in range(max_retries + 1):
                try:
                    logger.info(f"Making Perplexity API request (attempt {attempt + 1}/{max_retries + 1})")
                    response = requests.post(url, json=payload, headers=headers, timeout=30)
                    
                    if response.status_code == 200:
                        logger.info("Perplexity API request successful")
                        return response.json()
                    else:
                        logger.warning(f"Perplexity API error: {response.status_code}")
                        if attempt < max_retries:
                            time.sleep(retry_delay)
                            retry_delay *= 2
                            continue
                        break
                except Exception as e:
                    logger.error(f"Perplexity API error on attempt {attempt + 1}: {str(e)}")
                    if attempt < max_retries:
                        time.sleep(retry_delay)
                        retry_delay *= 2
                        continue
                    break
                
            # Fallback to OpenAI
            logger.info("Using OpenAI as fallback for company information")
            
            prompt = f"""
            Provide factual information about the company: {company_name}
    
            Please bold the point but not  the descriptions,  and do not include any special character in your response:

            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |,  in your responses.
            Use clean, plain text only.
            
            Please format your response with these clear sections:
    
            Company Overview
            (Include founding date, headquarters, business type, and general description)
    
            Financial Information
            (Include revenue, market valuation, and other key financial metrics if available)
    
            Key Leadership
            (Include CEO, founders, and other key executives)
    
            Industry Position
            (Include market position, main competitors, and industry standing)
    
            Recent Developments
            (Include recent news, product launches, mergers, or other significant events)
    
            Keep information factual and concise. If specific information is not known, acknowledge the limitation rather than inventing details.
            """
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a business intelligence researcher providing factual information about companies."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=1000,
                temperature=0.3
            )
            
            # Format the response to match Perplexity API format
            return {
                "choices": [
                    {
                        "message": {
                            "content": response.choices[0].message.content,
                            "role": "assistant"
                        }
                    }
                ]
            }
        
        except Exception as e:
            logger.error(f"Error getting company insights: {str(e)}")
            return None   
        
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
        """Extract clean description from term content with improved robustness."""
        try:
            if not content:
                return "Analysis of contract terms and conditions"

            # Try several patterns to extract description
            # First look for a section explicitly labeled as description
            desc_match = re.search(r'(?:DESCRIPTION|Brief description):\s*(.+?)(?=RISK|Risk assessment|Compliance|$)', content, re.DOTALL | re.IGNORECASE)
            if desc_match:
                description = desc_match.group(1).strip()
                if description:
                    return description

            # Look for numbered list item approach (1. [Description])
            desc_match = re.search(r'1\.\s*(.+?)(?=2\.|RISK|Risk|$)', content, re.DOTALL)
            if desc_match:
                description = desc_match.group(1).strip()
                if description:
                    return description

            # If no specific format is found, just return the first paragraph
            paragraphs = content.split('\n\n')
            for para in paragraphs:
                if len(para.strip()) > 10:  # Minimum length to consider a proper paragraph
                    return para.strip()

            # Fallback to returning the whole content up to 200 chars
            return content[:200].strip() or "Analysis of contract terms and conditions"
        except Exception as e:
            logger.error(f"Error extracting description: {str(e)}")
            return "Analysis of contract terms and conditions"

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

                # Initialize analytics tracking
                start_time = timezone.now()
                total_tokens = 0
                total_requests = 0

                # Create a thread pool for concurrent API calls
                # This is more compatible with Django's transaction system than pure asyncio
                with ThreadPoolExecutor(max_workers=5) as executor:
                    # Submit concurrent API requests
                    summary_future = executor.submit(
                        self.get_completion_response,
                        "summary",
                        self.create_summary_prompt(text),
                        "gpt-4o-mini"
                    )

                    deliverables_future = executor.submit(
                        self.get_completion_response,
                        "deliverables",
                        self.create_deliverables_prompt(text),
                        "gpt-4o-mini"
                    )

                    clauses_future = executor.submit(
                        self.get_completion_response,
                        "clauses",
                        self.create_clauses_prompt(text),
                        "gpt-4o-mini"
                    )

                    # Get responses and handle errors
                    try:
                        summary_response = summary_future.result()
                        total_tokens += summary_response.usage.total_tokens
                        total_requests += 1
                        summary_content = summary_response.choices[0].message.content
                    except Exception as e:
                        logger.error(f"Error in summary extraction: {str(e)}")
                        summary_content = "Could not generate summary due to an error."

                    try:
                        deliverables_response = deliverables_future.result()
                        total_tokens += deliverables_response.usage.total_tokens
                        total_requests += 1
                        deliverables_content = deliverables_response.choices[0].message.content
                    except Exception as e:
                        logger.error(f"Error in deliverables extraction: {str(e)}")
                        deliverables_content = "Could not extract deliverables due to an error."

                    try:
                        clauses_response = clauses_future.result()
                        total_tokens += clauses_response.usage.total_tokens
                        total_requests += 1
                        clauses_content = clauses_response.choices[0].message.content
                    except Exception as e:
                        logger.error(f"Error in clauses extraction: {str(e)}")
                        clauses_content = "Could not extract clauses due to an error."

                    # Process responses
                    deliverables_data = self.process_deliverables_response(deliverables_content)
                    clauses_data = self.process_clauses_response(clauses_content)

                # Clear existing data
                ExtractedData.objects.filter(contract=contract).delete()
                ContractClause.objects.filter(contract=contract).delete()

                # Define categories and process terms concurrently
                categories = self.get_extraction_categories()

                # Prepare batches for concurrent term processing
                term_batches = []
                for db_category, config in categories.items():
                    for term_name in config['terms']:
                        term_batches.append((db_category, term_name, config, text))

                # Process term batches concurrently in smaller chunks
                # to avoid overwhelming the OpenAI API
                batch_size = 5  # Process 5 terms at a time
                analytics_tracking = {
                    'risk_counts': {'HIGH': 0, 'MEDIUM': 0, 'LOW': 0},
                    'compliance_counts': {'COMPLIANT': 0, 'NON-COMPLIANT': 0},
                    'category_counts': {},
                    'term_frequency': {},
                    'total_terms': 0
                }

                # Initialize category counts
                for db_category in categories.keys():
                    analytics_tracking['category_counts'][db_category] = 0

                for i in range(0, len(term_batches), batch_size):
                    current_batch = term_batches[i:i+batch_size]

                    with ThreadPoolExecutor(max_workers=batch_size) as term_executor:
                        term_futures = []
                        for db_category, term_name, config, text in current_batch:
                            display_category = self.get_display_category(db_category)
                            term_prompt = self.create_term_prompt(display_category, term_name, text)

                            term_futures.append(
                                term_executor.submit(
                                    self.get_completion_response,
                                    f"term_{term_name}",
                                    term_prompt,
                                    "gpt-4o-mini"
                                )
                            )

                    # Process completed term futures
                    for idx, future in enumerate(term_futures):
                        try:
                            db_category, term_name, _, _ = current_batch[idx]
                            response = future.result()

                            # Track tokens and requests
                            total_tokens += response.usage.total_tokens
                            total_requests += 1

                            # Extract and process content
                            content = response.choices[0].message.content

                            # Process term response
                            description = self.extract_description(content)
                            risk = self.extract_risk_level(content) or 'LOW'
                            compliance = self.extract_compliance_status(content) or 'COMPLIANT'

                            # Create database record
                            ExtractedData.objects.create(
                                contract=contract,
                                term=term_name,
                                description=description,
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
                            analytics_tracking['term_frequency'][term_name] = analytics_tracking['term_frequency'].get(term_name, 0) + 1
                            analytics_tracking['total_terms'] += 1

                        except Exception as e:
                            logger.error(f"Error processing term {current_batch[idx][1]}: {str(e)}")
                            continue

                # Create clauses and deliverables from processed data
                self.create_clauses_from_data(contract, clauses_data)
                self.create_deliverables_from_data(contract, deliverables_data)

                # Update analytics and file statistics
                self.update_analytics_and_stats(contract, start_time, total_tokens, total_requests, analytics_tracking)

                # Return processed data
                return {
                    'terms': list(ExtractedData.objects.filter(contract=contract).values()),
                    'analytics': analytics_tracking,
                    'clauses': clauses_data,
                    'deliverables': deliverables_data,
                    'summary': summary_content
                }

        except Exception as e:
            logger.error(f"Error in extract_and_assess: {str(e)}")
            raise

    # Add these helper methods
    def get_completion_response(self, request_name, prompt, model):
        """Make API call to OpenAI with better error handling and retries"""
        max_retries = 3
        retry_delay = 1

        for attempt in range(max_retries):
            try:
                logger.info(f"Making OpenAI API call for {request_name} (attempt {attempt+1})")

                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": "You are a contract analysis expert providing comprehensive analysis. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=500,
                    temperature=0.3
                )

                return response

            except Exception as e:
                logger.error(f"API error for {request_name} (attempt {attempt+1}): {str(e)}")
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (2 ** attempt))  # Exponential backoff
                else:
                    raise
                
        # Shouldn't reach here due to the raise in the loop, but just in case
        raise Exception(f"Failed to get completion for {request_name} after {max_retries} attempts")

    def create_summary_prompt(self, text):
        return f"""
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

    def create_deliverables_prompt(self, text):
        return f"""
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

    def create_clauses_prompt(self, text):
        return f"""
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

    def create_term_prompt(self, display_category, term_name, text):
        return f"""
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

    def get_extraction_categories(self):
        """Return categories for extraction"""
        return {
            'document_identification': {
                "terms": [
                    "Contract Type", "Document References", "Contract Number",
                    "Agreement Date", "Version Number"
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
        

    def get_display_category(self, db_category):
        """Get display category name from database category"""
        category_mapping = {
            'document_identification': 'Document Identification',
            'commercial_details': 'Commercial Details',
            'duration_renewals': 'Duration Renewals',
            'supplier_compliance': 'Supplier Compliance',
            'risk_liability': 'Risk Liability',
            'operational_technical': 'Operational Technical',
            'special_considerations': 'Special Considerations'
        }
        return category_mapping.get(db_category, db_category.replace('_', ' ').title())

    def create_clauses_from_data(self, contract, clauses_data):
        """Create clause records from processed data"""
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

    def create_deliverables_from_data(self, contract, deliverables_data):
        """Create deliverables from processed data"""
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

    def update_analytics_and_stats(self, contract, start_time, total_tokens, total_requests, analytics_tracking):
        """Update analytics and file statistics"""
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
                'category_distribution': analytics_tracking['category_counts'],
                'model_name': 'gpt-4o-mini',
                'model_version': 'latest'
            }
        )

        if not created:
            analytics.total_tokens += total_tokens
            analytics.total_requests += total_requests
            analytics.save()

        # Update file statistics
        file_stats = FileStatistics.objects.get_or_create(contract=contract)[0]
        file_stats.extraction_duration = timezone.now() - start_time
        file_stats.model_name = 'gpt-4o-mini'
        file_stats.model_version = 'latest'
        file_stats.total_tokens = total_tokens
        file_stats.total_requests = total_requests
        file_stats.average_response_time = (timezone.now() - start_time).total_seconds() / total_requests if total_requests > 0 else 0
        file_stats.completion_percentage = (analytics_tracking['total_terms'] / len(self.get_extraction_categories()) * 100)
        file_stats.save()

        # Update contract status
        contract.status = 'completed'
        contract.processing_metadata = {
            'last_extraction': timezone.now().isoformat(),
            'terms_extracted': analytics_tracking['total_terms'],
            'categories_covered': list(self.get_extraction_categories().keys()),
            'analytics_summary': {
                'risk_distribution': analytics_tracking['risk_counts'],
                'compliance_rate': (analytics_tracking['compliance_counts']['COMPLIANT'] / 
                                 analytics_tracking['total_terms'] * 100) 
                                 if analytics_tracking['total_terms'] > 0 else 0
            }
        }
        contract.save()

        
    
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
        
        
    def handle_term_redo(self, request, contract_id):
        """Handle regeneration of individual terms."""
        try:
            term_id = request.POST.get('term_id')
            if not term_id:
                return JsonResponse({'status': 'error', 'message': 'Term ID is required'}, status=400)

            contract = get_object_or_404(Contract, id=contract_id)
            term = get_object_or_404(ExtractedData, id=term_id, contract=contract)
            combined_text = self.combine_inputs(contract)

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
                    {"role": "system", "content": "You are a contract analysis expert."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=800,
                temperature=0.2
            )

            new_content = response.choices[0].message.content

            # Update term with new data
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

    # Check file  access
    def check_file_access(self, request, contract_id):
        """Check if the contract file exists and enforce admin-only access if not."""
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Check if file exists
            file_exists = False
            if contract.file:
                try:
                    if os.path.exists(contract.file.path):
                        file_exists = True
                except Exception as e:
                    logger.error(f"Error checking file existence: {str(e)}")
            
            # If file doesn't exist, enforce admin-only access
            if not file_exists:
                # Check if user is admin
                is_admin = request.user.is_authenticated and request.user.is_staff
                
                # Check for valid token as alternative access method
                token = request.GET.get('token')
                has_valid_token = False
                if token:
                    # Check if token matches contract's view_token
                    has_valid_token = (hasattr(contract, 'view_token') and 
                                      contract.view_token == token)
                
                if not is_admin and not has_valid_token:
                    return {
                        'access_granted': False,
                        'reason': 'file_missing',
                        'message': 'Contract file is missing and you do not have admin access.',
                        'redirect_url': reverse('pages:access_denied') + f'?reason=file_missing&id={contract_id}'
                    }
            
            return {
                'access_granted': True,
                'contract': contract
            }

        except Contract.DoesNotExist:
            return {
                'access_granted': False,
                'reason': 'not_found',
                'message': 'Contract not found.',
                'redirect_url': reverse('pages:access_denied') + '?reason=not_found'
            }
        except Exception as e:
            logger.error(f"Error in access check: {str(e)}")
            return {
                'access_granted': False,
                'reason': 'error',
                'message': f'Error checking access: {str(e)}',
                'redirect_url': reverse('pages:access_denied') + '?reason=error'
            }
    
class AccessDeniedView(View):
    """View to handle access denied scenarios"""
    
    def get(self, request):
        reason = request.GET.get('reason', 'unknown')
        contract_id = request.GET.get('id')
        
        context = {
            'reason': reason,
            'contract_id': contract_id,
            'message': self.get_reason_message(reason)
        }
        
        return render(request, 'contracts/access_denied.html', context)
    
    def get_reason_message(self, reason):
        messages = {
            'file_missing': 'The requested contract file is missing. Only administrators can access contracts with missing files.',
            'not_found': 'The requested contract could not be found.',
            'error': 'An error occurred while checking access permissions.',
            'unknown': 'Access denied for unknown reason.'
        }
        return messages.get(reason, messages['unknown'])
    

# Contract Access
class ContractAccessCheckView(View):
    """API endpoint to check access rights for contracts"""
    
    def get(self, request, contract_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Check if file exists
            file_exists = False
            if contract.file:
                try:
                    if os.path.exists(contract.file.path):
                        file_exists = True
                except Exception as e:
                    logger.error(f"Error checking file existence: {str(e)}")
            
            # Check admin status
            is_admin = request.user.is_authenticated and request.user.is_staff
            
            # Check token
            token = request.GET.get('token')
            has_valid_token = False
            if token:
                has_valid_token = (hasattr(contract, 'view_token') and 
                                  contract.view_token == token)
            
            if not file_exists and not is_admin and not has_valid_token:
                return JsonResponse({
                    'status': 'error',
                    'code': 'FILE_MISSING',
                    'message': 'Contract file is missing',
                    'is_admin': is_admin,
                    'access_granted': False
                })
            
            return JsonResponse({
                'status': 'success',
                'file_exists': file_exists,
                'is_admin': is_admin,
                'has_token': has_valid_token,
                'access_granted': True
            })
            
        except Contract.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'code': 'NOT_FOUND',
                'message': 'Contract not found',
                'access_granted': False
            }, status=404)
        except Exception as e:
            logger.error(f"Error in access check API: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'code': 'SERVER_ERROR',
                'message': str(e),
                'access_granted': False
            }, status=500)    

    