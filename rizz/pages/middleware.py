# In pages/middleware.py
from django.conf import settings
from django.http import HttpResponseForbidden, JsonResponse
import logging

from django.shortcuts import render

logger = logging.getLogger(__name__)

class PrivacyComplianceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Check for required consent
        if self.requires_consent(request) and not self.has_consent(request):
            return HttpResponseForbidden("Data processing consent required")
            
        response = self.get_response(request)
        
        # Add privacy headers
        response['X-Content-Type-Options'] = 'nosniff'
        response['X-Frame-Options'] = 'DENY'
        response['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        
        return response
    
    def requires_consent(self, request):
        """Check if the current request requires data processing consent."""
        consent_required_paths = [
            '/contract/upload/',
            '/contract/extract/',
        ]
        return any(request.path.startswith(path) for path in consent_required_paths)
    
    def has_consent(self, request):
        """Check if user has given consent for data processing."""
        return request.session.get('data_processing_consent', False)
    
    
    
 

class ErrorHandlingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            response = self.get_response(request)
            return response
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)    