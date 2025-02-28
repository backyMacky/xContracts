
import json
from channels.generic.websocket import AsyncWebsocketConsumer

class MetadataConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.contract_id = self.scope['url_route']['kwargs']['contract_id']
        self.room_group_name = f"metadata_{self.contract_id}"

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data):
        data = json.loads(text_data)
        message = data.get("message", "")

        await self.channel_layer.group_send(
            self.room_group_name,
            {"type": "metadata_message", "message": message}
        )

    async def metadata_message(self, event):
        await self.send(text_data=json.dumps({"message": event["message"]}))
