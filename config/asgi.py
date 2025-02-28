import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from rizz.routing import websocket_urlpatterns  # Import centralized WebSocket routes
from channels.auth import AuthMiddlewareStack

# Now it matches wsgi.py settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.production')

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": AuthMiddlewareStack(
        URLRouter(
            websocket_urlpatterns  # Single WebSocket entry point for all apps
        )
    ),
})
