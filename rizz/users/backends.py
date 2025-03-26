
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

User = get_user_model()

class EmailOrUsernameModelBackend(ModelBackend):
    """
    Simple, reliable authentication backend that allows users to log in with either username or email.
    """
    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
            
        user = None
        
        # First try by username
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            # Then try by email
            try:
                user = User.objects.get(email=username)
            except User.DoesNotExist:
                # No user found with either username or email
                return None
                
        # Check password
        if user and user.check_password(password):
            return user
            
        return None