"""
Custom middleware to handle session interruptions safely and enhance session security.
"""
from django.contrib.sessions.exceptions import SessionInterrupted
from django.utils.deprecation import MiddlewareMixin
from django.utils.timezone import now
from django.conf import settings
import time


class SafeSessionMiddleware(MiddlewareMixin):
    """
    Middleware to handle session interruptions gracefully and enhance session security.
    
    This middleware:
    1. Handles SessionInterrupted exceptions that occur when a user logs out
       while there are still active requests
    2. Enforces session expiry based on inactivity
    3. Prevents session fixation by rotating session keys on sensitive actions
    4. Validates session integrity
    """
    
    def process_request(self, request):
        """
        Check session validity and enforce security policies before processing the request.
        """
        if not hasattr(request, 'session') or not request.session.session_key:
            return None
            
        # Check if session has been marked for forced expiry
        if request.session.get('_session_security_force_expire', False):
            request.session.flush()
            return None
            
        # Check for session inactivity timeout
        last_activity = request.session.get('_session_security_last_activity')
        if last_activity:
            # Use timestamp as integer to avoid JSON serialization issues
            current_time = int(time.time())
            inactivity_period = current_time - last_activity
            max_inactivity = getattr(settings, 'SESSION_INACTIVITY_TIMEOUT', 
                                    getattr(settings, 'SESSION_COOKIE_AGE', 3600))
                                    
            if inactivity_period > max_inactivity:
                request.session.flush()
                return None
                
        # Update last activity timestamp using integer timestamp
        request.session['_session_security_last_activity'] = int(time.time())
        
        # Check if this is a sensitive action that requires session rotation
        sensitive_paths = [
            '/users/password_change/',
            '/users/settings/',
            '/admin/',
        ]
        
        if any(request.path.startswith(path) for path in sensitive_paths):
            # Rotate session key for sensitive actions to enhance security
            if request.method == 'POST':
                request.session.cycle_key()
                
        return None
    
    def process_response(self, request, response):
        """
        Process the response and update session security attributes.
        """
        if hasattr(request, 'session') and request.session.modified:
            # Ensure session contains security metadata
            if '_session_security_last_activity' not in request.session:
                request.session['_session_security_last_activity'] = int(time.time())
                
        return response
    
    def process_exception(self, request, exception):
        """
        Check if the exception is a SessionInterrupted and handle it gracefully.
        """
        if isinstance(exception, SessionInterrupted):
            # Log that we've handled a session interruption
            import logging
            logger = logging.getLogger(__name__)
            logger.info(
                "Safely handled session interruption for path: %s", 
                request.path
            )
            
            # Return the appropriate response if this is a logout request
            if request.path.startswith('/users/logout/'):
                from django.shortcuts import redirect
                from django.contrib import messages
                
                messages.success(request, "You have been successfully logged out.")
                return redirect('/')
            
            # For other requests with interrupted sessions, redirect to homepage
            from django.shortcuts import redirect
            return redirect('/')
            
        # For all other exceptions, we let them bubble up
        return None