import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from .models import Contract
from .views import ContractContextView
from django.utils import timezone
import logging
from openai import OpenAI
from django.conf import settings

logger = logging.getLogger(__name__)

# Initialize OpenAI client
client = OpenAI(api_key=settings.OPENAI_API_KEY)

class MetadataConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.contract_id = self.scope['url_route']['kwargs']['contract_id']
        self.room_group_name = f'contract_{self.contract_id}'

        # Join room group
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()
        
        # Send connection confirmation
        await self.send(text_data=json.dumps({
            'type': 'connection_established',
            'contract_id': self.contract_id
        }))
        
        logger.info(f"WebSocket connection established for contract {self.contract_id}")

    async def disconnect(self, close_code):
        # Leave room group
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )
        logger.info(f"WebSocket connection closed for contract {self.contract_id}")

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
            message_type = data.get('type')
            
            if message_type == 'chat_message':
                message = data.get('message', '').strip()
                contract_id = data.get('contract_id')
                
                if not message:
                    await self.send(text_data=json.dumps({
                        'type': 'chat_reply',
                        'message': 'Please provide a valid message.'
                    }))
                    return
                
                # Process the message using the ContractContextView
                response = await self.process_chat_message(contract_id, message)
                
                if response:
                    await self.send(text_data=json.dumps({
                        'type': 'chat_reply',
                        'message': response
                    }))
                else:
                    await self.send(text_data=json.dumps({
                        'type': 'chat_reply',
                        'message': 'I apologize, but I encountered an error processing your request. Please try again.'
                    }))
            
            elif message_type == 'heartbeat':
                # Handle heartbeat
                await self.send(text_data=json.dumps({
                    'type': 'heartbeat',
                    'timestamp': timezone.now().isoformat()
                }))
                
        except Exception as e:
            logger.error(f"Error processing WebSocket message: {str(e)}", exc_info=True)
            await self.send(text_data=json.dumps({
                'type': 'chat_reply',
                'message': 'An error occurred while processing your message. Please try again.'
            }))

    @database_sync_to_async
    def process_chat_message(self, contract_id, message):
        try:
            # Get the contract
            contract = Contract.objects.get(id=contract_id)
            
            # Create a view instance
            view = ContractContextView()
            
            # Get the combined text
            combined_text = view.combine_inputs(contract)
            
            # Get conversation history from the database or session
            history = []  # You might want to implement proper history storage
            
            # Add user message to history
            history.append({
                'role': 'user',
                'content': message,
                'timestamp': timezone.now().isoformat()
            })
            
            try:
                # Generate summary
                xsummary = client.chat.completions.create(
                    model="gpt-4",  # Updated to correct model name
                    messages=[
                        {"role": "system", "content": "Distill all the information in the contract into a concise summary for CPO, procurement while focusing on the key clauses and deliverables, financial terms, and other important details. Do not use special characters such as #, @, *, &, <, >, |, in your responses. Use clean, plain text only. Avoid using markdown formatting."},
                        {"role": "user", "content": combined_text[:8000]}
                    ],
                    max_tokens=2500,
                    temperature=0.2
                )
                
                if not xsummary.choices or not xsummary.choices[0].message:
                    raise ValueError("Invalid response structure from OpenAI")
                    
                summary = xsummary.choices[0].message.content
                
                # Create conversation prompt
                prompt = f"""
                Context: This is a contract analysis conversation.
                Contract Title: <title>{contract.title}</title>
                Contract Type: <contract_type>{contract.file_type}</contract_type>
                Contract Summary: <contract_summary>{summary}</contract_summary>
                Previous Messages: <previous_messages>{json.dumps(history[-8:])}</previous_messages> 

                User Question: <user_question>{message}</user_question>

                Please provide a helpful response regarding the contract details.
                Be clear and concise in your response. Focus on facts and data.
                If you reference specific parts of the contract, explain their significance.

                IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, in your responses.
                Use clean, plain text only. Avoid using markdown formatting.
                """
                
                # Get AI response
                response = client.chat.completions.create(
                    model="gpt-4",  # Updated to correct model name
                    messages=[
                        {"role": "system", "content": "You are a helpful contract analysis assistant with expertise in legal documents. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, in your responses. Use clean, plain text only. Avoid using markdown formatting."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=500,
                    temperature=0.2
                )
                
                if not response.choices or not response.choices[0].message:
                    raise ValueError("Invalid response structure from OpenAI")
                    
                assistant_message = response.choices[0].message.content
                
            except Exception as openai_error:
                logger.error(f"OpenAI API error: {str(openai_error)}", exc_info=True)
                return "I apologize, but I encountered an error with the AI service. Please try again later."
            
            # Clean the response text
            assistant_message = view.clean_text(assistant_message)
            
            # Add assistant response to history
            history.append({
                'role': 'assistant',
                'content': assistant_message,
                'timestamp': timezone.now().isoformat()
            })
            
            # Store feedback for learning
            try:
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback=f"Context Conversation: <context>{message}</context>",
                    original_content=message,
                    regenerated_content=assistant_message,
                    successful=True
                )
            except Exception as feedback_error:
                logger.error(f"Error storing feedback: {str(feedback_error)}")
            
            return assistant_message
            
        except Contract.DoesNotExist:
            logger.error(f"Contract not found: {contract_id}")
            return "I apologize, but I couldn't find the contract information. Please try again."
        except Exception as e:
            logger.error(f"Error processing chat message: {str(e)}", exc_info=True)
            return "I apologize, but I encountered an error processing your request. Please try again."

class PageConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.page_id = self.scope['url_route']['kwargs']['page_id']
        self.room_group_name = f'page_{self.page_id}'

        # Join room group
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()
        
        # Send connection confirmation
        await self.send(text_data=json.dumps({
            'type': 'connection_established',
            'page_id': self.page_id
        }))
        
        logger.info(f"WebSocket connection established for page {self.page_id}")

    async def disconnect(self, close_code):
        # Leave room group
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )
        logger.info(f"WebSocket connection closed for page {self.page_id}")

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
            message_type = data.get('type')
            
            if message_type == 'page_update':
                # Handle page-specific updates
                update_data = data.get('data', {})
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'page_update',
                        'data': update_data
                    }
                )
            
            elif message_type == 'heartbeat':
                # Handle heartbeat
                await self.send(text_data=json.dumps({
                    'type': 'heartbeat',
                    'timestamp': timezone.now().isoformat()
                }))
                
        except Exception as e:
            logger.error(f"Error processing WebSocket message: {str(e)}", exc_info=True)
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'An error occurred while processing your message. Please try again.'
            }))

    async def page_update(self, event):
        # Send page update to WebSocket
        await self.send(text_data=json.dumps({
            'type': 'page_update',
            'data': event['data']
        }))
