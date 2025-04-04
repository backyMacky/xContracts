
import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from rizz.routing import websocket_urlpatterns  # Updated import path to match project structure

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.local')  # Adjust based on your settings structure

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": AuthMiddlewareStack(
        URLRouter(
            websocket_urlpatterns
        )
    ),
})