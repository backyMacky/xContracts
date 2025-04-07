from django.urls import path
from channels.routing import URLRouter

from rizz.users.consumers import UserConsumer
from rizz.pages.consumers import PageConsumer, MetadataConsumer, ExtractionConsumer

# Define WebSocket URL patterns
websocket_urlpatterns = [
    # User-specific connections
    path('ws/users/<str:user_id>/', UserConsumer.as_asgi()),
    
    # Pattern for pages - use this for backward compatibility
    path('ws/pages/<str:page_id>/', PageConsumer.as_asgi()),
    
    # Pattern for contract data - multiple formats for client flexibility
    path('ws/contracts/<str:contract_id>/', MetadataConsumer.as_asgi()),
    path('ws/contracts/<str:contract_id>/metadata/', MetadataConsumer.as_asgi()),
    
    # Add extraction WebSocket endpoint
    path('ws/extraction/<str:contract_id>/', ExtractionConsumer.as_asgi()),
    
    # Simplified fallback routes - these must be LAST to avoid conflicts
    path('ws/<str:contract_id>/', MetadataConsumer.as_asgi()),
    path('ws/metadata/<str:contract_id>/', MetadataConsumer.as_asgi()),
]