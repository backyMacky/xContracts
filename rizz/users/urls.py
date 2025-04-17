from django.urls import path, reverse_lazy
from django.contrib.auth import views as auth_views
from rizz.pages.views import ContractAnalyticsView
from rizz.users.views import (
    AboutPageView, AdminContactRequestsView, AllContractServicesView, BasePageView, ComplianceCheckView, CompliancePolicyView, 
    ContactSuccessView, ContactUsView, ContractHistoryView, DataSecurityView, Documentation,
    HelpCenter, KnowledgeBaseView, LandingPageView, 
    PrivacyPolicyView, CustomSignUpView, CustomLoginView,
    LogoutView, RiskAssessmentView, SampleContractsView, SecurityView, SubmitRatingView, SubscribeNewsletterView, SubscribersListView, SystemStatusView,
    TermsConditionsView, UserDetailView, 
    ProfileUpdateView, ManageAdminsView, StartFreeTrialView, 
    ManageEmailsView, UpdateEmailView, DeleteEmailView, 
    HowItWorksView, FeaturesView, AdminProfileView, 
    AdminProfileUpdateView, TrialSessionView, UserProfileView, UserSettingsView
)

# Name of the installed app
app_name = 'users'

urlpatterns = [
    path('', LandingPageView.as_view(), name='home'),
    path('base/', BasePageView.as_view(), name='base_page'),
     
    # Authentication URLs
    path('login/', CustomLoginView.as_view(), name='login'),
    path('signup/', CustomSignUpView.as_view(), name='signup'),
    path('logout/', LogoutView.as_view(), name='logout'),

    path('how-it-works/', HowItWorksView.as_view(), name='how_it_works'),
    path('features/', FeaturesView.as_view(), name='features'),
    path('about/', AboutPageView.as_view(), name='about'),
    path('terms_conditions/', TermsConditionsView.as_view(), name='terms_conditions'),
    path('privacy_policy/', PrivacyPolicyView.as_view(), name='privacy_policy'),
    path('documentation/', Documentation.as_view(), name='documentation'),
    path('help_center/', HelpCenter.as_view(), name='help_center'),
    
    # Legal & Support URLs
    path('data-security/', DataSecurityView.as_view(), name='data_security'),
    path('compliance-policy/', CompliancePolicyView.as_view(), name='compliance_policy'),
    path('security/', SecurityView.as_view(), name='security'),
    path('system-status/', SystemStatusView.as_view(), name='system_status'),
    
    # Contract Solutions URLs
    path('compliance-check/', ComplianceCheckView.as_view(), name='compliance_check'),
    path('risk-assessment/', RiskAssessmentView.as_view(), name='risk_assessment'),
    path('contract-services/', AllContractServicesView.as_view(), name='all_contract_services'),


    # User profile related paths
    path('profile/', UserProfileView.as_view(), name='user_profile'),
    path('profile/<int:pk>/', UserDetailView.as_view(), name='user_detail'),
    path('profile/update/', ProfileUpdateView.as_view(), name='profile_update'),
     
    # User settings
    path('settings/', UserSettingsView.as_view(), name='user_settings'),
    
    # Admin management
    path('admin/manage/', ManageAdminsView.as_view(), name='manage_admins'),

    # Password change and reset URLs remain using Django's views
    path('password_change/', auth_views.PasswordChangeView.as_view(template_name='users/password_change_form.html'), name='password_change'),
    path('password_change/done/', auth_views.PasswordChangeDoneView.as_view(template_name='users/password_change_done.html'), name='password_change_done'),
    path('admin/manage/', ManageAdminsView.as_view(), name='manage_admins'),
    path('password_reset/', auth_views.PasswordResetView.as_view(template_name='users/password_reset_form.html',success_url=reverse_lazy('users:password_reset_done'),email_template_name='registration/password_reset_email.html',subject_template_name='registration/password_reset_subject.txt',), name='password_reset'),

    path('password_reset/done/', auth_views.PasswordResetDoneView.as_view(template_name='users/password_reset_done.html',), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='users/password_reset_confirm.html',success_url=reverse_lazy('users:password_reset_complete'),), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(template_name='users/password_reset_complete.html',), name='password_reset_complete'),

    path('start-free-trial/', StartFreeTrialView.as_view(), name='start_free_trial'),
    path('emails/manage/', ManageEmailsView.as_view(), name='manage_emails'),
    path('emails/update/<int:pk>/', UpdateEmailView.as_view(), name='update_email'),
    path('emails/delete/<int:pk>/', DeleteEmailView.as_view(), name='delete_email'),
    path("admin/profile/", AdminProfileView.as_view(), name="admin_profile"),
    path("admin/profile/update/", AdminProfileUpdateView.as_view(), name="admin_profile_update"),
    path('contact-us/', ContactUsView.as_view(), name='contact_us'),
    path('contact_success/', ContactSuccessView.as_view(), name='contact_success'),
    path('admin/contact-requests/', AdminContactRequestsView.as_view(), name='admin_contact_requests'),
    path("knowledge-base/", KnowledgeBaseView.as_view(), name="knowledge_base"),
    path('submit-rating/', SubmitRatingView.as_view(), name='submit_rating'),
    path("trial/", view=TrialSessionView.as_view(), name="trial_session"),
    path('subscribe/', SubscribeNewsletterView.as_view(), name='subscribe_newsletter'),
    path('subscribers/', SubscribersListView.as_view(), name='subscribers_list'),

    # Resources URLs
    path('sample-contracts/', SampleContractsView.as_view(), name='sample_contracts'),
    
    # Contract History
    path('contract-history/', ContractHistoryView.as_view(), name='contract_history'),
    path('analytics/', ContractAnalyticsView.as_view(), name='contract_analytics'),
]