from django.urls import path
from channels.routing import URLRouter

from rizz.users.consumers import UserConsumer
from rizz.pages.consumers import PageConsumer, MetadataConsumer, ExtractionConsumer  # Add ExtractionConsumer import

# Define WebSocket URL patterns
websocket_urlpatterns = [
    # Pattern for contract metadata - this matches what client is trying to connect to
    path('ws/pages/<str:page_id>/', PageConsumer.as_asgi()),
    
    # Pattern for contract data with both formats the client might use
    path('ws/contracts/<str:contract_id>/', MetadataConsumer.as_asgi()),
    path('ws/contracts/<str:contract_id>/metadata/', MetadataConsumer.as_asgi()),
    
    # Add extraction WebSocket endpoint
    path('ws/extraction/<str:contract_id>/', ExtractionConsumer.as_asgi()),
    
    # Add additional patterns for any other endpoints the clients try to use
    path('ws/<str:contract_id>/', MetadataConsumer.as_asgi()),
    path('ws/metadata/<str:contract_id>/', MetadataConsumer.as_asgi()),
]