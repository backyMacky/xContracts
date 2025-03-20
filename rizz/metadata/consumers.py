import json
from channels.generic.websocket import AsyncWebsocketConsumer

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
