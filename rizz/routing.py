 
from django.urls import re_path
from rizz.users.consumers import UserConsumer
from rizz.pages.consumers import PageConsumer, MetadataConsumer  # Import from pages

websocket_urlpatterns = [
    re_path(r'ws/users/(?P<user_id>\w+)/$', UserConsumer.as_asgi()),
    re_path(r'ws/pages/(?P<page_id>\w+)/$', PageConsumer.as_asgi()),
    
    # Contract metadata routes - matching your client's connection attempts
    re_path(r'ws/contracts/(?P<contract_id>\d+)/metadata/$', MetadataConsumer.as_asgi()),
    
    # Keep these for backward compatibility
    re_path(r'ws/metadata/$', MetadataConsumer.as_asgi()),
    re_path(r'ws/metadata/(?P<contract_id>\d+)/$', MetadataConsumer.as_asgi()),
]