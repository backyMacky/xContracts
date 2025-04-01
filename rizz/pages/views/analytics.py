# Standard library imports
import json
import logging
from datetime import datetime

# Django imports
from django.views import View
from django.views.generic import TemplateView
from django.shortcuts import redirect
from django.http import HttpResponse, JsonResponse
from django.db.models import Count, Q, F, Value, CharField
from django.db.models.functions import TruncDate
from django.contrib import messages

# Local models
from rizz.pages.models import (
    CATEGORY_CHOICES,
    Contract, ExtractedData, ContractAnalytics
)

# Set up logger
logger = logging.getLogger(__name__)

# Analytics view
class ContractAnalyticsView(TemplateView):
    template_name = 'contracts/analytics.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            # Get filter parameters with defaults
            time_range = self.request.GET.get('time_range', '7')  # Default to 7 days
            current_date = datetime.now().date()
            
            # Calculate start date based on time range
            from django.utils import timezone
            from datetime import timedelta
            start_date = timezone.now() - timedelta(days=int(time_range))
            
            # Get basic metrics
            total_contracts = Contract.objects.count()
            completed_contracts = Contract.objects.filter(status='completed').count()
            pending_contracts = Contract.objects.filter(status='pending').count()
            
            # Get extracted data for analytics within time range
            extracted_data = ExtractedData.objects.filter(
                contract__uploaded_at__range=[start_date, timezone.now()]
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
                .filter(contract__uploaded_at__range=[start_date, timezone.now()])
                .annotate(date=TruncDate('contract__uploaded_at'))
                .values('date')
                .annotate(
                    total=Count('id'),
                    compliant=Count('id', filter=Q(compliance='COMPLIANT')),
                    compliance_rate=F('compliant') * 100.0 / F('total')
                )
                .order_by('date')
            )

            # Format compliance trend data for Chart.js
            compliance_trend_data = {
                'labels': [entry['date'].strftime('%Y-%m-%d') for entry in compliance_trend],
                'datasets': [{
                    'label': 'Compliance Rate',
                    'data': [float(entry['compliance_rate']) for entry in compliance_trend],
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
                name=Value('Analytics Report ', output_field=CharField()) + F('id'),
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
                
                from openpyxl import Workbook
                wb = Workbook()
                ws = wb.active
                ws.title = "Analytics Report"
                
                # Add summary data
                ws.append(['Contract Analytics Report'])
                ws.append(['Generated Date', datetime.now().strftime('%Y-%m-%d %H:%M:%S')])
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
                
                import csv
                writer = csv.writer(response)
                writer.writerow(['Contract Analytics Report'])
                writer.writerow(['Generated Date', datetime.now().strftime('%Y-%m-%d %H:%M:%S')])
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
        from django.shortcuts import get_object_or_404
        contract = get_object_or_404(Contract, id=contract_id)

        response_data = {
            'file_statistics': self.get_file_statistics(contract),
            'ai_model_statistics': self.get_ai_model_statistics(contract),
            'extraction_statistics': self.get_extraction_statistics(contract),
        }

        return JsonResponse(response_data)