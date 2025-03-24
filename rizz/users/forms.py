from django import forms
from django.contrib.auth import forms as admin_forms
from django.forms import EmailField
from django.utils.translation import gettext_lazy as _
from django.core.mail import send_mail
from allauth.account.forms import SignupForm
from allauth.socialaccount.forms import SignupForm as SocialSignupForm
from rizz.users.models import ContactRequest, User, Profile,  AdminProfile
from django.contrib.auth import get_user_model
User = get_user_model()



class UserAdminChangeForm(admin_forms.UserChangeForm):
    class Meta(admin_forms.UserChangeForm.Meta):
        model = User
        field_classes = {"email": EmailField}

class UserAdminCreationForm(admin_forms.UserCreationForm):
    """
    Form for User Creation in the Admin Area.
    """
    class Meta(admin_forms.UserCreationForm.Meta):
        model = User
        fields = ("email",)
        field_classes = {"email": EmailField}
        error_messages = {
            "email": {"unique": _("This email has already been taken.")},
        }

class CustomSignupForm(SignupForm):
    class Meta:
        model = get_user_model()
        fields = ['email', 'password1', 'password2']  # example fields

    def __init__(self, *args, **kwargs):
        super(CustomSignupForm, self).__init__(*args, **kwargs)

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