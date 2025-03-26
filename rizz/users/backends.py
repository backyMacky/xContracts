
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

User = get_user_model()

class EmailOrUsernameModelBackend(ModelBackend):
    """
    Authenticates against settings.AUTH_USER_MODEL with either username or email.
    """
    def authenticate(self, request, username=None, password=None, **kwargs):
        # Print debugging information
        print(f"Attempting to authenticate: {username}")
        
        if not username or not password:
            return None
            
        # First try to find the user by exact username match
        try:
            user = User.objects.get(username=username)
            print(f"Found user by username: {user.username}")
            if user.check_password(password):
                return user
        except User.DoesNotExist:
            # If username lookup fails, try with email
            try:
                # Use case-insensitive lookup for email
                user = User.objects.get(email__iexact=username)
                print(f"Found user by email: {user.email}")
                if user.check_password(password):
                    return user
            except User.DoesNotExist:
                # No user with either that username or email
                print("No user found with that username or email")
                return None
                
        # Username found but password doesn't match
        print("Password doesn't match")
        return None