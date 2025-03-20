from django.urls import re_path
from rizz.users.consumers import UserConsumer
from rizz.pages.consumers import PageConsumer
from rizz.metadata.consumers import MetadataConsumer

websocket_urlpatterns = [
    re_path(r'ws/users/(?P<user_id>\w+)/$', UserConsumer.as_asgi()),
    re_path(r'ws/pages/(?P<page_id>\w+)/$', PageConsumer.as_asgi()),
    
    #  Allow /ws/metadata/ with and without contract_id
    re_path(r'ws/metadata/$', MetadataConsumer.as_asgi()),  # No contract ID
    re_path(r'ws/metadata/(?P<contract_id>[0-9a-f-]+)/$', MetadataConsumer.as_asgi()),  # With UUID-format contract ID
    re_path(r'ws/metadata/default/$', MetadataConsumer.as_asgi()),  # With 'default' as contract ID
]
