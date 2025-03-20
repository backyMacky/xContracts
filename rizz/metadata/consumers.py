import json
import asyncio
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.urls import reverse
from django.http import HttpRequest
from django.contrib.sessions.middleware import SessionMiddleware
from django.conf import settings
import aiohttp
from openai import OpenAI
import logging

logger = logging.getLogger(__name__)

# Initialize OpenAI client
client = OpenAI(api_key=settings.OPENAI_API_KEY)

class MetadataConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        # Get contract_id if provided in URL, or use default
        self.contract_id = self.scope['url_route']['kwargs'].get('contract_id', 'default')
        self.room_group_name = f"metadata_{self.contract_id}"

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()
        
        # Send connection confirmation
        await self.send(text_data=json.dumps({
            'type': 'connection_established',
            'contract_id': self.contract_id
        }))

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
            message_type = data.get("type", "")
            
            # Handle heartbeat messages specially
            if message_type == "heartbeat":
                await self.send(text_data=json.dumps({
                    "type": "heartbeat",
                    "timestamp": data.get("timestamp")
                }))
                return
                
            # Regular message handling
            message = data.get("message", "")
            
            if message and self.contract_id != "default":
                # Process message with ContractContextView
                response = await self.process_message_with_context_view(message)
                
                # Broadcast the response to the group
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {"type": "metadata_message", "message": response}
                )
            else:
                # Echo the message back (simple mode)
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {"type": "metadata_message", "message": message}
                )
                
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({
                "type": "error",
                "message": "Invalid JSON format"
            }))
        except Exception as e:
            await self.send(text_data=json.dumps({
                "type": "error",
                "message": str(e)
            }))

    async def metadata_message(self, event):
        await self.send(text_data=json.dumps({"message": event["message"]}))
        
    @database_sync_to_async
    def process_message_with_context_view(self, message):
        """Calls the ContractContextView to process the message with OpenAI"""
        try:
            from django.urls import reverse
            from django.test import RequestFactory
            from rizz.pages.views import ContractContextView
            
            # Create a fake request to pass to the view
            factory = RequestFactory()
            url = reverse('pages:contract_context', kwargs={'contract_id': self.contract_id})
            request = factory.post(url, {'message': message})
            
            # Add a session to the request
            middleware = SessionMiddleware(lambda req: None)
            middleware.process_request(request)
            request.session.save()
            
            # Pass user from WebSocket connection if available
            if 'user' in self.scope and self.scope['user'] is not None:
                request.user = self.scope['user']
            
            # Call the view
            view = ContractContextView()
            response = view.post(request, self.contract_id)
            
            # Extract the response
            response_data = json.loads(response.content)
            if response_data.get('status') == 'success':
                # Get the AI response from the newest history item
                history = response_data.get('history', [])
                if history and len(history) > 0:
                    # Return the last AI message from history
                    for item in reversed(history):
                        if item.get('role') == 'assistant':
                            return item.get('content', 'No response from AI')
                    
                # Fallback if no AI response found
                return "Message received, but no AI response generated."
            else:
                return f"Error: {response_data.get('message', 'Unknown error')}"
                
        except Exception as e:
            import traceback
            print(f"Error calling ContractContextView: {str(e)}")
            print(traceback.format_exc())
            return f"Error processing message: {str(e)}"
