# This file is used to define the URL patterns for the project.
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include
from django.urls import path
from django.views import defaults as default_views
from django.views.generic import TemplateView

from rizz.users.views import LandingPageView

urlpatterns = [ 
    # Django Admin, use {% url 'admin:index' %}
    path(settings.ADMIN_URL, admin.site.urls),
    # User management
    #path("accounts/", include("allauth.urls")),
    path('', LandingPageView.as_view(), name='home'),
    path("pages/", include("rizz.pages.urls", namespace="pages")),
    path("users/", include("rizz.users.urls", namespace="users")),
    path("metadata/", include("rizz.metadata.urls")),
    # Your stuff: custom urls includes go here
 
]




# Add static and media file handling in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


if settings.DEBUG:
    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            default_views.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            default_views.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            default_views.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", default_views.server_error),
    ]
   