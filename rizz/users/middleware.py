"""
Custom middleware to handle session interruptions safely.
"""
from django.contrib.sessions.exceptions import SessionInterrupted
from django.utils.deprecation import MiddlewareMixin


class SafeSessionMiddleware(MiddlewareMixin):
    """
    Middleware to handle session interruptions gracefully.
    
    This middleware is designed to catch SessionInterrupted exceptions that occur 
    when a user logs out while there are still active requests. Instead of letting 
    the exception bubble up, we handle it gracefully.
    """
    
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