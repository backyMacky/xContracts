# Standard library imports
import json
from datetime import date, timedelta, datetime
import logging
import os
import uuid
import csv
from io import BytesIO
import re
from decimal import Decimal
import requests
import time

# Django imports
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse, FileResponse
from django.urls import reverse
from django.views import View
from django.views.generic import ListView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.utils import timezone
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.contrib import messages
from django.core.files.base import ContentFile
from django.core.cache import cache
from django.db.models import Count, Q
from django.core.mail import EmailMultiAlternatives
 
# Third-party library imports
from docx import Document
from docx.shared import RGBColor, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from openpyxl import Workbook
from openpyxl.styles import Font, Border, Side

# Local imports
from django.conf import settings
from rizz.pages.models import (
    Contract, ContractCompanyInfo, ContractDeliverable, 
    ContractLearningFeedback, ExtractedData, 
    ExportedDocument, ContractClause
)
from rizz.pages.views.extraction import client as existing_client
from openai import OpenAI
from config.settings.base import OPENAI_API_KEY
            

# Set up logger
logger = logging.getLogger(__name__)

# Initialize OpenAI client
OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY', settings.OPENAI_API_KEY)
client = OpenAI(api_key=OPENAI_API_KEY)

# Perplexity API key should be stored in environment variables or settings
PERPLEXITY_API_KEY = os.environ.get('PERPLEXITY_API_KEY', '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')


class RecentContractsView(ListView):
    """View for displaying recent contracts - accessible without authentication"""
    model = Contract
    template_name = 'contracts/recent_contracts.html'
    context_object_name = 'recent_contracts'
    paginate_by = 12  # Show 12 contracts per page

    def get_queryset(self):
        """Show recent completed contracts for public view"""
        queryset = Contract.objects.filter(status='completed')
        
        # Apply search filter if provided
        search_query = self.request.GET.get('search')
        if search_query:
            queryset = queryset.filter(
                Q(title__icontains=search_query) | 
                Q(file_name__icontains=search_query)
            )
        
        # Apply status filter if provided
        status_filter = self.request.GET.getlist('status')
        if status_filter:
            queryset = queryset.filter(status__in=status_filter)
        
        # Apply file type filter if provided
        file_type_filter = self.request.GET.getlist('file_type')
        if file_type_filter:
            queryset = queryset.filter(file_type__in=file_type_filter)
        
        return queryset.order_by('-uploaded_at')

    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)
        
        # Get counts for different statuses
        context['total_contracts'] = Contract.objects.count()
        context['completed_count'] = Contract.objects.filter(status='completed').count()
        context['in_progress_contracts'] = Contract.objects.filter(status='processing').count()
        
        # Get count of contracts with high risk terms
        context['high_risk_contracts'] = Contract.objects.filter(
            extracted_items__risk='HIGH'
        ).distinct().count()
        
        # Calculate last 7 days metrics
        seven_days_ago = timezone.now() - timezone.timedelta(days=7)
        context['recent_uploads'] = Contract.objects.filter(
            uploaded_at__gte=seven_days_ago
        ).count()
        
        # Include any search parameters in context
        context['search_query'] = self.request.GET.get('search', '')
        context['selected_statuses'] = self.request.GET.getlist('status')
        context['selected_file_types'] = self.request.GET.getlist('file_type')
        
        return context

class ContractRatingView(View):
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

class ContractStatusView(View):
    """Enhanced status view with improved error handling and detailed status information"""
    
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
                    'ready_for_step2': False,
                    'processing_percentage': 0
                }, status=400)
            
            # Get file statistics for better progress tracking
            try:
                file_stats = contract.file_statistics
            except:
                # Create file statistics if they don't exist
                from rizz.pages.models import FileStatistics
                file_stats = FileStatistics.objects.create(
                    contract=contract,
                    file_name=contract.file_name,
                    file_size=contract.file_size,
                    status=contract.status
                )
            
            # Determine if contract is ready for step 2
            # Contract must be completed and have extracted data
            extracted_data_exists = ExtractedData.objects.filter(contract=contract).exists()
            clauses_exist = ContractClause.objects.filter(contract=contract).exists()
            ready_for_step2 = contract.status == 'completed' and (extracted_data_exists or clauses_exist)
            
            # For debugging: Track empty data cases
            if contract.status == 'completed' and not extracted_data_exists and not clauses_exist:
                logger.warning(f"Contract {contract_id} marked as completed but has no extracted data or clauses")
            
            # Calculate processing percentage based on actual progress
            processing_percentage = self._calculate_processing_percentage(contract)
            
            # If we've calculated high progress but don't have data, adjust it down
            if processing_percentage > 75 and not extracted_data_exists and not clauses_exist:
                processing_percentage = 75
            
            # If ready for step 2, ensure 100%
            if ready_for_step2:
                processing_percentage = 100
            
            # Update file statistics with the current processing percentage
            if file_stats:
                file_stats.completion_percentage = processing_percentage
                file_stats.save()
            
            # Enhance response with more metadata
            response_data = {
                'status': 'success',
                'contract_status': contract.status,
                'file_exists': True,
                'file_name': contract.file_name,
                'file_type': contract.file_type,
                'file_size': contract.file_size,
                'ready_for_step2': ready_for_step2,
                'processing_percentage': processing_percentage,
                'extracted_data_count': ExtractedData.objects.filter(contract=contract).count(),
                'clauses_count': ContractClause.objects.filter(contract=contract).count(),
                'timestamp': timezone.now().isoformat(),
                'redirect_url': f"/pages/contracts/{contract_id}/extraction/?step=1" if ready_for_step2 else None,
                'message': 'Contract is ready for step 2' if ready_for_step2 else 'Contract is still processing'
            }
            
            # Log status for debugging
            logger.info(f"Contract status for {contract_id}: {contract.status}, ready: {ready_for_step2}, progress: {processing_percentage}%")
            
            return JsonResponse(response_data)
            
        except Contract.DoesNotExist:
            logger.error(f"Contract not found: {contract_id}")
            return JsonResponse({
                'status': 'error',
                'message': 'Contract not found. Please upload a file.',
                'contract_status': 'failed',
                'ready_for_step2': False,
                'processing_percentage': 0
            }, status=404)
        except Exception as e:
            logger.error(f"Error checking contract status: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': f'An error occurred while checking the contract status: {str(e)}',
                'contract_status': 'failed',
                'ready_for_step2': False,
                'processing_percentage': 0
            }, status=500)
    
    def post(self, request, contract_id):
        """
        Handle POST requests for contract status and company information
        """
        try:
            # Log request details for debugging
            logger.info(f"POST request to /contracts/{contract_id}/status/")
            
            # Parse the request data based on content type
            if request.content_type and 'application/json' in request.content_type:
                try:
                    data = json.loads(request.body)
                    logger.debug(f"Parsed JSON data: {data}")

                    # Handle start_processing request
                    if data.get('start_processing'):
                        contract = get_object_or_404(Contract, id=contract_id)
                        # Update contract status to processing
                        contract.status = 'processing'
                        contract.save()
                        return JsonResponse({
                            'status': 'success',
                            'message': 'Contract processing started',
                            'contract_id': contract_id
                        })

                    # Handle company_name request for Perplexity AI integration
                    company_name = data.get('company_name')
                    if company_name:
                        logger.info(f"Generating company info for: {company_name}")
                        
                        # Call Perplexity API to get company information
                        perplexity_response = self.call_perplexity_api(company_name, contract_id)
                        
                        return JsonResponse({
                            'status': 'success',
                            'company_name': company_name,
                            'response': perplexity_response
                        })

                    return JsonResponse({
                        'status': 'error',
                        'message': 'Missing required parameters'
                    }, status=400)

                except json.JSONDecodeError:
                    logger.error(f"JSON decode error")
                    return JsonResponse({
                        'status': 'error',
                        'message': 'Invalid JSON data'
                    }, status=400)
            else:
                # Handle form data
                if request.POST.get('start_processing'):
                    contract = get_object_or_404(Contract, id=contract_id)
                    contract.status = 'processing'
                    contract.save()
                    return JsonResponse({
                        'status': 'success',
                        'message': 'Contract processing started',
                        'contract_id': contract_id
                    })

                company_name = request.POST.get('company_name')
                if company_name:
                    # Call Perplexity API to get company information
                    perplexity_response = self.call_perplexity_api(company_name, contract_id)
                    
                    return JsonResponse({
                        'status': 'success',
                        'company_name': company_name,
                        'response': perplexity_response
                    })

                return JsonResponse({
                    'status': 'error',
                    'message': 'Missing required parameters'
                }, status=400)

        except Exception as e:
            logger.error(f"Error in contract status request: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
    

    def call_perplexity_api(self, company_name, contract_id):
        """Call the Perplexity AI API to get company information with GPT fallback."""
        # Log the request
        logger.info(f"Attempting to fetch company information for: {company_name}")

        # Get the contract
        try:
            contract = Contract.objects.get(id=contract_id)
        except Contract.DoesNotExist:
            logger.error(f"Contract {contract_id} not found when fetching company info")
            return {
                "status": "error", 
                "message": "Contract not found",
                "choices": [{
                    "message": {
                        "content": f"Unable to retrieve information for {company_name} - contract not found."
                    }
                }]
            }

        # Define Perplexity API endpoint and parameters
        url = "https://api.perplexity.ai/chat/completions"

        # Enhanced prompt that specifically requests clean formatting without special characters
        prompt = f"""
        Provide comprehensive company information about {company_name}.

        Format your response as plain text in clear sections:

        COMPANY OVERVIEW
        Include founding date, headquarters, business model, products/services.

        FINANCIAL INFORMATION
        Include revenue, market valuation, and other financial metrics if available.

        KEY LEADERSHIP
        Include CEO, founders, and other executives.

        INDUSTRY POSITION
        Include market position, competitors, and industry standing.

        RECENT DEVELOPMENTS
        Include recent news, product launches, or significant events.

        IMPORTANT: 
        - Do not use markdown formatting or any special characters
        - Do not use # symbols, asterisks, or any other formatting characters
        - Do not include reference notations like [1] or [1][3]
        - Use simple plain text only
        """

        payload = {
            "model": "sonar",
            "messages": [
                {
                    "role": "system",
                    "content": "You're a financial research assistant providing detailed information about companies. Format your response as factual statements organized by sections. Do not use special characters, markdown formatting, reference notations, or any formatting symbols."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0.2,
            "max_tokens": 1000,
            "top_p": 0.9,
            "stream": False
        }

        headers = {
            "Authorization": f"Bearer {PERPLEXITY_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }

        max_retries = 2
        retry_delay = 1  # seconds
        company_info = None

        # First attempt: Try the Perplexity API
        for attempt in range(max_retries + 1):
            try:
                logger.info(f"Making Perplexity API request (attempt {attempt + 1}/{max_retries + 1})")
                response = requests.post(url, json=payload, headers=headers, timeout=30)

                # Check for successful response
                if response.status_code == 200:
                    logger.info("Perplexity API request successful")
                    # Process the response to further clean any special characters
                    perplexity_data = response.json()

                    # Further clean the content if present
                    if (perplexity_data.get('choices') and 
                        perplexity_data['choices'][0].get('message') and 
                        perplexity_data['choices'][0]['message'].get('content')):

                        content = perplexity_data['choices'][0]['message']['content']

                        # Clean specific formatting characters that might remain
                        content = content.replace('**', '')  # Remove bold markers
                        content = re.sub(r'\[\d+\](?:\[\d+\])*', '', content)  # Remove reference notations
                        content = content.replace('*', '')  # Remove italics markers
                        content = content.replace('_', '')  # Remove other underscores
                        content = re.sub(r'#+ ', '', content)  # Remove markdown headers

                        # Update the content in the response
                        perplexity_data['choices'][0]['message']['content'] = content

                    company_info = perplexity_data
                    break
                else:
                    error_msg = f"Perplexity API error: {response.status_code}"
                    if response.text:
                        try:
                            error_data = response.json()
                            error_msg += f" - {json.dumps(error_data)}"
                        except:
                            error_msg += f" - {response.text}"

                    logger.warning(error_msg)

                    # If not the last attempt, wait and retry
                    if attempt < max_retries:
                        time.sleep(retry_delay)
                        retry_delay *= 2  # Exponential backoff
                        continue
                    
                    # If we've run out of retries, move to fallback
                    break
            except Exception as e:
                logger.error(f"Perplexity API error on attempt {attempt + 1}: {str(e)}")
                # If not the last attempt, wait and retry
                if attempt < max_retries:
                    time.sleep(retry_delay)
                    retry_delay *= 2  # Exponential backoff
                    continue
                # If we've run out of retries, move to fallback
                break

        # If Perplexity API failed, fallback to OpenAI GPT
        if not company_info:
            logger.info("Perplexity API failed, using OpenAI GPT as fallback")

            try:
                # Create the same prompt for GPT
                clean_prompt = f"""
                Provide factual information about the company: {company_name}

                Please format your response with these clear sections:

                COMPANY OVERVIEW
                (Include founding date, headquarters, business type, and general description)

                FINANCIAL INFORMATION
                (Include revenue, market valuation, and other key financial metrics if available)

                KEY LEADERSHIP
                (Include CEO, founders, and other key executives)

                INDUSTRY POSITION
                (Include market position, main competitors, and industry standing)

                RECENT DEVELOPMENTS
                (Include recent news, product launches, mergers, or other significant events)

                IMPORTANT:
                - Do not use markdown formatting or any special characters
                - Do not use # symbols, asterisks, or any other formatting characters 
                - Do not include reference notations like [1] or [1][3]
                - Use simple plain text only
                """

                response = client.chat.completions.create(
                    model="gpt-4o-mini",  # Use a smaller/faster model as this is a fallback
                    messages=[
                        {"role": "system", "content": "You are a business intelligence researcher providing factual information about companies. Use plain text only without markdown, special characters, or reference notations."},
                        {"role": "user", "content": clean_prompt}
                    ],
                    max_tokens=1000,
                    temperature=0.3
                )

                # Format the response to match Perplexity API format
                content = response.choices[0].message.content

                # Clean any remaining special characters
                content = content.replace('**', '')  # Remove bold markers
                content = re.sub(r'\[\d+\](?:\[\d+\])*', '', content)  # Remove reference notations
                content = content.replace('*', '')  # Remove italics markers
                content = content.replace('_', '')  # Remove other underscores
                content = re.sub(r'#+ ', '', content)  # Remove markdown headers

                company_info = {
                    "choices": [
                        {
                            "message": {
                                "content": content,
                                "role": "assistant"
                            }
                        }
                    ],
                    "source": "openai_fallback"
                }

                logger.info("Successfully generated company information using GPT fallback")

            except Exception as fallback_error:
                logger.error(f"GPT fallback error: {str(fallback_error)}")

                # Final fallback: Return a simple error message with formatted structure
                company_info = {
                    "choices": [
                        {
                            "message": {
                                "content": f"""
    COMPANY OVERVIEW
    Information about {company_name} could not be retrieved at this time.

    FINANCIAL INFORMATION
    Financial details are not available.

    KEY LEADERSHIP
    Leadership information is not available.

    INDUSTRY POSITION
    Industry position details are not available.

    RECENT DEVELOPMENTS
    Recent developments are not available.

    The contract analysis will continue with the information available.
    """,
                                "role": "assistant"
                            }
                        }
                    ],
                    "source": "error_fallback",
                    "error": f"Failed to retrieve company information: {str(fallback_error)}"
                }

                logger.info("Returning default fallback company information due to all failures")

        # Now that we have company_info (either from Perplexity, OpenAI, or error fallback),
        # save it to the database using a transaction
        try:
            with transaction.atomic():
                # Process the company_info to extract structured data
                processed_data = self.process_company_info(company_info)

                # Check if company information already exists
                try:
                    company_info_record = ContractCompanyInfo.objects.get(contract=contract)
                    # Update existing record
                    company_info_record.company_name = company_name
                    company_info_record.raw_data = company_info
                    company_info_record.processed_data = processed_data
                    company_info_record.source = company_info.get('source', 'perplexity')
                    company_info_record.last_updated = timezone.now()
                    company_info_record.save()
                    logger.info(f"Updated company information for {company_name} in contract {contract_id}")
                except ContractCompanyInfo.DoesNotExist:
                    # Create new record
                    ContractCompanyInfo.objects.create(
                        contract=contract,
                        company_name=company_name,
                        raw_data=company_info,
                        processed_data=processed_data,
                        source=company_info.get('source', 'perplexity'),
                        last_updated=timezone.now()
                    )
                    logger.info(f"Created new company information for {company_name} in contract {contract_id}")

                # Mark data as persisted
                company_info['data_persisted'] = True

        except Exception as db_error:
            logger.error(f"Database error saving company info: {str(db_error)}")
            # Add indication that data was not persisted
            company_info['data_persisted'] = False
            # Ensure the error doesn't prevent returning the company info

        # Return the company information to the caller
        return company_info

    def process_company_info(self, company_info):
        """Process and structure company information from API response"""
        processed_data = {
            'company_overview': '',
            'financial_information': '',
            'key_leadership': '',
            'industry_position': '',
            'recent_developments': ''
        }

        try:
            if not company_info or not company_info.get('choices'):
                return processed_data

            content = company_info['choices'][0]['message']['content']

            # Define section patterns
            section_patterns = {
                'company_overview': [r'COMPANY\s+OVERVIEW', r'ABOUT', r'COMPANY\s+INFORMATION'],
                'financial_information': [r'FINANCIAL\s+INFORMATION', r'FINANCIALS', r'REVENUE', r'FINANCIAL'],
                'key_leadership': [r'KEY\s+LEADERSHIP', r'LEADERSHIP', r'EXECUTIVES', r'MANAGEMENT'],
                'industry_position': [r'INDUSTRY\s+POSITION', r'MARKET\s+POSITION', r'COMPETITION', r'INDUSTRY'],
                'recent_developments': [r'RECENT\s+DEVELOPMENTS', r'RECENT', r'DEVELOPMENTS', r'NEWS']
            }

            # Split content into lines
            lines = content.split('\n')
            current_section = None

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                # Check if this line is a section header
                section_found = False
                for section, patterns in section_patterns.items():
                    if any(re.search(pattern, line, re.IGNORECASE) for pattern in patterns):
                        current_section = section
                        section_found = True
                        break

                if section_found:
                    continue

                # Add content to current section
                if current_section and current_section in processed_data:
                    if processed_data[current_section]:
                        processed_data[current_section] += '\n' + line
                    else:
                        processed_data[current_section] = line

            return processed_data

        except Exception as e:
            logger.error(f"Error processing company info: {str(e)}")
            return processed_data


    
    def _calculate_processing_percentage(self, contract):
        """
        Calculate the processing percentage based on contract state and actual data
        This provides a more accurate progress indication
        """
        if contract.status == 'completed':
            return 100
        elif contract.status == 'failed':
            return 0
        
        # Base percentage on actual extracted data
        extracted_data_count = ExtractedData.objects.filter(contract=contract).count()
        clauses_count = ContractClause.objects.filter(contract=contract).count()
        partner_info_exists = ContractClause.objects.filter(contract=contract, title='Partner Information').exists()
        
        # Initial progress just for starting - minimum 10%
        base_progress = 10
        
        # Add progress for having a file and initial processing
        if contract.status == 'processing':
            base_progress = 25
        
        # Add progress for partnership extraction
        if partner_info_exists:
            base_progress += 15
        
        # Calculate progress based on extraction data
        data_based_progress = 0
        if extracted_data_count > 0:
            # Expected about 30-40 terms in a typical contract
            expected_terms = 35
            # Calculate percentage of expected terms extracted with a cap
            data_based_progress = min(50, (extracted_data_count / expected_terms) * 50)
        
        # Add progress for clause extraction
        clause_progress = 0
        if clauses_count > 0:
            # Expected about 10-15 clauses in a typical contract
            expected_clauses = 12
            # Calculate percentage with a cap
            clause_progress = min(20, (clauses_count / expected_clauses) * 20)
        
        # Combine all progress factors
        total_progress = base_progress + data_based_progress + clause_progress
        
        # Cap at 95% unless status is completed
        if contract.status != 'completed' and total_progress > 95:
            total_progress = 95
        
        return total_progress

 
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

    # Export docx format
    def export_docx(self, data, filename):
        doc = Document()
        try:
            # Add title and document properties
            title = doc.add_heading('Contract Analysis Report', 0)
            title.alignment = WD_ALIGN_PARAGRAPH.CENTER

            # Add metadata
            doc.add_paragraph(f"Generated on: {data['metadata']['generated_date']}")
            doc.add_paragraph(f"Contract: {data['metadata']['contract_title']}")
            doc.add_paragraph(f"Status: {data['metadata']['status'].title()}")
            doc.add_paragraph()

            # STEP 1: Partner Information and Deliverables
            doc.add_heading('Step 1: Contract Overview', 1)

            # Partner Information
            doc.add_heading('Partner Information', 2)
            partner_table = doc.add_table(rows=4, cols=2)
            partner_table.style = 'Table Grid'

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

            doc.add_paragraph()

            # Key Deliverables
            doc.add_heading('Key Deliverables', 2)
            if data.get('deliverables') and len(data['deliverables']) > 0:
                deliverables_table = doc.add_table(rows=1, cols=3)
                deliverables_table.style = 'Table Grid'

                # Add header row
                header_cells = deliverables_table.rows[0].cells
                header_cells[0].text = 'Title'
                header_cells[1].text = 'Description'
                header_cells[2].text = 'Timeline'

                # Make headers bold
                for cell in header_cells:
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.bold = True

                # Add deliverable rows
                for deliverable in data['deliverables']:
                    if not isinstance(deliverable, dict):
                        continue

                    row_cells = deliverables_table.add_row().cells
                    row_cells[0].text = self.clean_text(deliverable.get('title', 'Untitled'))
                    row_cells[1].text = self.clean_text(deliverable.get('description', ''))
                    row_cells[2].text = self.clean_text(deliverable.get('timeline', 'Not specified'))
            else:
                doc.add_paragraph("No deliverables found")

            doc.add_paragraph()

            # Contract Clauses
            doc.add_heading('Contract Clauses', 2)

            # Standard Clauses
            doc.add_heading('Standard Clauses', 3)
            if data['clauses'].get('standard') and len(data['clauses']['standard']) > 0:
                for clause in data['clauses']['standard']:
                    if not isinstance(clause, dict):
                        continue

                    doc.add_heading(self.clean_text(clause.get('title', 'Untitled Clause')), 4)
                    doc.add_paragraph(self.clean_text(clause.get('content', '')))

                    # Add relevant terms if available
                    terms = []
                    if clause.get('payment_term'):
                        terms.append(('Payment Terms', clause['payment_term']))
                    if clause.get('start_date'):
                        terms.append(('Start Date', str(clause['start_date'])))
                    if clause.get('end_date'):
                        terms.append(('End Date', str(clause['end_date'])))
                    if clause.get('contractual_parties'):
                        terms.append(('Contractual Parties', clause['contractual_parties']))

                    if terms:
                        terms_table = doc.add_table(rows=len(terms), cols=2)
                        terms_table.style = 'Table Grid'

                        for i, (label, value) in enumerate(terms):
                            row = terms_table.rows[i]
                            row.cells[0].text = label
                            row.cells[1].text = self.clean_text(str(value))

                    doc.add_paragraph()
            else:
                doc.add_paragraph("No standard clauses found")

            doc.add_paragraph()

            # Advanced Clauses
            doc.add_heading('Advanced Clauses', 3)
            if data['clauses'].get('advanced') and len(data['clauses']['advanced']) > 0:
                for clause in data['clauses']['advanced']:
                    if not isinstance(clause, dict):
                        continue

                    doc.add_heading(self.clean_text(clause.get('title', 'Untitled Clause')), 4)
                    doc.add_paragraph(self.clean_text(clause.get('content', '')))

                    # Add relevant terms if available
                    terms = []
                    if clause.get('minimum_commitment'):
                        terms.append(('Minimum Commitment', clause['minimum_commitment']))
                    if clause.get('volume_discounts'):
                        terms.append(('Volume Discounts', clause['volume_discounts']))
                    if clause.get('governing_law'):
                        terms.append(('Governing Law', clause['governing_law']))

                    if terms:
                        terms_table = doc.add_table(rows=len(terms), cols=2)
                        terms_table.style = 'Table Grid'

                        for i, (label, value) in enumerate(terms):
                            row = terms_table.rows[i]
                            row.cells[0].text = label
                            row.cells[1].text = self.clean_text(str(value))

                    doc.add_paragraph()
            else:
                doc.add_paragraph("No advanced clauses found")

            doc.add_paragraph()

            # STEP 2: Analysis Summary and Extracted Terms
            doc.add_heading('Step 2: Detailed Analysis', 1)

            # Add Summary Sections
            for section_key, section in data['summary_sections'].items():
                if section and isinstance(section, dict) and section.get('content'):
                    title_text = section.get('title', section_key.replace('_', ' ').title())
                    doc.add_heading(title_text, 2)
                    doc.add_paragraph(self.clean_text(section['content']))
                    doc.add_paragraph()

            # Extracted Terms Analysis
            doc.add_heading('Extracted Terms Analysis', 2)

            # Process each category
            for category, terms in data.get('categorized_terms', {}).items():
                if terms and len(terms) > 0:
                    doc.add_heading(category, 3)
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

                    # Add term rows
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

            # Summary Statistics
            doc.add_heading('Analysis Statistics', 2)

            # Risk Analysis
            doc.add_heading('Risk Analysis', 3)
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

            # Compliance Analysis
            doc.add_heading('Compliance Analysis', 3)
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

            # Processing Information
            doc.add_heading('Processing Information', 2)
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

    # Export in json format
    def export_json(self, data, filename):
        """Export data as JSON with proper structure and reliable serialization"""
        try:
            # Prepare comprehensive export data structure with step-by-step approach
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
                "step1": {
                    "partner_info": {
                        "company_name": data.get('partner_info', {}).get('company_name', 'Not specified'),
                        "address": data.get('partner_info', {}).get('address', 'Not specified'),
                        "phone": data.get('partner_info', {}).get('phone', 'Not specified'),
                        "email": data.get('partner_info', {}).get('email', 'Not specified')
                    },
                    "deliverables": [],
                    "clauses": {
                        "standard": [],
                        "advanced": []
                    }
                },
                "step2": {
                    "summary_sections": {},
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
                    }
                },
                "processing_metadata": {
                    "last_analyzed": data.get('processing_metadata', {}).get('last_analyzed', 'N/A'),
                    "processing_duration": data.get('processing_metadata', {}).get('processing_duration', 'N/A'),
                    "model_name": data.get('processing_metadata', {}).get('model_name', 'N/A'),
                    "model_version": data.get('processing_metadata', {}).get('model_version', 'N/A')
                }
            }

            # Process deliverables with validation - Step 1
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
                        export_data["step1"]["deliverables"].append(clean_deliverable)

            # Process standard clauses - Step 1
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
                        export_data["step1"]["clauses"]["standard"].append(clean_clause)

            # Process advanced clauses - Step 1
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
                        export_data["step1"]["clauses"]["advanced"].append(clean_clause)

            # Process summary sections - Step 2
            summary_sections = data.get('summary_sections', {})
            if isinstance(summary_sections, dict):
                for section_key, section in summary_sections.items():
                    if isinstance(section, dict):
                        export_data["step2"]["summary_sections"][section_key] = {
                            "title": section.get('title', section_key.replace('_', ' ').title()),
                            "content": section.get('content', '')
                        }

            # Process extracted terms - Step 2
            categorized_terms = data.get('categorized_terms', {})
            if isinstance(categorized_terms, dict):
                for category, terms in categorized_terms.items():
                    if isinstance(terms, list):
                        export_data["step2"]["extracted_terms"][category] = []
                        for term in terms:
                            if isinstance(term, dict):
                                clean_term = {
                                    "term": term.get('term', 'Untitled Term'),
                                    "description": term.get('description', ''),
                                    "risk": term.get('risk', 'UNKNOWN'),
                                    "compliance": term.get('compliance', 'UNKNOWN')
                                }
                                export_data["step2"]["extracted_terms"][category].append(clean_term)

            # Process statistics - Step 2
            stats = data.get('statistics', {})
            if isinstance(stats, dict):
                if 'risk_distribution' in stats and isinstance(stats['risk_distribution'], dict):
                    export_data["step2"]["statistics"]["risk_distribution"] = {
                        "HIGH": stats['risk_distribution'].get('HIGH', 0),
                        "MEDIUM": stats['risk_distribution'].get('MEDIUM', 0),
                        "LOW": stats['risk_distribution'].get('LOW', 0)
                    }

                if 'compliance_distribution' in stats and isinstance(stats['compliance_distribution'], dict):
                    export_data["step2"]["statistics"]["compliance_distribution"] = {
                        "COMPLIANT": stats['compliance_distribution'].get('COMPLIANT', 0),
                        "NON_COMPLIANT": stats['compliance_distribution'].get('NON_COMPLIANT', 0)
                    }

                export_data["step2"]["statistics"]["total_terms"] = stats.get('total_terms', 0)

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
    
            # Fix: Create response with properly encoded content
            json_str = json.dumps(export_data, cls=CustomJSONEncoder, indent=2, ensure_ascii=False)
            # Explicitly encode as UTF-8 bytes to ensure consistent handling
            json_bytes = json_str.encode('utf-8')
            
            response = HttpResponse(
                content=json_bytes,
                content_type='application/json; charset=utf-8'
            )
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

            # Fix: Ensure error response is also properly encoded
            error_json = json.dumps(error_data, indent=2, ensure_ascii=False)
            error_bytes = error_json.encode('utf-8')
            
            response = HttpResponse(
                content=error_bytes,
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
    
            # Create exported document record with 48-hour expiration
            export_doc = ExportedDocument.objects.create(
                contract=contract,
                format=export_format,
                expiry_date=timezone.now() + timedelta(hours=48),
                email_recipient=recipient_email
            )
    
            # Generate file based on format using ExportDataView's methods
            if export_format == 'docx':
                response = export_view.export_docx(data, contract.file_name)
            elif export_format == 'pdf':
                response = export_view.export_pdf(data, contract.file_name)
            elif export_format == 'csv':
                response = export_view.export_csv(data, contract.file_name)
            elif export_format == 'json':
                response = export_view.export_json(data, contract.file_name)
            else:
                return JsonResponse({
                    'status': 'error',
                    'message': f'Unsupported export format: {export_format}'
                }, status=400)

            # Save file to exported document with proper handling for each format
            file_name = f"{contract.file_name}_analysis.{export_format}"
            
            # Fix: Handle JSON responses properly
            if export_format == 'json':
                # For JSON, get the content and ensure it's UTF-8 encoded bytes
                content = response.content
                if isinstance(content, str):
                    content = content.encode('utf-8')
                export_doc.file.save(file_name, ContentFile(content))
            else:
                # For other formats, use the response content directly
                export_doc.file.save(file_name, ContentFile(response.content))
            
            # Generate shared URL with the correct token
            shared_url = request.build_absolute_uri(
                reverse('pages:download_export', kwargs={
                    'pk': export_doc.pk,
                    'token': export_doc.download_token
                })
            )
            
            # Save the URL to the record
            export_doc.shared_url = shared_url
            export_doc.save()
    
            # Send email
            logger.info(f"Sending share email to {recipient_email} for contract {contract_id}")
            success = self.send_share_email(request, export_doc, recipient_email)
            
            if success:
                logger.info(f"Email sent successfully to {recipient_email}")
                return JsonResponse({
                    'status': 'success',
                    'message': 'Export shared successfully',
                    'download_url': shared_url
                })
            else:
                logger.error(f"Failed to send email to {recipient_email}")
                return JsonResponse({
                    'status': 'warning',
                    'message': 'Export created but email delivery failed. You can resend it from your Shared Links page.',
                    'download_url': shared_url
                })
    
        except Exception as e:
            logger.error(f"Error sharing export: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    def send_share_email(self, request, export_doc, recipient_email):
        """Send share email with download link and improved error handling"""
        try:
            print(f"Preparing email to {recipient_email}")
            logger.info(f"Preparing email to {recipient_email}")

            # Set up context with correct data
            context = {
                'contract_title': export_doc.contract.title or export_doc.contract.file_name,
                'expiry_date': export_doc.expiry_date,
                'download_url': export_doc.shared_url,
                'format': export_doc.format.upper(),
                'hours_remaining': int((export_doc.expiry_date - timezone.now()).total_seconds() / 3600)
            }

            print(f"Email context: {context}")
            logger.info(f"Email context: {context}")

            # Render email templates
            html_content = render_to_string('emails/export_share.html', context)
            text_content = strip_tags(html_content)

            # Create email message
            email = EmailMultiAlternatives(
                subject=f'Contract Analysis Export - {export_doc.contract.title or export_doc.contract.file_name}',
                body=text_content,
                from_email=settings.DEFAULT_FROM_EMAIL,   
                to=[recipient_email]
            )

            # Attach HTML alternative
            email.attach_alternative(html_content, "text/html")

            # Send the email
            print("Sending email...")
            logger.info("Sending email...")
            result = email.send()
            print(f"Email sent result: {result}")
            logger.info(f"Email sent successfully with result: {result}")

            return True
        except Exception as e:
            print(f"Error sending share email: {str(e)}")
            logger.error(f"Error sending share email: {str(e)}", exc_info=True)
            return False

    
class DownloadExportView(View):
    """Handle secure download of shared exports without requiring authentication"""

    def get_content_type(self, format):
        """Get the correct content type for the file format"""
        content_types = {
            'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'pdf': 'application/pdf',
            'csv': 'text/csv',
            'json': 'application/json'
        }
        return content_types.get(format, 'application/octet-stream')

    def get(self, request, pk, token):
        try:
            # Get the export using token-based security (no authentication needed)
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
                
                # Set cache control headers to prevent caching of sensitive files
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
        
class ContractDeleteView(LoginRequiredMixin, View):
    """API view for deleting contracts with improved redirection"""
    
    def post(self, request, contract_id):
        try:
            # Get the contract and verify ownership
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Security check: ensure the user owns this contract
            if contract.user != request.user:
                return JsonResponse({
                    'status': 'error',
                    'message': 'You do not have permission to delete this contract'
                }, status=403)
            
            # Store contract details for logging
            contract_name = contract.file_name
            
            # Delete the contract (this will also delete related files due to the delete method in the model)
            contract.delete()
            
            # Log the deletion
            logger.info(f"Contract {contract_id} ({contract_name}) deleted by user {request.user.email}")
            
            # Check if this is an AJAX request
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                # Return JSON response for AJAX requests
                return JsonResponse({
                    'status': 'success',
                    'message': 'Contract deleted successfully',
                    'redirect': reverse('pages:contract_history')
                })
            else:
                # Add success message for normal requests
                messages.success(request, f'Contract "{contract_name}" deleted successfully')
                # Redirect to contract history page
                return redirect('pages:contract_history')
            
        except Exception as e:
            logger.error(f"Error deleting contract {contract_id}: {str(e)}")
            
            # Check if this is an AJAX request
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'status': 'error',
                    'message': f'Error deleting contract: {str(e)}'
                }, status=500)
            else:
                # Add error message for normal requests
                messages.error(request, f'Error deleting contract: {str(e)}')
                # Redirect to contract history page
                return redirect('pages:contract_history')
            
class ContractHistoryView(LoginRequiredMixin, ListView):
    """View for displaying contract history"""
    model = Contract
    template_name = 'contracts/contract_history.html'
    context_object_name = 'contracts'
    paginate_by = 10

    def get_queryset(self):
        """Filter contracts by the current user"""
        user = self.request.user
        if user.is_authenticated and not self.request.session.get('is_trial_session'):
            return Contract.objects.filter(user=user).order_by('-uploaded_at')
        return Contract.objects.none()

    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)
        user = self.request.user
        
        if user.is_authenticated and not self.request.session.get('is_trial_session'):
            # Get total contracts
            total_contracts = Contract.objects.filter(user=user).count()
            
            # Get completed contracts
            completed_contracts = Contract.objects.filter(
                user=user, 
                status='completed'
            ).count()
            
            # Get in progress contracts
            in_progress_contracts = Contract.objects.filter(
                user=user, 
                status='processing'
            ).count()
            
            # Get high risk contracts - contracts with at least one HIGH risk item
            high_risk_contracts = Contract.objects.filter(
                user=user,
                extracted_items__risk='HIGH'
            ).distinct().count()
            
            # Add to context
            context.update({
                'total_contracts': total_contracts,
                'completed_contracts': completed_contracts,
                'in_progress_contracts': in_progress_contracts,
                'high_risk_contracts': high_risk_contracts
            })
        else:
            # Default zero values for unauthenticated users
            context.update({
                'total_contracts': 0,
                'completed_contracts': 0,
                'in_progress_contracts': 0,
                'high_risk_contracts': 0
            })
            
        return context              