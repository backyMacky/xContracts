from datetime import timedelta
from django.core.mail import EmailMessage
from django.core.mail import send_mail
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import AccessMixin, LoginRequiredMixin, UserPassesTestMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.http import JsonResponse
from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse_lazy
from django.urls import reverse
from django.contrib import messages
from django.contrib.auth import login, authenticate
from django.conf import settings
from django.views import View
from django.views.generic import FormView, TemplateView
from django.views.generic import CreateView, ListView, UpdateView, DeleteView, DetailView, RedirectView
from django.utils.translation import gettext_lazy as _
from django.contrib.auth.models import AnonymousUser
from django.contrib.admin.views.decorators import staff_member_required
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.utils.timezone import now
import logging
from django.db import transaction
from django.db.models import Q, Count

from rizz.users.models import ContactRequest, ContractRating, FreeTrialUser, Subscription, User, Profile, AdminProfile
from rizz.users.forms import ContactRequestForm, CustomAuthenticationForm, CustomUserCreationForm, FreeTrialForm, ProfileForm, AdminProfileForm, SubscriptionForm
from rizz.pages.models import Contract, ExtractedData
 
# Configure logger
logger = logging.getLogger(__name__)

# Handle the base of the landing page  
class BasePageView(View):
    template_name = 'users/base_page.html'

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name)

    def post(self, request, *args, **kwargs):
        subscriber_id = request.POST.get('subscriber_id')
        action = request.POST.get('action')

        if subscriber_id and action:
            try:
                subscriber = Subscription.objects.get(id=subscriber_id)

                if action == 'activate':
                    subscriber.is_active = True
                    messages.success(request, f"Subscriber {subscriber.email} has been activated.")
                elif action == 'deactivate':
                    subscriber.is_active = False
                    messages.success(request, f"Subscriber {subscriber.email} has been deactivated.")

                subscriber.save()

            except Subscription.DoesNotExist:
                messages.error(request, "Subscriber not found.")

        return redirect('users:subscribers_list')


# Subscribers
class SubscribeNewsletterView(View):
    def post(self, request):
        try:
            # Get email from POST data
            email = request.POST.get('email')
            
            if not email:
                return JsonResponse({
                    'status': 'error', 
                    'message': 'Please enter your email address.'
                }, status=400)
            
            # Check if this email is already subscribed
            subscription, created = Subscription.objects.get_or_create(
                email=email,
                defaults={'is_active': True}
            )
            
            if created:
                # New subscription
                message = "Thank you for subscribing to our newsletter!"
                try:
                    # Send notification email
                    send_mail(
                        'Welcome to Our Newsletter!',
                        'Thank you for subscribing to our newsletter. We\'ll keep you updated with our latest news.',
                        settings.DEFAULT_FROM_EMAIL,
                        [email],
                        fail_silently=True,
                    )
                except Exception as email_error:
                    # Log email error but don't affect user experience
                    print(f"Failed to send welcome email: {str(email_error)}")
            else:
                # Already subscribed case
                if subscription.is_active:
                    message = "You are already subscribed to our newsletter!"
                else:
                    # Reactivate the subscription
                    subscription.is_active = True
                    subscription.save()
                    message = "Your subscription has been reactivated!"
            
            # Always return a success response, even for "already subscribed"
            return JsonResponse({'status': 'success', 'message': message})
            
        except Exception as e:
            return JsonResponse({
                'status': 'error', 
                'message': 'An error occurred. Please try again later.'
            }, status=500)
        
class SubscribersListView(LoginRequiredMixin, ListView):
    """View for listing and managing subscribers"""
    model = Subscription
    template_name = 'users/subscribers_list.html'
    context_object_name = 'subscribers'
    paginate_by = 10
    
    def get_queryset(self):
        queryset = Subscription.objects.all().order_by('-subscribed_at')
        
        # Apply search filter if provided
        search = self.request.GET.get('search')
        if search:
            queryset = queryset.filter(email__icontains=search)
        
        # Apply status filter if provided
        status = self.request.GET.get('status')
        if status == 'active':
            queryset = queryset.filter(is_active=True)
        elif status == 'inactive':
            queryset = queryset.filter(is_active=False)
        
        return queryset
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['total_count'] = Subscription.objects.count()
        context['active_count'] = Subscription.objects.filter(is_active=True).count()
        context['inactive_count'] = Subscription.objects.filter(is_active=False).count()
        return context
        
    def post(self, request):
        subscriber_id = request.POST.get('subscriber_id')
        action = request.POST.get('action')
        
        if subscriber_id and action:
            subscriber = get_object_or_404(Subscription, id=subscriber_id)
            
            if action == 'activate':
                subscriber.is_active = True
                subscriber.save()
                logger.info(f"Activated subscription for {subscriber.email}")
            elif action == 'deactivate':
                subscriber.is_active = False
                subscriber.save()
                logger.info(f"Deactivated subscription for {subscriber.email}")
                
        return redirect('users:subscribers_list')

# Landing page
class LandingPageView(AccessMixin, TemplateView):
    template_name = 'users/landing_page.html'

    def dispatch(self, request, *args, **kwargs):
        # Remove the redirection for logged in users to allow them to access the homepage
        return super().dispatch(request, *args, **kwargs)



class CustomSignUpView(View):
    template_name = 'users/signup.html'
    form_class = CustomUserCreationForm
    success_url = reverse_lazy('users:login')
    
    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('pages:contract_upload')
            
        form = self.form_class()
        return render(request, self.template_name, {'form': form})
    
    def post(self, request, *args, **kwargs):
        form = self.form_class(request.POST)
        
        if form.is_valid():
            user = form.save()
            messages.success(request, "Account created successfully! You can now login.")
            
            # Option 1: Redirect to login page
            return redirect(self.success_url)
            
            # Option 2: Automatically log in the user after signup
            # login(request, user)
            # return redirect('pages:contract_upload')
        
        return render(request, self.template_name, {'form': form})
    
    
class UserDetailView(LoginRequiredMixin, DetailView):
    model = User
    context_object_name = 'user'
    template_name = 'users/user_detail.html'  # Template for user details


class UserRedirectView(LoginRequiredMixin, RedirectView):
    permanent = False

    def get_redirect_url(self):
        return reverse_lazy("users:detail", kwargs={"pk": self.request.user.pk})

# Profile
class UserProfileView(LoginRequiredMixin, TemplateView):
    """
    View for user profile page with complete real data integration.
    """
    template_name = 'users/user_profile.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['user'] = user
        
        # Import models here to avoid circular imports
        from rizz.pages.models import Contract, ExtractedData
        
        # Get all contracts for this user
        all_contracts = Contract.objects.filter(user=user)
        
        # Get recent contracts for this user - limit to 5 for display
        recent_contracts = all_contracts.order_by('-uploaded_at')[:5]
        context['contracts'] = recent_contracts
        
        # Count total contracts
        contract_count = all_contracts.count()
        context['contract_count'] = contract_count
        
        # Count high risk contracts (using sensitivity_level)
        high_risk_contracts = all_contracts.filter(
            Q(sensitivity_level='high') | Q(sensitivity_level='critical')
        ).count()
        context['high_risk_contracts'] = high_risk_contracts
        
        # Count completed contracts
        completed_contracts = all_contracts.filter(status='completed').count()
        context['completed_contracts'] = completed_contracts
        
        # Count in-progress contracts
        in_progress_contracts = all_contracts.filter(
            Q(status='pending') | Q(status='processing')
        ).count()
        context['in_progress_contracts'] = in_progress_contracts
        
        # Count total extracted items
        total_items = ExtractedData.objects.filter(contract__in=all_contracts).count()
        context['total_extracted_items'] = total_items
        
        # Count risks detected (HIGH risk items)
        risks_detected = ExtractedData.objects.filter(
            contract__in=all_contracts,
            risk='HIGH'
        ).count()
        context['risks_detected'] = risks_detected
        
        # Calculate hours saved - approximately 3 hours per contract
        hours_saved = contract_count * 3
        context['hours_saved'] = hours_saved
        
        # Get risk level distribution for all contracts
        risk_distribution = {
            'HIGH': all_contracts.filter(
                Q(sensitivity_level='high') | Q(sensitivity_level='critical')
            ).count(),
            'MEDIUM': all_contracts.filter(sensitivity_level='medium').count(),
            'LOW': all_contracts.filter(sensitivity_level='low').count()
        }
        context['risk_distribution'] = risk_distribution
        
        # Get status distribution
        status_distribution = {
            'COMPLETED': all_contracts.filter(status='completed').count(),
            'IN_PROGRESS': all_contracts.filter(
                Q(status='pending') | Q(status='processing')
            ).count(),
            'FAILED': all_contracts.filter(status='failed').count()
        }
        context['status_distribution'] = status_distribution
        
        # Get contract items by file size
        contract_sizes = {}
        for contract in all_contracts:
            contract_sizes[contract.id] = {
                'file_name': contract.file_name,
                'file_size_mb': round(contract.file_size / (1024 * 1024), 2),
                'file_size_kb': round(contract.file_size / 1024)
            }
        context['contract_sizes'] = contract_sizes
        
        # Add extracted items count for each contract
        for contract in recent_contracts:
            contract.extracted_items_count = ExtractedData.objects.filter(contract=contract).count()
        
        return context
        
class ProfileUpdateView(LoginRequiredMixin, UpdateView):
    """
    Enhanced view for updating user profile with AJAX support
    """
    model = Profile
    fields = ['address', 'date_of_birth', 'profile_picture', 'bio', 'professional_title']
    template_name = 'users/profile_update.html'
    success_url = reverse_lazy('users:user_profile')
    
    def get_object(self, queryset=None):
        """Get or create profile for the current user"""
        profile, created = Profile.objects.get_or_create(user=self.request.user)
        return profile
    
    def form_valid(self, form):
        """Handle normal form submission and update user name if provided"""
        response = super().form_valid(form)
        
        # Update user name if it's included in the request
        name = self.request.POST.get('name')
        if name:
            user = self.request.user
            user.name = name
            user.save()
            
        messages.success(self.request, "Profile updated successfully!")
        
        # Return JSON response for AJAX requests
        if self.request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({
                'status': 'success',
                'message': 'Profile updated successfully'
            })
            
        return response
    
    def form_invalid(self, form):
        """Handle form validation errors"""
        if self.request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({
                'status': 'error',
                'message': 'Form validation failed',
                'errors': form.errors
            }, status=400)
            
        return super().form_invalid(form)
    

# Login and Logout views using Django's built-in views
class CustomLoginView(View):
    template_name = 'users/login.html'
    
    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('pages:contract_upload')
        
        # Create empty form context
        context = {}
        return render(request, self.template_name, context)
    
    def post(self, request, *args, **kwargs):
        username = request.POST.get('login')
        password = request.POST.get('password')
        
        if not username or not password:
            messages.error(request, "Please provide both username/email and password.")
            return render(request, self.template_name, {'error': 'Please provide both username/email and password.'})
        
        # Authenticate user with custom backend
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            if user.is_active:
                # Regenerate the session ID to prevent session fixation
                if hasattr(request, 'session'):
                    request.session.flush()
                
                # Log the user in
                login(request, user)
                
                # Explicitly regenerate session key after login
                request.session.cycle_key()
                
                messages.success(request, f"Welcome back, {user.name or user.username}!")
                
                # Redirect to next page or default
                next_url = request.GET.get('next', reverse_lazy('pages:contract_upload'))
                return redirect(next_url)
            else:
                messages.error(request, "Your account is inactive. Please contact support.")
                return render(request, self.template_name, {'error': 'Your account is inactive.'})
        else:
            messages.error(request, "Invalid username/email or password.")
            return render(request, self.template_name, {'error': 'Invalid username/email or password.'})
        
class LogoutView(auth_views.LogoutView):
    next_page = reverse_lazy('home') 

class ManageAdminsView(UserPassesTestMixin, ListView):
    model = User
    template_name = 'users/manage_admins.html'
    context_object_name = 'admins'

    def test_func(self):
        return self.request.user.is_superuser



class StartFreeTrialView(View):
    form_class = FreeTrialForm
    template_name = 'users/landing_page.html'  

    def get(self, request, *args, **kwargs):
        form = self.form_class()
        return render(request, self.template_name, {'form': form})

    def post(self, request, *args, **kwargs):
        form = self.form_class(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            FreeTrialUser.objects.get_or_create(email=email)

            # Send email notification to user
            user_subject = "Welcome to Your Free Trial!"
            user_message = "Thank you for starting a free trial. Enjoy exploring our AI-powered contract analysis platform!"
            from_email = settings.DEFAULT_FROM_EMAIL
            send_mail(user_subject, user_message, from_email, [email], fail_silently=False)
            
            # Send email notification to admin
            admin_subject = "New Free Trial Registration"
            admin_message = f"Someone with the email {email} has started a free trial."
            admin_email = "nsungi180@gmail.com"  # Replace with actual admin email
            send_mail(admin_subject, admin_message, from_email, [admin_email], fail_silently=False)

            # Add success message
            messages.success(request, f'Free trial started successfully! Check your email ({email}) for details.')
            
            return redirect('home')  # Redirect to landing page with success message
        
        # Form validation failed
        messages.error(request, 'Please provide a valid email address.')
        return render(request, self.template_name, {'form': form})
    

class ManageEmailsView(ListView):
    model = FreeTrialUser
    template_name = 'users/manage_emails.html'
    context_object_name = 'emails'
    
    

class UpdateEmailView(UpdateView):
    model = FreeTrialUser
    form_class = FreeTrialForm
    template_name = 'users/update_email.html'
    success_url = reverse_lazy('users:manage_emails')

    def form_valid(self, form):
        messages.success(self.request, 'Email updated successfully.')
        return super().form_valid(form)



class DeleteEmailView(DeleteView):
    model = FreeTrialUser
    template_name = 'users/delete_email.html'
    success_url = reverse_lazy('users:manage_emails')

    def delete(self, request, *args, **kwargs):
        messages.success(request, 'Email deleted successfully.')
        return super().delete(request, *args, **kwargs)     
    
    
class HowItWorksView(TemplateView):
    template_name = 'users/how_works.html'
    
    
class FeaturesView(TemplateView):
    template_name = 'users/features.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['additional_info'] = 'Featured data'
        return context




#Admin picture

class AdminProfileView(TemplateView):
    template_name = "contracts/extraction_step2.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Fetch an admin profile that should be displayed to everyone
        admin_profile = AdminProfile.objects.filter(user__is_superuser=True).first()

        # If a user is authenticated, fetch their admin profile; otherwise, show the default admin profile
        if not isinstance(self.request.user, AnonymousUser):
            profile, created = AdminProfile.objects.get_or_create(user=self.request.user)
        else:
            profile = admin_profile  # Assign the default admin profile

        context["profile"] = profile  # Pass the profile to the template
        return context

    
# Admin picture
class AdminProfileUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    model = AdminProfile
    form_class = AdminProfileForm
    template_name = "users/admin_profile_update.html"
    success_url = reverse_lazy("pages:contract_extraction")

    def get_object(self, queryset=None):
        # Get or create the profile
        profile, created = AdminProfile.objects.get_or_create(user=self.request.user)
        return profile

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Profile updated successfully!")
        return response

    def test_func(self):
        return self.request.user.is_superuser
    
    
 #Contact us secction  
class ContactUsView(FormView):
    template_name = "users/contact_us.html"
    form_class = ContactRequestForm

    def form_valid(self, form):
        # Save the message to the database
        contact_request = form.save()

        # Send an email notification
        self.send_contact_email(contact_request)

        # Display success message
        messages.success(self.request, "Your request has been sent successfully!")

        # Redirect to the success page with some context
        return redirect(reverse("users:contact_success") + f"?name={contact_request.full_name}")
    

    def send_contact_email(self, contact_request):
        """ Sends an email from the sender to the admin with a reply-to setup """
        subject = f"New Contact Request: {contact_request.subject}"
        message_body = f"""
        A new contact request has been submitted.

        Full Name: {contact_request.full_name}
        Subject: {contact_request.subject}
        Message:
        {contact_request.message}

        Please respond as soon as possible.
        """
        
        admin_email = "nsungi180@gmail.com"  # Change to your recipient email(s)
        sender_email = contact_request.email  # Email from the hidden input field

        email = EmailMessage(
            subject=subject,
            body=message_body,
            from_email=settings.DEFAULT_FROM_EMAIL,  # Use your system email for sending
            to=[admin_email],  # Email goes to the site admin
            reply_to=[sender_email],  # Allows the admin to reply directly to the sender
        )

        email.send(fail_silently=False)  # Send the email and raise errors if any



class ContactSuccessView(TemplateView):
    template_name = 'users/contact_success.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['name'] = self.request.GET.get('name', '')
        return context
    
    
# Admin review request
class AdminContactRequestsView(LoginRequiredMixin, UserPassesTestMixin, ListView):
    model = ContactRequest
    template_name = "users/admin_contact_requests.html"
    context_object_name = "contact_requests"
    ordering = ['-submitted_at']

    def test_func(self):
        return self.request.user.is_superuser  # Restrict access to admins only
    
    

class KnowledgeBaseView(TemplateView):
    """
    A view that renders the Knowledge Base Explorer page.
    This page provides various resources including FAQs, tutorials, and API documentation.
    """
    template_name = "users/knowledge_base.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["sections"] = [
            {"title": "Getting Started", "icon": "fas fa-rocket text-primary", "description": "Set up and start using our platform efficiently."},
            {"title": "Frequently Asked Questions", "icon": "fas fa-question-circle text-warning", "description": "Quick answers to the most common queries."},
            {"title": "Step-by-Step Tutorials", "icon": "fas fa-graduation-cap text-success", "description": "Master our tools with guided tutorials."},
            {"title": "Support Center", "icon": "fas fa-headset text-danger", "description": "Get assistance from our support team."},
            {"title": "API Documentation", "icon": "fas fa-code text-dark", "description": "Integrate seamlessly with our API."},
            {"title": "Community Forum", "icon": "fas fa-users text-info", "description": "Join discussions and connect with experts."},
        ]
        return context
    
    

# Rating feedback mechanism
class SubmitRatingView(View):
    def get(self, request):
        try:
            rating = request.GET.get('rating')
            feedback = request.GET.get('feedback', '')

            # Save the rating
            ContractRating.objects.create(
                rating=rating,
                feedback=feedback
            )

            # Generate dynamic feedback message based on rating
            messages = {
                1: "We're sorry to hear that! We'll work hard to improve.",
                2: "Thanks for the feedback. We'll strive to do better.",
                3: "Thank you for your feedback! We appreciate your balanced review.",
                4: "Great to hear you had a good experience!",
                5: "Excellent! We're thrilled you're fully satisfied!"
            }
            feedback_message = messages.get(int(rating), "Thank you for your feedback!")

            return JsonResponse({'status': 'success', 'message': feedback_message})

        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


class AboutPageView(TemplateView):
    template_name = 'users/about.html'


class TermsConditionsView(TemplateView):
    template_name = 'users/terms&conditions.html'


class PrivacyPolicyView(TemplateView):
    template_name = 'users/privacy_policy.html'


class Documentation(TemplateView):
    template_name = 'users/documentation.html'                              
    
    
class HelpCenter(TemplateView):
    template_name = 'users/help_center.html'    
 
# Contract Solutions Views
class ComplianceCheckView(TemplateView):
    """
    View for contract compliance checking functionality.
    """
    template_name = 'users/compliance_check.html'

class RiskAssessmentView(TemplateView):
    """
    View for contract risk assessment functionality.
    """
    template_name = 'users/risk_assessment.html'

class AllContractServicesView(TemplateView):
    """
    View showing all available contract services.
    """
    template_name = 'users/all_contract_services.html'

# Resources Views
class KnowledgeBaseView(TemplateView):
    """
    View for the knowledge base section.
    Oh! This already exists in your code.
    """
    template_name = 'users/knowledge_base.html'

class SampleContractsView(TemplateView):
    """
    View for sample contract templates that users can download.
    """
    template_name = 'users/sample_contracts.html'

# Account Management Views
class UserSettingsView(LoginRequiredMixin, TemplateView):
    """
    View for user settings page with tabs for different setting categories.
    """
    template_name = 'users/user_settings.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get active tab from request
        active_tab = self.request.GET.get('tab', 'security')
        context['active_tab'] = active_tab
        
        # Add user data
        user = self.request.user
        context['user'] = user
        
        # Get user's profile or create it if it doesn't exist
        profile, created = Profile.objects.get_or_create(user=user)
        context['profile'] = profile
        
        # Get contract statistics
        contracts = Contract.objects.filter(user=user)
        context['contract_count'] = contracts.count()
        context['completed_contracts'] = contracts.filter(status='completed').count()
        
        # Get the user's last login
        context['last_login'] = user.last_login
        
        # Check if user has active subscription
        # This could connect to a payment processor or subscription model in a real app
        context['has_subscription'] = False
        
        # Calculate days remaining in trial
        # In a real app this would come from a subscription model
        if not context['has_subscription']:
            # Simulate trial period - 14 days from account creation
            days_since_creation = (timezone.now() - user.date_joined).days
            days_remaining = max(0, 14 - days_since_creation)
            
            context['subscription'] = {
                'plan': 'Free Trial',
                'status': 'active' if days_remaining > 0 else 'expired',
                'days_remaining': days_remaining,
                'features': ['Up to 5 contract analyses', 'Basic risk analysis', 'PDF exports']
            }
        
        # Add notification preferences
        # In a real app, these would come from a user preferences model
        context['notification_preferences'] = {
            'contract_completed': True,
            'high_risk_alerts': True,
            'shared_contracts': True,
            'marketing_updates': False,
            'frequency': 'immediate'
        }
        
        # Add connected services
        # In a real app, these would come from an integration model
        context['connected_services'] = {
            'google_drive': False,
            'dropbox': False,
            'onedrive': False,
            'third_party_apps': []
        }
        
        # Add privacy settings
        context['privacy_settings'] = {
            'share_analytics': True,
            'store_anonymized_data': True
        }
        
        # Add security information
        # Get active sessions (in a real app, this would come from a session store)
        context['active_sessions'] = [{
            'device': 'Current Device',
            'os': self.get_client_os(),
            'browser': self.get_client_browser(),
            'location': 'Unknown',
            'last_active': timezone.now(),
            'is_current': True
        }]
        
        # Check if 2FA is enabled (in a real app this would be in a user model)
        context['two_fa_enabled'] = False
        
        return context
    
    def get_client_os(self):
        """Get client operating system from user agent"""
        user_agent = self.request.META.get('HTTP_USER_AGENT', '').lower()
        
        if 'windows' in user_agent:
            return 'Windows'
        elif 'mac' in user_agent:
            return 'MacOS'
        elif 'iphone' in user_agent or 'ipad' in user_agent:
            return 'iOS'
        elif 'android' in user_agent:
            return 'Android'
        elif 'linux' in user_agent:
            return 'Linux'
        else:
            return 'Unknown'
    
    def get_client_browser(self):
        """Get client browser from user agent"""
        user_agent = self.request.META.get('HTTP_USER_AGENT', '').lower()
        
        if 'chrome' in user_agent and 'edge' not in user_agent:
            return 'Chrome'
        elif 'firefox' in user_agent:
            return 'Firefox'
        elif 'safari' in user_agent and 'chrome' not in user_agent:
            return 'Safari'
        elif 'edge' in user_agent:
            return 'Edge'
        elif 'opera' in user_agent or 'opr' in user_agent:
            return 'Opera'
        else:
            return 'Unknown'
    
    @transaction.atomic
    def post(self, request, *args, **kwargs):
        """Handle AJAX settings updates"""
        try:
            # Get setting type from request
            setting_type = request.POST.get('setting_type')
            
            if setting_type == 'password':
                # Handle password change
                current_password = request.POST.get('current_password')
                new_password = request.POST.get('new_password')
                confirm_password = request.POST.get('confirm_password')
                
                # Validate passwords match
                if new_password != confirm_password:
                    return JsonResponse({
                        'status': 'error',
                        'message': 'New passwords do not match'
                    }, status=400)
                
                # Validate current password
                if not request.user.check_password(current_password):
                    return JsonResponse({
                        'status': 'error',
                        'message': 'Current password is incorrect'
                    }, status=400)
                
                # Validate password strength
                if len(new_password) < 8:
                    return JsonResponse({
                        'status': 'error',
                        'message': 'Password must be at least 8 characters long'
                    }, status=400)
                
                # Update password
                request.user.set_password(new_password)
                request.user.save()
                
                # Return success response
                return JsonResponse({
                    'status': 'success',
                    'message': 'Password updated successfully'
                })
                
            elif setting_type == 'notifications':
                # Handle notification settings
                # In a real app, you would update a user preferences model
                contract_completed = request.POST.get('contract_completed') == 'on'
                high_risk_alerts = request.POST.get('high_risk_alerts') == 'on'
                shared_contracts = request.POST.get('shared_contracts') == 'on'
                marketing_updates = request.POST.get('marketing_updates') == 'on'
                frequency = request.POST.get('frequency', 'immediate')
                
                # Store these preferences (simulated here)
                # In a real app, save to database
                
                return JsonResponse({
                    'status': 'success',
                    'message': 'Notification preferences updated'
                })
                
            elif setting_type == 'privacy':
                # Handle privacy settings
                # In a real app, you would update a user preferences model
                share_analytics = request.POST.get('share_analytics') == 'on'
                store_anonymized_data = request.POST.get('store_anonymized_data') == 'on'
                
                # Store these preferences (simulated here)
                # In a real app, save to database
                
                return JsonResponse({
                    'status': 'success',
                    'message': 'Privacy settings updated'
                })
                
            elif setting_type == 'connections':
                # Handle service connections
                # In a real app, you would update integrations
                service = request.POST.get('service')
                action = request.POST.get('action', 'connect')
                
                if service not in ['google_drive', 'dropbox', 'onedrive']:
                    return JsonResponse({
                        'status': 'error',
                        'message': 'Invalid service'
                    }, status=400)
                
                # Simulate connection/disconnection
                # In a real app, this would involve OAuth flow
                
                return JsonResponse({
                    'status': 'success',
                    'message': f'Service {service} {"connected" if action == "connect" else "disconnected"} successfully'
                })
                
            elif setting_type == 'account':
                # Handle account operations
                action = request.POST.get('action')
                
                if action == 'delete':
                    # Validate password before deletion
                    password = request.POST.get('password')
                    if not request.user.check_password(password):
                        return JsonResponse({
                            'status': 'error',
                            'message': 'Incorrect password'
                        }, status=400)
                    
                    # Mark user as inactive instead of deleting
                    request.user.is_active = False
                    request.user.save()
                    
                    # In a real app, you might want to schedule actual deletion
                    # or anonymize user data
                    
                    return JsonResponse({
                        'status': 'success',
                        'message': 'Account deletion processed'
                    })
                
                elif action == 'download_data':
                    # In a real app, this would generate a data export
                    
                    return JsonResponse({
                        'status': 'success',
                        'message': 'Data export request received. You will be notified when ready.'
                    })
                    
                else:
                    return JsonResponse({
                        'status': 'error',
                        'message': 'Unknown account action'
                    }, status=400)
            
            else:
                # Unknown setting type
                return JsonResponse({
                    'status': 'error',
                    'message': 'Unknown setting type'
                }, status=400)
                
        except Exception as e:
            # Log the error
            print(f"Settings update error: {str(e)}")
            # Return error response
            return JsonResponse({
                'status': 'error',
                'message': f'Error updating settings: {str(e)}'
            }, status=400)
    

class ContractHistoryView(LoginRequiredMixin, ListView):
    """
    View for showing complete user's contract history with all needed data.
    """
    template_name = 'users/contract_history.html'
    context_object_name = 'contracts'
    paginate_by = 10
    
    def get_queryset(self):
        # Import here to avoid circular imports
        from rizz.pages.models import Contract
        
        # Apply filters if any
        status_filter = self.request.GET.get('status')
        risk_filter = self.request.GET.get('risk')
        date_filter = self.request.GET.get('date')
        search_query = self.request.GET.get('search')
        
        queryset = Contract.objects.filter(user=self.request.user)
        
        # Apply status filter
        if status_filter and status_filter != 'all':
            queryset = queryset.filter(status=status_filter)
            
        # Apply risk filter
        if risk_filter and risk_filter != 'all':
            queryset = queryset.filter(sensitivity_level=risk_filter)
            
        # Apply date filter
        if date_filter:
            today = now().date()
            if date_filter == 'today':
                queryset = queryset.filter(uploaded_at__date=today)
            elif date_filter == 'week':
                week_ago = today - timedelta(days=7)
                queryset = queryset.filter(uploaded_at__date__gte=week_ago)
            elif date_filter == 'month':
                month_ago = today - timedelta(days=30)
                queryset = queryset.filter(uploaded_at__date__gte=month_ago)
            elif date_filter == 'year':
                year_ago = today - timedelta(days=365)
                queryset = queryset.filter(uploaded_at__date__gte=year_ago)
        
        # Apply search query
        if search_query:
            queryset = queryset.filter(
                Q(file_name__icontains=search_query) | 
                Q(title__icontains=search_query)
            )
        
        # Order by most recent
        return queryset.order_by('-uploaded_at')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from rizz.pages.models import Contract, ExtractedData
        
        # Get all contracts for this user
        all_contracts = Contract.objects.filter(user=self.request.user)
        
        # Get contract statistics matching the UI in the screenshots
        context['total_contracts'] = all_contracts.count()
        
        # High risk contracts
        context['high_risk_contracts'] = all_contracts.filter(
            Q(sensitivity_level='high') | Q(sensitivity_level='critical')
        ).count()
        
        # Completed contracts
        context['completed_contracts'] = all_contracts.filter(status='completed').count()
        
        # In progress contracts
        context['in_progress_contracts'] = all_contracts.filter(
            Q(status='pending') | Q(status='processing')
        ).count()
        
        # Add extracted items count for each contract
        for contract in context['contracts']:
            contract.extracted_items_count = ExtractedData.objects.filter(contract=contract).count()
            # Format file size
            if contract.file_size >= 1024 * 1024:
                contract.formatted_size = f"{round(contract.file_size / (1024 * 1024), 1)} MB"
            else:
                contract.formatted_size = f"{round(contract.file_size / 1024)} KB"
        
        # Pass filters to the template for maintaining state
        context['current_status'] = self.request.GET.get('status', 'all')
        context['current_risk'] = self.request.GET.get('risk', 'all')
        context['current_date'] = self.request.GET.get('date', 'all')
        context['search_query'] = self.request.GET.get('search', '')
        
        return context
    
    
# Analytics View
class ContractAnalyticsView(LoginRequiredMixin, TemplateView):
    """
    View for contract analytics dashboard.
    """
    template_name = 'users/contract_analytics.html'

# Legal & Support Views
class DataSecurityView(TemplateView):
    """
    View for explaining data security measures.
    """
    template_name = 'users/data_security.html'

class CompliancePolicyView(TemplateView):
    """
    View for compliance policies.
    """
    template_name = 'users/compliance_policy.html'

class SecurityView(TemplateView):
    """
    View for security information.
    """
    template_name = 'users/security.html'

class SystemStatusView(TemplateView):
    """
    View for system status information.
    """
    template_name = 'users/system_status.html'
   
class TrialSessionView(View):
    """
    View that creates a trial session for users who want to try the system without login.
    """
    
    def get(self, request):
        if not request.user.is_authenticated:
            # Import User model
            from django.contrib.auth import get_user_model, login
            User = get_user_model()
            
            # Create a unique temp username
            import uuid
            temp_username = f"trial_user_{uuid.uuid4().hex[:8]}"
            
            # Create and save a new user
            user, created = User.objects.get_or_create(
                username=temp_username,
                defaults={
                    'email': f"{temp_username}@example.com",
                    'is_active': True,
                    'is_staff': False,
                    'is_superuser': False,
                }
            )
            
            # Flush the session before login
            if hasattr(request, 'session'):
                request.session.flush()
            
            # Log the user in
            login(request, user)
            
            # Explicitly regenerate session key
            request.session.cycle_key()
            
            # Mark this session as a trial session
            request.session['is_trial_session'] = True
            request.session['temp_username'] = temp_username
            request.session.modified = True
        
        # Redirect to contract upload page
        return redirect('pages:contract_upload')
    
    
def subscribers_list(request):
    # Check if user is admin/staff
    if not request.user.is_staff:
        messages.error(request, "You don't have permission to view this page.")
        return redirect('users:home')
        
    subscribers = Subscription.objects.all().order_by('-subscribed_at')
    return render(request, 'users/subscribers_list.html', {'subscribers': subscribers})
    
    