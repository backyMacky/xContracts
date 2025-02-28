
# apps/metadata/views.py
import json
import uuid
from django.contrib import messages
import PyPDF2
from django.views.generic import TemplateView, View
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.decorators.http import require_http_methods
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse, Http404
from django.template.loader import render_to_string
from django.template import TemplateDoesNotExist
from django.urls import reverse_lazy
from django.utils import timezone
from django.core.exceptions import PermissionDenied
from openai import OpenAIError, APIError, RateLimitError, APITimeoutError
from datetime import datetime, timedelta, date  
from typing import Any, Dict, List
from django.core.paginator import Paginator
from django.db.models import Count, Avg, Q
from jsonschema import ValidationError
from rizz.metadata.models import Document 
from rizz.metadata.tasks import process_document
 

#from rizz.metadata.services.export_service import ExportService
from rizz.metadata.models import ( 
           AnalyticsMetric,
             RiskIndicator, AnalyticsDashboardConfig,  
             TaskQueueItem)

import logging
from openai import OpenAI
from django.conf import settings

logger = logging.getLogger(__name__)

 
 
class DashboardView(TemplateView):
    template_name = 'metadata/dashboard.html'
    
    def __init__(self):
        super().__init__()  # Add this line
        self.client = OpenAI(
            api_key=settings.OPENAI_API_KEY,  # Make sure this is set in settings.py
            base_url=settings.OPENAI_BASE_URL if hasattr(settings, 'OPENAI_BASE_URL') else None
        )
        self.model = "gpt-4o"  # Using GPT-4 for better analysis
        
    
    def get(self, request, *args, **kwargs):
        """Handle GET requests and AJAX calls"""
        try:
            request_type = request.GET.get('type')
            
            if request_type == 'contracts':
                return self._get_contracts_json()
            elif request_type == 'results':
                document_id = request.GET.get('document_id')
                return self._get_results_json(document_id)
            
            return super().get(request, *args, **kwargs)
            
        except Exception as e:
            logger.error(f"Error in dashboard view: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'detail': 'An error occurred'
            }, status=500)

    def get_context_data(self, **kwargs):
        """Prepare context data for the dashboard"""
        context = super().get_context_data(**kwargs)
        context.update({
            'total_contracts': Document.objects.count(),
            'pending_contracts': Document.objects.filter(status='pending').count(),
            'completed_contracts': Document.objects.filter(status='completed').count(),
            'contracts': self._get_recent_contracts()
        })
        return context

    
    
    def post(self, request, contract_id=None, *args, **kwargs):
        if contract_id:  # Handle delete
            try:
                document = get_object_or_404(Document, id=contract_id)
                document.file.delete(save=False)
                document.delete()
                messages.success(request, 'Contract deleted successfully')
                return JsonResponse({'status': 'success'})
            except Exception as e:
                logger.error(f"Error deleting contract: {str(e)}")
                return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

        # Handle file upload
        try:
            file = request.FILES.get('file')
            if not file or not file.name.endswith('.pdf'):
                messages.error(request, 'Please provide a PDF file')
                return redirect('metadata:dashboard')

            document = Document.objects.create(
                file=file,
                status='processing'
            )

            text = self._extract_text(document.file)
            document.raw_text = text
            metadata = self._extract_metadata(text)

            for field, value in metadata.items():
                if hasattr(document, field):
                    if field in ['creation_date', 'start_date', 'end_date']:
                        try:
                            setattr(document, field, datetime.strptime(value, '%Y-%m-%d').date())
                        except (ValueError, TypeError):
                            continue
                    elif field in ['keywords', 'parties', 'signatories', 'products_services_items']:
                        if isinstance(value, list):
                            setattr(document, field, value)
                        elif isinstance(value, str):
                            setattr(document, field, [x.strip() for x in value.split(',')])
                    else:
                        setattr(document, field, value)

            document.status = 'completed'
            document.raw_metadata = metadata
            document.save()

            messages.success(request, 'Document processed successfully')
            return redirect(f'/metadata/contract_results/?contract_id={document.id}')

        except Exception as e:
            logger.error(f"Error processing document: {str(e)}", exc_info=True)
            if 'document' in locals():
                document.status = 'failed'
                document.error_message = str(e)
                document.save()
            messages.error(request, f'Error processing document: {str(e)}')
            return redirect('metadata:dashboard')
    
    

    def _process_document(self, document):
        """Process document and extract metadata"""
        try:
            # Set processing status
            document.status = 'processing'
            document.save()

            # Extract text from PDF
            text = self._extract_text(document.file)
            document.raw_text = text
            document.save()

            # Extract metadata using OpenAI
            metadata = self._extract_metadata(text)
            
            # Update document with metadata
            for field, value in metadata.items():
                if hasattr(document, field):
                    setattr(document, field, value)

            document.status = 'completed'
            document.raw_metadata = metadata
            document.save()

        except Exception as e:
            document.status = 'failed'
            document.error_message = str(e)
            document.save()
            logger.error(f"Document processing failed: {str(e)}")
            raise

    def _extract_text(self, file):
        """Extract text from PDF file"""
        try:
            text = ""
            with open(file.path, 'rb') as pdf_file:
                reader = PyPDF2.PdfReader(pdf_file)
                for page in reader.pages:
                    if extracted := page.extract_text():
                        text += extracted + "\n"

            if not text.strip():
                raise ValidationError("No text content extracted from PDF")
            return text

        except Exception as e:
            logger.error(f"PDF text extraction failed: {str(e)}")
            raise ValidationError(f"PDF extraction failed: {str(e)}")


    
    def _extract_metadata(self, text: str) -> Dict[str, Any]:
        """Extract metadata with enhanced processing."""
        try:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are a specialized legal document analyzer with expertise in contract analysis, focusing on complex "
                        "legal agreements, commercial contracts, and business documents. Conduct a thorough analysis to extract "
                        "detailed metadata in JSON format. For all dates, use YYYY-MM-DD format. If specific dates aren't found, "
                        "apply logical inference based on contract context and industry standards."
                    )
                },
                {
                    "role": "user",
                    "content": f"""Analyze this document and extract detailed metadata for each field:
                    1. document_title: Full official title of the document including any subtitles or reference numbers
                    2. document_type: Specific contract type (e.g., Service Agreement, License Agreement, Employment Contract)
                    3. document_id: Any unique identifiers including contract numbers, reference codes, or internal IDs
                    4. summary: 2-3 paragraph summary covering key terms, main objectives, and critical clauses
                    5. keywords: Array of 5-7 key legal and business terms essential to the contract's purpose
                    6. parties: Array of all involved organizations including full legal names and any subsidiaries
                    7. parties_obligations: Detailed breakdown of key responsibilities and commitments for each party
                    8. signatories: Array of authorized signing individuals with their titles and capacities
                    9. start_date: Contract commencement date (YYYY-MM-DD)
                    10. end_date: Contract termination date (YYYY-MM-DD)
                    11. renewal_terms: Specific conditions for contract renewal including notice periods and terms
                    12. jurisdiction: Governing law and jurisdiction for dispute resolution
                    13. dispute_resolution: Full process for handling disputes including mediation and arbitration
                    14. industry: Primary and secondary industry sectors relevant to the agreement
                    15. products_services_items: Comprehensive array of all deliverables, goods, and services
                    16. territory: Geographic scope including specific regions, countries, or territories
                    17. contract_value: Total monetary value including payment schedules and milestones
                    18. payment_terms: Complete payment conditions including methods, currencies, and due dates
                    19. creation_date: Document creation or effective date (YYYY-MM-DD)
                    20. author: Document author or drafting party with their role

                    Document text:
                    {text[:8000]}"""
                }
            ]
    
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.3,
                max_tokens=2000,
                response_format={"type": "json_object"}
            )
    
            metadata = json.loads(response.choices[0].message.content)
            
            # Process dates
            date_fields = ['creation_date', 'start_date', 'end_date']
            today = timezone.now().date()
            
            for field in date_fields:
                try:
                    if metadata.get(field):
                        metadata[field] = datetime.strptime(
                            metadata[field], '%Y-%m-%d'
                        ).date().isoformat()
                    else:
                        metadata[field] = (
                            today + timedelta(days=365) if field == 'end_date' else today
                        ).isoformat()
                except (ValueError, TypeError):
                    metadata[field] = (
                        today + timedelta(days=365) if field == 'end_date' else today
                    ).isoformat()
    
            # Ensure array fields
            array_fields = ['keywords', 'parties', 'signatories', 'products_services_items']
            for field in array_fields:
                if not isinstance(metadata.get(field), list):
                    metadata[field] = []
    
            return metadata
    
        except Exception as e:
            logger.error(f"Metadata extraction failed: {str(e)}", exc_info=True)
            raise ValidationError(f"Failed to extract metadata: {str(e)}")
    
    

    def _validate_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and clean metadata."""
        try:
            validated = {}
            current_date = datetime.now()

            # Handle date fields
            for field in ['creation_date', 'start_date', 'end_date']:
                value = metadata.get(field)
                if value and value != "undefined":
                    try:
                        # Convert to datetime first
                        if isinstance(value, str):
                            validated[field] = datetime.strptime(value, '%Y-%m-%d').date()
                        else:
                            validated[field] = value.date() if hasattr(value, 'date') else None
                    except (ValueError, AttributeError):
                        validated[field] = None
                else:
                    validated[field] = None

            # Handle array fields
            for field in ['keywords', 'parties', 'signatories', 'products_services_items']:
                value = metadata.get(field, [])
                if isinstance(value, str):
                    value = [item.strip() for item in value.split(',') if item.strip()]
                validated[field] = value if isinstance(value, list) else []

            # Handle all other fields
            text_fields = [
                'document_title', 'document_type', 'document_id', 'summary',
                'industry', 'parties_obligations', 'renewal_terms', 'jurisdiction',
                'dispute_resolution', 'territory', 'contract_value', 'payment_terms',
                'termination'
            ]
            for field in text_fields:
                validated[field] = str(metadata.get(field, '')) or None

            return validated

        except Exception as e:
            logger.error(f"Metadata validation failed: {str(e)}")
            raise ValidationError(f"Metadata validation failed: {str(e)}")
    

    def _get_contracts_json(self):
        """Get list of contracts in JSON format"""
        contracts = self._get_recent_contracts()
        stats = {
            'total_contracts': Document.objects.count(),
            'pending_contracts': Document.objects.filter(status='pending').count(),
            'completed_contracts': Document.objects.filter(status='completed').count()
        }
        return JsonResponse({**stats, 'contracts': contracts})

    def _get_results_json(self, document_id):
        """Get processing results for a document"""
        try:
            document = Document.objects.get(id=document_id)
            
            if document.status == 'failed':
                return JsonResponse({
                    'status': 'error',
                    'detail': document.error_message or 'Processing failed'
                }, status=400)

            if document.status != 'completed':
                return JsonResponse({
                    'status': document.status,
                    'detail': 'Document processing not completed'
                })

            return JsonResponse({
                'status': 'success',
                'results': {
                    'document_title': document.document_title,
                    'document_type': document.document_type,
                    'summary': document.summary,
                    'keywords': document.keywords,
                    'parties': document.parties,
                    'start_date': document.start_date.isoformat() if document.start_date else None,
                    'end_date': document.end_date.isoformat() if document.end_date else None,
                    'contract_value': document.contract_value,
                    'payment_terms': document.payment_terms
                }
            })

        except Document.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'detail': 'Document not found'
            }, status=404)
        except Exception as e:
            logger.error(f"Error fetching results: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'detail': 'Error fetching results'
            }, status=500)

    def _get_recent_contracts(self):
        contracts = Document.objects.all().order_by('-created_at')[:10]
        return [{
            'id': str(contract.id),
            'filename': contract.file.name.split('/')[-1],
            'upload_date': contract.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'status': contract.status.title(),
            'status_color': self._get_status_color(contract.status),
        } for contract in contracts]

    def _get_status_color(self, status):
        """Map status to Bootstrap color classes"""
        return {
            'pending': 'warning',
            'processing': 'info',
            'completed': 'success',
            'failed': 'danger'
        }.get(status, 'secondary')





 

class ContractResultsView(LoginRequiredMixin, TemplateView):
    template_name = 'metadata/contract_results.html'

    def get(self, request, *args, **kwargs):
        """Handle GET requests to display contract results."""
        document_id = request.GET.get('contract_id')
        
        if not document_id:
            messages.error(request, 'No contract ID provided')
            return redirect('metadata:dashboard')
        
        try:
            document = Document.objects.get(id=document_id)
            
            # Handle document status
            if document.status == 'failed':
                error_msg = document.error_message if hasattr(document, 'error_message') else 'Unknown error occurred'
                messages.error(request, f"Document processing failed: {error_msg}")
            elif document.status == 'completed':
                messages.success(request, "Document processed successfully!")
            
            # Format dates if they exist
            for date_field in ['creation_date', 'start_date', 'end_date']:
                try:
                    date_value = getattr(document, date_field)
                    if date_value and isinstance(date_value, (date, datetime)):  # Fixed this line
                        if isinstance(date_value, datetime):
                            setattr(document, date_field, date_value.date())
                        else:
                            setattr(document, date_field, date_value)
                except (AttributeError, ValueError):
                    setattr(document, date_field, None)
            
            # Handle arrays that might be stored as strings
            array_fields = ['keywords', 'parties', 'signatories', 'products_services_items']
            for field in array_fields:
                try:
                    value = getattr(document, field)
                    if value is None:
                        setattr(document, field, [])
                    elif isinstance(value, str):
                        try:
                            setattr(document, field, json.loads(value))
                        except json.JSONDecodeError:
                            setattr(document, field, [x.strip() for x in value.split(',')] if value else [])
                except AttributeError:
                    setattr(document, field, [])
            
            context = self.get_context_data(**kwargs)
            context.update({
                'document': document,
                'metadata': document.raw_metadata if hasattr(document, 'raw_metadata') else {},
                'page_title': getattr(document, 'document_title', 'Contract Results')
            })
            
            return self.render_to_response(context)
            
        except Document.DoesNotExist:
            messages.error(request, "Document not found")
            return redirect('metadata:dashboard')
        except Exception as e:
            logger.error(f"Error displaying results: {str(e)}", exc_info=True)
            messages.error(request, f"Error displaying results: {str(e)}")
            return redirect('metadata:dashboard')
        
  
class ReportDataService:
    """Service class for handling report data retrieval and processing"""
    
    @staticmethod
    def get_report_data(start_date, end_date, include_metadata=True, 
                       include_analysis=True, include_validation=False, limit=None):
        """Get report data based on parameters"""
        try:
            # Base query for documents
            query = Document.objects.filter(
                created_at__range=(start_date, end_date)
            ).order_by('-created_at')

            if limit:
                query = query[:limit]

            report_data = []
            
            for document in query:
                doc_data = {}
                
                # Include metadata if requested
                if include_metadata:
                    doc_data.update({
                        'document_id': document.id,
                        'title': document.title,
                        'created_at': document.created_at.isoformat(),
                        'file_type': document.file_type,
                        'size': document.size,
                        'metadata': document.metadata,
                        'status': document.status,
                        'path': document.file_path,
                        'last_modified': document.modified_at.isoformat() if document.modified_at else None
                    })

                # Include analysis data if requested
                if include_analysis:
                    analysis_metrics = AnalyticsMetric.objects.filter(
                        document=document
                    ).values('metric_type', 'value', 'timestamp')
                    
                    # Get analysis summary
                    doc_data['analysis'] = {
                        'metrics': list(analysis_metrics),
                        'summary': ReportDataService._generate_analysis_summary(document)
                    }

                # Include validation data if requested
                if include_validation:
                    validation_results = RiskIndicator.objects.filter(
                        document=document
                    ).values('risk_type', 'level', 'description', 'detected_at')
                    
                    doc_data['validation'] = {
                        'results': list(validation_results),
                        'summary': ReportDataService._generate_validation_summary(document)
                    }

                report_data.append(doc_data)

            return report_data

        except Exception as e:
            logger.error(f"Error retrieving report data: {str(e)}", exc_info=True)
            raise


    @staticmethod
    def _generate_analysis_summary(document):
        """Generate summary of analysis metrics for a document"""
        try:
            metrics = AnalyticsMetric.objects.filter(document=document)
            
            summary = {
                'total_metrics': metrics.count(),
                'average_values': {},
                'trends': {},
                'highlights': []
            }

            # Calculate averages for each metric type
            metric_types = metrics.values_list('metric_type', flat=True).distinct()
            for metric_type in metric_types:
                type_metrics = metrics.filter(metric_type=metric_type)
                avg_value = type_metrics.aggregate(Avg('value'))['value__avg']
                summary['average_values'][metric_type] = avg_value

            # Identify trends
            for metric_type in metric_types:
                type_metrics = list(metrics.filter(metric_type=metric_type)
                                         .order_by('timestamp')
                                         .values_list('value', flat=True))
                if len(type_metrics) > 1:
                    trend = type_metrics[-1] - type_metrics[0]
                    summary['trends'][metric_type] = {
                        'direction': 'up' if trend > 0 else 'down',
                        'change': abs(trend)
                    }

            # Add highlights
            for metric_type, avg in summary['average_values'].items():
                if avg > 0.8:  # Example threshold
                    summary['highlights'].append(
                        f"High {metric_type} performance: {avg:.2f}"
                    )

            return summary

        except Exception as e:
            logger.error(f"Error generating analysis summary: {str(e)}", exc_info=True)
            return {}

    @staticmethod
    def _generate_validation_summary(document):
        """Generate summary of validation results for a document"""
        try:
            risks = RiskIndicator.objects.filter(document=document)
            
            summary = {
                'total_risks': risks.count(),
                'risk_levels': {},
                'risk_types': {},
                'critical_issues': [],
                'resolved_percentage': 0
            }

            # Count risks by level
            for level in ['low', 'medium', 'high', 'critical']:
                count = risks.filter(level=level).count()
                summary['risk_levels'][level] = count

            # Count risks by type
            risk_types = risks.values_list('risk_type', flat=True).distinct()
            for risk_type in risk_types:
                count = risks.filter(risk_type=risk_type).count()
                summary['risk_types'][risk_type] = count

            # Identify critical issues
            critical_risks = risks.filter(level='critical')
            summary['critical_issues'] = list(critical_risks.values(
                'description', 'detected_at'
            ))

            # Calculate resolution percentage
            resolved_count = risks.filter(resolved_at__isnull=False).count()
            if summary['total_risks'] > 0:
                summary['resolved_percentage'] = (
                    resolved_count / summary['total_risks'] * 100
                )

            return summary

        except Exception as e:
            logger.error(f"Error generating validation summary: {str(e)}", exc_info=True)
            return {}
        


class AnalyticsDashboardView(LoginRequiredMixin, TemplateView):
    template_name = 'metadata/analytics_dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config, created = AnalyticsDashboardConfig.objects.get_or_create(user=self.request.user)
        
        # Get recent metrics
        recent_metrics = AnalyticsMetric.objects.filter(
            timestamp__gte=timezone.now() - timedelta(days=30)
        ).order_by('-timestamp')

        context.update({
            'dashboard_config': config.dashboard_layout,
            'visible_metrics': config.visible_metrics,
            'refresh_interval': config.refresh_interval,
            'recent_metrics': recent_metrics[:10]  # Last 10 metrics
        })
        return context
    

class RiskTrendsView(LoginRequiredMixin, TemplateView):
    template_name = 'metadata/risk_trends.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get risk statistics
        risk_stats = RiskIndicator.objects.filter(
            detected_at__gte=timezone.now() - timedelta(days=30)
        ).aggregate(
            total_risks=Count('id'),
            avg_resolution_time=Avg('resolved_at')
        )
        
        # Get unresolved critical risks
        critical_risks = RiskIndicator.objects.filter(
            level='critical',
            resolved_at__isnull=True
        ).order_by('-detected_at')

        context.update({
            'risk_stats': risk_stats,
            'critical_risks': critical_risks,
        })
        return context
    

class AnalyticsDataView(LoginRequiredMixin, View):
    def get(self, request):
        metric_type = request.GET.get('metric_type')
        days = int(request.GET.get('days', 30))
        
        metrics = AnalyticsMetric.objects.filter(
            metric_type=metric_type,
            timestamp__gte=timezone.now() - timedelta(days=days)
        ).order_by('timestamp')
        
        data = [{
            'timestamp': metric.timestamp.isoformat(),
            'value': metric.value,
            'metadata': metric.metadata
        } for metric in metrics]
        
        return JsonResponse({'data': data})
    

class RiskDataView(LoginRequiredMixin, View):
    def get(self, request):
        risk_type = request.GET.get('risk_type')
        days = int(request.GET.get('days', 30))
        
        risks = RiskIndicator.objects.filter(
            risk_type=risk_type,
            detected_at__gte=timezone.now() - timedelta(days=days)
        ).order_by('detected_at')
        
        data = [{
            'detected_at': risk.detected_at.isoformat(),
            'level': risk.level,
            'description': risk.description,
            'is_resolved': risk.is_resolved,
            'metadata': risk.metadata
        } for risk in risks]
        
        return JsonResponse({'data': data})
    

class DashboardConfigView(LoginRequiredMixin, View):
    def post(self, request):
        try:
            config = AnalyticsDashboardConfig.objects.get(user=request.user)
            config.dashboard_layout = request.POST.get('layout', config.dashboard_layout)
            config.visible_metrics = request.POST.get('metrics', config.visible_metrics)
            config.refresh_interval = int(request.POST.get('refresh', config.refresh_interval))
            config.save()
            
            return JsonResponse({'status': 'success'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)

 

class TaskQueueView(LoginRequiredMixin, TemplateView):
    template_name = 'metadata/task_queue.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get queue statistics
        stats = {
            'pending': TaskQueueItem.objects.filter(status='pending').count(),
            'processing': TaskQueueItem.objects.filter(status='processing').count(),
            'completed': TaskQueueItem.objects.filter(
                status='completed',
                completed_at__gte=timezone.now()-timedelta(days=1)
            ).count(),
            'failed': TaskQueueItem.objects.filter(status='failed').count(),
        }

        # Get active tasks
        active_tasks = TaskQueueItem.objects.filter(
            status__in=['pending', 'processing', 'retrying']
        ).order_by('-priority', 'created_at')

        # Get recent failed tasks
        failed_tasks = TaskQueueItem.objects.filter(
            status='failed'
        ).order_by('-completed_at')[:10]

        context.update({
            'stats': stats,
            'active_tasks': active_tasks,
            'failed_tasks': failed_tasks,
        })
        return context

 
class QueueMetricsView(LoginRequiredMixin, View):
    def get(self, request):
        """Get real-time queue metrics"""
        try:
            current_time = timezone.now()
            hour_ago = current_time - timedelta(hours=1)

            metrics = {
                'queue_length': TaskQueueItem.objects.filter(
                    status='pending'
                ).count(),
                'processing_tasks': TaskQueueItem.objects.filter(
                    status='processing'
                ).count(),
                'completed_last_hour': TaskQueueItem.objects.filter(
                    status='completed',
                    completed_at__gte=hour_ago
                ).count(),
                'failed_last_hour': TaskQueueItem.objects.filter(
                    status='failed',
                    completed_at__gte=hour_ago
                ).count(),
            }

            return JsonResponse(metrics)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

 
class AnalyticsDashboardView(TemplateView):
    template_name = 'metadata/analytics_dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        metrics = AnalyticsMetric.objects.all()
        metric_types = dict(AnalyticsMetric.METRIC_TYPES)

        chart_data = {}
        for metric_name, metric_label in metric_types.items():
            metric_data = [m for m in metrics if m.metric_type == metric_name]
            if metric_data:
                values = [m.value for m in metric_data]
                timestamps = [m.timestamp.strftime('%Y-%m-%d %H:%M') for m in metric_data]

                formatted_metric_name = metric_label.replace(" ", "_").lower()

                chart_data[formatted_metric_name] = {
                    'labels': timestamps,
                    'data': values,
                    'label': metric_label,
                }
            else:
                chart_data[metric_name] = None
        
        context['chart_data'] = chart_data
        context['metric_types'] = metric_types
        return context