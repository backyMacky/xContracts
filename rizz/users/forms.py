from django import forms
from django.contrib.auth import forms as admin_forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from django.core.mail import send_mail
from allauth.account.forms import SignupForm
from allauth.socialaccount.forms import SignupForm as SocialSignupForm
from rizz.users.models import ContactRequest, Subscription, User, Profile,  AdminProfile
from django.contrib.auth import authenticate, get_user_model
User = get_user_model()



class UserAdminChangeForm(admin_forms.UserChangeForm):
    class Meta(admin_forms.UserChangeForm.Meta):
        model = User
        field_classes = {"email": forms.EmailField}

class UserAdminCreationForm(admin_forms.UserCreationForm):
    """
    Form for User Creation in the Admin Area.
    """
    class Meta(admin_forms.UserCreationForm.Meta):
        model = User
        fields = ("email",)
        field_classes = {"email": forms.EmailField}
        error_messages = {
            "email": {"unique": _("This email has already been taken.")},
        }


class CustomUserCreationForm(forms.ModelForm):
    """
    A form for creating new users with email as the unique identifier.
    Includes custom password validation.
    """
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'class': 'form-control border-primary shadow-sm',
            'placeholder': 'Enter your email address'
        })
    )
    name = forms.CharField(
        max_length=255, 
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control border-primary shadow-sm',
            'placeholder': 'Enter your full name'
        })
    )
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={
            'class': 'form-control border-primary shadow-sm',
            'placeholder': 'Enter your password'
        })
    )
    password2 = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={
            'class': 'form-control border-primary shadow-sm',
            'placeholder': 'Confirm your password'
        })
    )

    class Meta:
        model = User
        fields = ('email', 'name')

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(email=email).exists():
            raise ValidationError("This email address is already registered.")
        return email

    def clean_password1(self):
        password = self.cleaned_data.get('password1')
        
        # Custom password validation
        if len(password) < 8:
            raise ValidationError('Password must be at least 8 characters long.')
        
        if password.isdigit():
            raise ValidationError('Password cannot be entirely numeric.')
            
        if not any(char.isdigit() for char in password):
            raise ValidationError('Password must contain at least one number.')
            
        if not any(char.isalpha() for char in password):
            raise ValidationError('Password must contain at least one letter.')
            
        return password

    def clean_password2(self):
        # Check that the two password entries match
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise ValidationError("Passwords don't match")
        return password2

    def save(self, commit=True):
        user = super().save(commit=False)
        # Create a unique username from the email
        username = self.cleaned_data['email'].split('@')[0]
        base_username = username
        counter = 1
        
        # Make sure the username is unique
        while User.objects.filter(username=username).exists():
            username = f"{base_username}{counter}"
            counter += 1
            
        user.username = username
        user.set_password(self.cleaned_data["password1"])
        
        if commit:
            user.save()
            # Create profile
            Profile.objects.create(user=user)
            
        return user

class CustomAuthenticationForm(forms.Form):
    """
    Custom authentication form that allows login with either username or email.
    """
    login = forms.CharField(
        label="Email or Username",
        widget=forms.TextInput(attrs={
            'class': 'form-control border-primary shadow-sm',
            'placeholder': 'Enter your email or username'
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control border-primary shadow-sm',
            'placeholder': 'Enter your password'
        })
    )
    
    error_messages = {
        'invalid_login': "Please enter a correct email/username and password.",
        'inactive': "This account is inactive.",
    }
    
    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)
    
    def clean(self):
        login = self.cleaned_data.get('login')
        password = self.cleaned_data.get('password')
        
        if login and password:
            # Attempt to authenticate with the backend
            self.user_cache = authenticate(
                self.request, 
                username=login,  # Our backend will handle email/username detection
                password=password
            )
            
            if self.user_cache is None:
                # Authentication failed
                raise ValidationError(
                    self.error_messages['invalid_login'],
                    code='invalid_login'
                )
            elif not self.user_cache.is_active:
                # User account is not active
                raise ValidationError(
                    self.error_messages['inactive'],
                    code='inactive'
                )
        
        return self.cleaned_data
    
    def get_user(self):
        return self.user_cache
    

# Custom Password Validator
class CustomPasswordValidator:
    def validate(self, password, user=None):
        if len(password) < 8:
            raise ValidationError('Password must be at least 8 characters long.')
        
        if password.isdigit():
            raise ValidationError('Password cannot be entirely numeric.')
            
        if not any(char.isdigit() for char in password):
            raise ValidationError('Password must contain at least one number.')
            
        if not any(char.isalpha() for char in password):
            raise ValidationError('Password must contain at least one letter.')
            
    def get_help_text(self):
        return 'Your password must be at least 8 characters long and contain a mix of letters and numbers.'
    
class UserSocialSignupForm(SocialSignupForm):
    """
    Renders the form when a user has signed up using social accounts.
    """

    def save(self, request):
        user = super(UserSocialSignupForm, self).save(request)
        return user

class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ['address', 'date_of_birth', 'profile_picture', 'bio', 'professional_title']  # Updated to include 'professional_title'




class FreeTrialForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={'placeholder': 'Enter your work email', 'class': 'form-control'}))


# Admin picture 
class AdminProfileForm(forms.ModelForm):
    class Meta:
        model = AdminProfile
        fields = ['profile_picture', 'bio']
        
        
        
  #Contact us form  
class ContactRequestForm(forms.ModelForm):
    email = forms.EmailField(widget=forms.HiddenInput())  # Hidden in frontend

    class Meta:
        model = ContactRequest
        fields = ['full_name', 'email', 'subject', 'message']
        widgets = {
            'full_name': forms.TextInput(attrs={
                'class': 'form-control border-primary shadow-sm',
                'placeholder': 'Enter your full name'
            }),
            'subject': forms.TextInput(attrs={
                'class': 'form-control border-primary shadow-sm',
                'placeholder': 'Enter subject'
            }),
            'message': forms.Textarea(attrs={
                'class': 'form-control border-primary shadow-sm',
                'rows': 4,
                'placeholder': 'Enter your message here'
            }),
        } 

# Subscribe form
class SubscriptionForm(forms.ModelForm):
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'class': 'form-control bg-dark border-secondary text-white',
            'placeholder': 'Your email address'
        })
    )
    
    class Meta:
        model = Subscription
        fields = ['email']
    
    def clean_email(self):
        email = self.cleaned_data.get('email').lower()
        
        # Check if this email is already subscribed
        if Subscription.objects.filter(email=email).exists():
            # Get the subscription
            subscription = Subscription.objects.get(email=email)
            
            # If it exists but is inactive, reactivate it
            if not subscription.is_active:
                subscription.is_active = True
                subscription.save()
                raise forms.ValidationError("You have been resubscribed to our newsletter!")
            else:
                raise forms.ValidationError("This email is already subscribed to our newsletter.")
        
        return email
