import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from .models import Contract, ContractLearningFeedback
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
        self.contract_id = self.scope['url_route']['kwargs'].get('contract_id', 'default')
        self.room_group_name = f'contract_{self.contract_id}'

        # Join room group
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        # Log connection attempt
        print(f"WebSocket connection attempt for contract {self.contract_id}")
        
        await self.accept()
        
        # Send connection confirmation
        await self.send(text_data=json.dumps({
            'type': 'connection_established',
            'contract_id': self.contract_id
        }))
        
        print(f"WebSocket connection established for contract {self.contract_id}")

    async def disconnect(self, close_code):
        # Leave room group
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )
        logger.info(f"WebSocket connection closed for contract {self.contract_id}")

    async def receive(self, text_data):
        try:
            # Parse the incoming data
            try:
                data = json.loads(text_data)
            except json.JSONDecodeError as json_error:
                logger.error(f"Invalid JSON received: {str(json_error)}")
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error_type': 'json_parse_error',
                    'message': 'Invalid message format received.'
                }))
                return

            message_type = data.get('type')

            # Handle different message types
            if message_type == 'chat_message':
                await self.handle_chat_message(data)
            elif message_type == 'heartbeat':
                await self.handle_heartbeat()
            else:
                logger.warning(f"Unknown message type: {message_type}")
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error_type': 'unknown_message_type',
                    'message': f'Unknown message type: {message_type}'
                }))

        except Exception as e:
            logger.error(f"Error processing WebSocket message: {str(e)}", exc_info=True)
            # Return more detailed error information
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error_type': 'processing_error',
                'message': f'An error occurred while processing your message: {str(e)}'
            }))


    async def handle_chat_message(self, data):
        """Handle chat message with improved validation and error handling"""
        # Extract and validate message
        message = data.get('message', '').strip()
        if not message:
            await self.send(text_data=json.dumps({
                'type': 'chat_reply',
                'message': 'Please provide a valid message.'
            }))
            return

        # Extract and validate contract ID
        contract_id = data.get('contract_id')
        if not contract_id:
            logger.error(f"Missing contract_id in chat message request")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error_type': 'missing_contract_id',
                'message': 'Missing contract ID in request.'
            }))
            return

        # Process the message
        try:
            # Let the client know we're processing
            await self.send(text_data=json.dumps({
                'type': 'processing',
                'message': 'Processing your message...'
            }))

            # Process the message
            response = await self.process_chat_message(contract_id, message)

            if response:
                await self.send(text_data=json.dumps({
                    'type': 'chat_reply',
                    'message': response
                }))
            else:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error_type': 'empty_response',
                    'message': 'I apologize, but I encountered an error processing your request. Please try again.'
                }))
        except Exception as e:
            logger.error(f"Error processing chat message: {str(e)}", exc_info=True)
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error_type': 'processing_error',
                'message': f'Error processing your message: {str(e)}'
            }))

    async def handle_heartbeat(self):
        """Handle heartbeat message"""
        try:
            await self.send(text_data=json.dumps({
                'type': 'heartbeat',
                'timestamp': timezone.now().isoformat(),
                'status': 'active'
            }))
        except Exception as e:
            logger.error(f"Error sending heartbeat response: {str(e)}")
            # We don't send an error response for heartbeat failures
            # as this would create more traffic when there's already an issue


    @database_sync_to_async
    def process_chat_message(self, contract_id, message):
        """Process chat message with improved error handling and response details"""
        logger.info(f"Processing chat message for contract ID {contract_id}")
        
        # Validate contract_id format before database query
        if not contract_id or not str(contract_id).isdigit():
            logger.error(f"Invalid contract ID format: {contract_id}")
            return "Invalid contract ID. Please refresh the page and try again."
        
        try:
            # Get the contract
            contract = Contract.objects.get(id=contract_id)
            logger.info(f"Found contract: {contract.title or contract.file_name}")
            
            # Create a view instance
            view = ContractContextView()
            
            # Get the combined text with error handling
            try:
                combined_text = view.combine_inputs(contract)
                if not combined_text:
                    logger.warning(f"Empty combined text for contract {contract_id}")
                    return "I couldn't extract any content from this contract. Please check the file and try again."
            except Exception as input_error:
                logger.error(f"Error combining inputs: {str(input_error)}", exc_info=True)
                return "I encountered an error reading the contract content. Please check the file format."
            
            # Store conversation history (improved implementation)
            try:
                # First try to get from database
                history = list(ContractLearningFeedback.objects.filter(
                    contract=contract,
                    feedback__startswith="Context Conversation:"
                ).order_by('-created_at')[:5].values('user_feedback', 'regenerated_content'))
                
                # Convert to expected format
                conversation_history = []
                for entry in history:
                    if entry.get('user_feedback'):
                        conversation_history.append({
                            'role': 'user',
                            'content': entry.get('user_feedback'),
                        })
                    if entry.get('regenerated_content'):
                        conversation_history.append({
                            'role': 'assistant',
                            'content': entry.get('regenerated_content'),
                        })
            except Exception as history_error:
                logger.warning(f"Error retrieving history: {str(history_error)}")
                conversation_history = []
            
            # Add current user message to history
            conversation_history.append({
                'role': 'user',
                'content': message,
                'timestamp': timezone.now().isoformat()
            })
            
            try:
                # Generate summary with better error handling
                logger.info(f"Generating summary using OpenAI API")
                summary_obj = None
                
                try:
                    # Check if we already have a summary in database or cache
                    from django.core.cache import cache
                    summary_text = cache.get(f'contract_summary_{contract_id}')
                    
                    if not summary_text:
                        # Generate summary
                        summary_obj = client.chat.completions.create(
                            model="gpt-4o-mini",  # Use smaller model for summary
                            messages=[
                                {"role": "system", "content": "Distill all the information in the contract into a concise summary for CPO, procurement while focusing on the key clauses and deliverables, financial terms, and other important details. Do not use special characters such as #, @, *, &, <, >, |, in your responses. Use clean, plain text only. Avoid using markdown formatting."},
                                {"role": "user", "content": combined_text[:8000]}
                            ],
                            max_tokens=1000,
                            temperature=0.2
                        )
                        
                        summary_text = summary_obj.choices[0].message.content
                        
                        # Cache the summary
                        cache.set(f'contract_summary_{contract_id}', summary_text, 3600)
                    
                    logger.info(f"Generated/retrieved summary of {len(summary_text)} characters")
                except Exception as summary_error:
                    logger.error(f"Error generating summary: {str(summary_error)}", exc_info=True)
                    summary_text = "Contract summary unavailable due to processing error."
                
                # Create conversation prompt with available data
                prompt = f"""
                Context: This is a contract analysis conversation.
                Contract ID: {contract_id}
                Contract Title: {contract.title or 'Untitled'}
                Contract Type: {contract.file_type}
                Contract Summary: {summary_text[:1000]}
                
                Previous conversation:
                {json.dumps(conversation_history[-3:]) if conversation_history else "No previous conversation"}
    
                User Question: {message}
    
                Please provide a helpful response regarding the contract details.
                Be clear and concise in your response. Focus on facts and data.
                If you reference specific parts of the contract, explain their significance.
    
                IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, in your responses.
                Use clean, plain text only. Avoid using markdown formatting.
                """
                
                # Get AI response
                logger.info(f"Sending chat prompt to OpenAI API")
                response = client.chat.completions.create(
                    model="gpt-4o-mini",  # Use smaller model for faster responses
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
                logger.info(f"Received response of {len(assistant_message)} characters")
                
            except Exception as openai_error:
                logger.error(f"OpenAI API error: {str(openai_error)}", exc_info=True)
                return "I apologize, but I encountered an error with the AI service. Please try again later."
            
            # Clean the response text
            try:
                assistant_message = view.clean_text(assistant_message)
            except Exception as clean_error:
                logger.warning(f"Error cleaning text: {str(clean_error)}")
                # Use original text if cleaning fails
            
            # Add assistant response to history
            conversation_history.append({
                'role': 'assistant',
                'content': assistant_message,
                'timestamp': timezone.now().isoformat()
            })
            
            # Store feedback for learning
            try:
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback=f"Context Conversation: <context>{message}</context>",
                    user_feedback=message,
                    original_content=message,
                    regenerated_content=assistant_message,
                    successful=True
                )
                logger.info(f"Stored conversation feedback in database")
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
            
            elif message_type == 'chat_message':
                await self.handle_chat_message(data)
            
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
