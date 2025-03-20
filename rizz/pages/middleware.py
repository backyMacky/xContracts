# In pages/middleware.py
from django.conf import settings
from django.http import HttpResponseForbidden, JsonResponse, HttpResponse
import logging
import json
import uuid
from django.contrib.auth import get_user_model
from django.contrib.auth import login

from django.shortcuts import render, redirect
from django.urls import resolve
from django.contrib import messages

logger = logging.getLogger(__name__)

class PrivacyComplianceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Set consent for dev/testing purposes (remove this in production)
        if settings.DEBUG:
            request.session['data_processing_consent'] = True
            
        # Check for required consent
        if self.requires_consent(request) and not self.has_consent(request):
            # For AJAX requests, return a JSON response
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'status': 'error', 
                    'consent_required': True,
                    'message': 'Data processing consent required'
                }, status=403)
            
            # For regular requests, just show a simple message
            return HttpResponse(
                '<html><body><h1>Data Processing Consent Required</h1>'
                '<p>To continue, please go to your account settings to enable data processing consent.</p>'
                '<p><a href="/">Return to Home</a></p></body></html>'
            )
            
        response = self.get_response(request)
        
        # Add privacy headers
        response['X-Content-Type-Options'] = 'nosniff'
        response['X-Frame-Options'] = 'DENY'
        response['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        
        return response
    
    def requires_consent(self, request):
        """Check if the current request requires data processing consent."""
        consent_required_paths = [
            '/pages/contracts/upload/',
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
            logger.error(f"Unhandled error: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)    

class AnonymousTrialMiddleware:
    """
    Middleware that creates a temporary user session for anonymous users trying out the system.
    This allows users to use basic features without creating an account.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
        
    def __call__(self, request):
        # Only process if this is a trial session
        if request.session.get('is_trial_session', False) and not request.user.is_authenticated:
            User = get_user_model()
            
            try:
                # Create a unique temp username for this session
                if not request.session.get('temp_username'):
                    temp_username = f"trial_user_{uuid.uuid4().hex[:8]}"
                    request.session['temp_username'] = temp_username
                    logger.debug(f"Created new temp username: {temp_username}")
                else:
                    temp_username = request.session.get('temp_username')
                    logger.debug(f"Using existing temp username: {temp_username}")
                    
                # Get or create a temporary user
                user, created = User.objects.get_or_create(
                    username=temp_username,
                    defaults={
                        'email': f"{temp_username}@example.com",
                        'is_active': True,
                        'is_staff': False,
                        'is_superuser': False,
                    }
                )
                
                logger.debug(f"Trial user {'created' if created else 'retrieved'}: {user.username}")
                
                # Set the user for this request and authenticate
                request.user = user
                
                # If we're posting to the contract upload, make sure we're logged in
                if request.path == '/pages/contracts/upload/' and request.method == 'POST':
                    logger.debug(f"Logging in trial user for upload: {user.username}")
                    login(request, user)
            except Exception as e:
                logger.error(f"Error in AnonymousTrialMiddleware: {str(e)}")
            
        response = self.get_response(request)
        return response    

class AdminAccessMiddleware:
    """
    Middleware to ensure only staff users can access the admin interface.
    This prevents trial users and test users from accessing admin pages.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
        
    def __call__(self, request):
        # Check if the request is for the admin site
        if request.path.startswith('/admin/'):
            # If user is not authenticated or not staff, redirect to login
            if not request.user.is_authenticated or not request.user.is_staff:
                # For trial users and other non-staff users, redirect to the home page
                if request.user.is_authenticated and not request.user.is_staff:
                    messages.error(request, "You don't have permission to access the admin site.")
                    return redirect('/')
                # For unauthenticated users, redirect to login
                return redirect('/accounts/login/?next=' + request.path)
        
        response = self.get_response(request)
        return response    