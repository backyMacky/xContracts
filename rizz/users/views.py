from django.core.mail import EmailMessage
from django.core.mail import send_mail
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import AccessMixin, LoginRequiredMixin, UserPassesTestMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.urls import reverse
from django.contrib import messages
from django.contrib.auth import login, authenticate
from django.conf import settings
from django.views import View
from django.views.generic import FormView, TemplateView
from django.views.generic import CreateView, ListView, UpdateView, DeleteView, DetailView, RedirectView
from django.utils.translation import gettext_lazy as _
from rizz.users.models import ContactRequest, ContractRating, FreeTrialUser, Subscription, User, Profile,  AdminProfile, Subscription
from rizz.users.forms import ContactRequestForm, CustomAuthenticationForm, CustomUserCreationForm, FreeTrialForm, ProfileForm, AdminProfileForm, SubscriptionForm
from django.contrib.auth.models import AnonymousUser
from django.contrib.admin.views.decorators import staff_member_required
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
 
 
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
    def post(self, request, *args, **kwargs):
        # Get the email from the form
        email = request.POST.get('email', '').strip().lower()
        
        # Basic validation
        if not email or '@' not in email:
            return JsonResponse({
                'success': False,
                'message': 'Please enter a valid email address.'
            })
        
        try:
            # Check if this email is already subscribed
            existing = Subscription.objects.filter(email=email).first()
            
            if existing:
                if existing.is_active:
                    # Already subscribed
                    return JsonResponse({
                        'success': True,
                        'message': 'You are already subscribed to our newsletter!'
                    })
                else:
                    # Reactivate subscription
                    existing.is_active = True
                    existing.save()
                    return JsonResponse({
                        'success': True,
                        'message': 'Your subscription has been reactivated!'
                    })
            else:
                # Create new subscription
                Subscription.objects.create(email=email, is_active=True)
                return JsonResponse({
                    'success': True,
                    'message': 'Thank you for subscribing to our newsletter!'
                })
        except Exception as e:
            # Handle any errors
            return JsonResponse({
                'success': False,
                'message': 'An error occurred. Please try again later.'
            })
        

class SubscribersListView(LoginRequiredMixin, UserPassesTestMixin, ListView):
    """
    View for listing and managing newsletter subscribers.
    Only accessible to superusers.
    """
    model = Subscription
    template_name = 'users/subscribers_list.html'
    context_object_name = 'subscribers'
    ordering = ['-subscribed_at']  
    
    def test_func(self):
        return self.request.user.is_superuser
        
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_subscribers'] = Subscription.objects.filter(is_active=True).count()
        context['inactive_subscribers'] = Subscription.objects.filter(is_active=False).count()
        context['total_subscribers'] = Subscription.objects.count()
        return context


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

class ProfileUpdateView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    model = Profile
    form_class = ProfileForm
    template_name = 'users/profile_update.html'

    def get_success_url(self):
        return reverse_lazy('users:profile_detail', kwargs={'pk': self.request.user.pk})

    def form_valid(self, form):
        form.instance.user = self.request.user
        return super().form_valid(form)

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
        
        # For debugging
        print(f"Login attempt with username/email: {username}")
        
        if not username or not password:
            messages.error(request, "Please provide both username/email and password.")
            return render(request, self.template_name, {'error': 'Please provide both username/email and password.'})
        
        # Authenticate user with custom backend
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            if user.is_active:
                login(request, user)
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

            # Send email notification
            subject = "Welcome to Your Free Trial!"
            message = "Thank you for starting a free trial. Enjoy exploring our AI-powered contract analysis platform!"
            from_email = settings.DEFAULT_FROM_EMAIL  # Ensure this is configured in settings.py
            recipient_list = [email]

            send_mail(subject, message, from_email, recipient_list, fail_silently=False)

            messages.success(request, 'Free trial started successfully! Check your email for details.')
            return redirect('pages:contract_upload')
        return render(request, self.template_name, {'form': form})
    

class ManageEmailsView(ListView):
    model = FreeTrialUser
    template_name = 'users/manage_emails.html'
    context_object_name = 'emails'
    
    

class UpdateEmailView(UpdateView):
    model = FreeTrialUser
    form_class = FreeTrialForm
    template_name = 'users/update_email.html'
    success_url = reverse_lazy('manage_emails')

    def form_valid(self, form):
        messages.success(self.request, 'Email updated successfully.')
        return super().form_valid(form)



class DeleteEmailView(DeleteView):
    model = FreeTrialUser
    template_name = 'users/delete_email.html'
    success_url = reverse_lazy('manage_emails')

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
class UserProfileView(LoginRequiredMixin, TemplateView):
    """
    View for user profile page.
    """
    template_name = 'users/user_profile.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['user'] = self.request.user
        return context

class UserSettingsView(LoginRequiredMixin, TemplateView):
    """
    View for user settings page.
    """
    template_name = 'users/user_settings.html'

class ContractHistoryView(LoginRequiredMixin, ListView):
    """
    View for showing user's contract history.
    """
    template_name = 'users/contract_history.html'
    context_object_name = 'contracts'
    
    def get_queryset(self):
        # Assuming you have a Contract model with a user field
        from rizz.pages.models import Contract
        return Contract.objects.filter(user=self.request.user).order_by('-uploaded_at')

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
                    'is_staff': False,  # Explicitly set as non-staff
                    'is_superuser': False,  # Ensure they can't be superusers
                }
            )
            
            # Log the user in
            login(request, user)
            
            # Mark this session as a trial session
            request.session['is_trial_session'] = True
            request.session['temp_username'] = temp_username
            request.session.modified = True
        
        # Redirect to contract upload page
        return redirect('pages:contract_upload')
    
    