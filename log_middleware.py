# log_middleware.py - Place in the root directory
import logging
import traceback
import io
import os
from datetime import datetime

class FileLoggerMiddleware:
    """
    Middleware that logs all requests and responses to a file, especially handling 500 errors.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
        self.logger = logging.getLogger('file_logger')
        
        # Configure file logging
        log_dir = os.path.join(os.getcwd(), 'logs')
        os.makedirs(log_dir, exist_ok=True)
        log_file = os.path.join(log_dir, f'debug_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log')
        
        # Create handler
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(logging.DEBUG)
        
        # Add formatter
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        file_handler.setFormatter(formatter)
        
        # Configure logger
        self.logger.setLevel(logging.DEBUG)
        self.logger.addHandler(file_handler)
        self.logger.propagate = False  # Prevent duplicate logs
        
        self.logger.info("FileLoggerMiddleware initialized")
        
    def __call__(self, request):
        # Log request
        self.logger.info(f"Request: {request.method} {request.path}")
        self.logger.info(f"User: {request.user}, Authenticated: {request.user.is_authenticated}")
        
        if request.method == 'POST' and request.path == '/pages/contracts/upload/':
            self.logger.info(f"POST data keys: {list(request.POST.keys())}")
            self.logger.info(f"FILES data keys: {list(request.FILES.keys())}")
            
            # Log file details if present
            if 'file' in request.FILES:
                file = request.FILES['file']
                self.logger.info(f"File: {file.name}, size: {file.size}, content_type: {file.content_type}")
        
        try:
            # Get the response
            response = self.get_response(request)
            
            # Log basic response info
            self.logger.info(f"Response: {response.status_code}")
            
            return response
        except Exception as e:
            # Log the exception in detail
            self.logger.error(f"Exception: {str(e)}")
            self.logger.error(f"Exception type: {type(e).__name__}")
            
            # Get full traceback
            buffer = io.StringIO()
            traceback.print_exc(file=buffer)
            self.logger.error(f"Traceback: {buffer.getvalue()}")
            
            # Re-raise the exception
            raise 