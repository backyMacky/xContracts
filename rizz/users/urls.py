from django.urls import path
from django.contrib.auth import views as auth_views
from rizz.users.views import (AboutPageView, AdminContactRequestsView, BasePageView, ContactSuccessView, ContactUsView, Documentation,
                    HelpCenter, KnowledgeBaseView, LandingPageView, PrivacyPolicyView, SignUpView, 
                    LoginView, LogoutView, SubmitRatingView, SubscribersListView, TermsConditionsView, UserDetailView,
                    UserUpdateView, ProfileUpdateView, ManageAdminsView,StartFreeTrialView, 
                    ManageEmailsView, UpdateEmailView,DeleteEmailView, HowItWorksView, FeaturesView,
                    AdminProfileView, AdminProfileUpdateView, TrialSessionView)

 
#Name of the installed app
app_name = 'users'

urlpatterns = [

    path('', LandingPageView.as_view(), name='home'),
    path('base/', BasePageView.as_view(), name='base_page'),
    path('subscribers/', SubscribersListView.as_view(), name='subscribers_list'),
    path('login/', LoginView.as_view(), name='login'),
    path('signup/', SignUpView.as_view(), name='signup'),
    path('logout/', LogoutView.as_view(), name='logout'),

    path('how-it-works/', HowItWorksView.as_view(), name='how_it_works'),
    path('features/', FeaturesView.as_view(), name='features'),
    path('about/', AboutPageView.as_view(), name='about'),
    path('terms_conditions/', TermsConditionsView.as_view(), name='terms_conditions'),
    path('privacy_policy/', PrivacyPolicyView.as_view(), name='privacy_policy'),
    path('documentation/', Documentation.as_view(), name='documentation'),
    path('help_center/', HelpCenter.as_view(), name='help_center'),
     

    # User profile related paths
    path('profile/<int:pk>/', UserDetailView.as_view(), name='user_detail'),
    path('profile/update/', ProfileUpdateView.as_view(), name='profile_update'),
    path('user/update/', UserUpdateView.as_view(), name='user_update'),

    # Admin management
    path('admin/manage/', ManageAdminsView.as_view(), name='manage_admins'),

    # Optionally include a password change URL
    path('password_change/', auth_views.PasswordChangeView.as_view(template_name='users/password_change_form.html'), name='password_change'),
    path('password_change/done/', auth_views.PasswordChangeDoneView.as_view(template_name='users/password_change_done.html'), name='password_change_done'),
    path('admin/manage/', ManageAdminsView.as_view(), name='manage_admins'),

    # Password reset URLs
    path('password_reset/', auth_views.PasswordResetView.as_view(template_name='users/password_reset_form.html'), name='password_reset'),
    path('password_reset/done/', auth_views.PasswordResetDoneView.as_view(template_name='users/password_reset_done.html'), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='users/password_reset_confirm.html'), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(template_name='users/password_reset_complete.html'), name='password_reset_complete'),

    #Email free trial
    path('start-free-trial/', StartFreeTrialView.as_view(), name='start_free_trial'),
    path('emails/manage/', ManageEmailsView.as_view(), name='manage_emails'),
    path('emails/update/<int:pk>/', UpdateEmailView.as_view(), name='update_email'),
    path('emails/delete/<int:pk>/', DeleteEmailView.as_view(), name='delete_email'),
 
    # Admin
    path("admin/profile/", AdminProfileView.as_view(), name="admin_profile"),
    path("admin/profile/update/", AdminProfileUpdateView.as_view(), name="admin_profile_update"),
    
    # Contract request
    path('contact-us/', ContactUsView.as_view(), name='contact_us'),
    path('contact_success/', ContactSuccessView.as_view(), name='contact_success'),
    path('admin/contact-requests/', AdminContactRequestsView.as_view(), name='admin_contact_requests'),
    
    
    # Knowledge base
    path("knowledge-base/", KnowledgeBaseView.as_view(), name="knowledge_base"),
    
    # Rating feedback mechanism
   path('submit-rating/', SubmitRatingView.as_view(), name='submit_rating'),

    path("trial/", view=TrialSessionView.as_view(), name="trial_session"),

]
