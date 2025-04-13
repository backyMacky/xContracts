import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from .models import Contract, ContractLearningFeedback
from .views import ContractContextView
from django.utils import timezone
import logging
import traceback
from openai import OpenAI
from django.conf import settings

logger = logging.getLogger(__name__)

# Initialize OpenAI client
client = OpenAI(api_key=settings.OPENAI_API_KEY)

class MetadataConsumer(AsyncWebsocketConsumer):
    """
    Enhanced WebSocket consumer for contract metadata with robust error handling
    """
    
    async def connect(self):
        """
        Handle WebSocket connection with improved error handling
        """
        try:
            self.contract_id = self.scope['url_route']['kwargs'].get('contract_id', 'default')
            self.room_group_name = f'contract_{self.contract_id}'

            # Join room group
            await self.channel_layer.group_add(
                self.room_group_name,
                self.channel_name
            )

            # Log connection attempt
            logger.info(f"WebSocket connection attempt for contract {self.contract_id}")
            
            await self.accept()
            
            # Send connection confirmation
            await self.send(text_data=json.dumps({
                'type': 'connection_established',
                'contract_id': self.contract_id,
                'timestamp': timezone.now().isoformat()
            }))
            
            logger.info(f"WebSocket connection established for contract {self.contract_id}")
        except Exception as e:
            logger.error(f"Error during WebSocket connection for contract {self.contract_id}: {str(e)}")
            # Try to send error message if we've already accepted the connection
            try:
                if hasattr(self, 'accept'):
                    await self.send(text_data=json.dumps({
                        'type': 'error',
                        'error_type': 'connection_error',
                        'message': f'Error establishing connection: {str(e)}',
                        'timestamp': timezone.now().isoformat()
                    }))
            except:
                pass
            # Raise to allow Channels to close the connection
            raise

    async def disconnect(self, close_code):
        """
        Handle WebSocket disconnection with improved cleanup
        """
        try:
            # Leave room group
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
            
            logger.info(f"WebSocket connection closed for contract {self.contract_id} with code {close_code}")
        except Exception as e:
            logger.error(f"Error during WebSocket disconnection for contract {self.contract_id}: {str(e)}")

    async def receive(self, text_data):
        """
        Handle incoming WebSocket messages with improved validation and error handling
        """
        try:
            # Parse the incoming data
            try:
                data = json.loads(text_data)
            except json.JSONDecodeError as json_error:
                logger.error(f"Invalid JSON received: {str(json_error)}")
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error_type': 'json_parse_error',
                    'message': 'Invalid message format received.',
                    'timestamp': timezone.now().isoformat()
                }))
                return

            message_type = data.get('type')

            # Handle different message types
            if message_type == 'chat_message':
                await self.handle_chat_message(data)
            elif message_type == 'heartbeat':
                await self.handle_heartbeat()
            elif message_type == 'connection_test':
                # New message type to test connection
                await self.send(text_data=json.dumps({
                    'type': 'connection_test_response',
                    'status': 'success',
                    'message': 'Connection is working properly',
                    'timestamp': timezone.now().isoformat()
                }))
            # condition check for handshake
            elif message_type == 'handshake':
                await self.handle_handshake(data)
            else:
                logger.warning(f"Unknown message type: {message_type}")
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error_type': 'unknown_message_type',
                    'message': f'Unknown message type: {message_type}',
                    'timestamp': timezone.now().isoformat()
                }))

        except Exception as e:
            error_details = traceback.format_exc()
            logger.error(f"Error processing WebSocket message: {str(e)}\n{error_details}")
            # Return more detailed error information
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error_type': 'processing_error',
                'message': f'An error occurred while processing your message: {str(e)}',
                'timestamp': timezone.now().isoformat()
            }))

    async def handle_handshake(self, data):
        """
        Handle handshake message for client initialization
        """
        try:
            client_info = data.get('client_info', {})
            contract_id = data.get('contract_id')

            logger.info(f"Received handshake from client for contract {contract_id}")

            # Send handshake acknowledgment
            await self.send(text_data=json.dumps({
                'type': 'handshake_ack',
                'status': 'success',
                'message': 'Handshake successful',
                'timestamp': timezone.now().isoformat()
            }))
        except Exception as e:
            logger.error(f"Error processing handshake: {str(e)}")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error_type': 'handshake_error',
                'message': f'Error processing handshake: {str(e)}',
                'timestamp': timezone.now().isoformat()
            }))

    async def handle_chat_message(self, data):
        """
        Handle chat message with improved validation and error handling
        """
        # Extract and validate message
        message = data.get('message', '').strip()
        if not message:
            await self.send(text_data=json.dumps({
                'type': 'chat_reply',
                'message': 'Please provide a valid message.',
                'timestamp': timezone.now().isoformat()
            }))
            return

        # Extract and validate contract ID
        contract_id = data.get('contract_id')
        if not contract_id:
            logger.error(f"Missing contract_id in chat message request")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error_type': 'missing_contract_id',
                'message': 'Missing contract ID in request.',
                'timestamp': timezone.now().isoformat()
            }))
            return

        # Process the message
        try:
            # Let the client know we're processing
            await self.send(text_data=json.dumps({
                'type': 'processing',
                'message': 'Processing your message...',
                'timestamp': timezone.now().isoformat()
            }))

            # Process the message
            response = await self.process_chat_message(contract_id, message)

            if response:
                await self.send(text_data=json.dumps({
                    'type': 'chat_reply',
                    'message': response,
                    'timestamp': timezone.now().isoformat()
                }))
            else:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error_type': 'empty_response',
                    'message': 'I apologize, but I encountered an error processing your request. Please try again.',
                    'timestamp': timezone.now().isoformat()
                }))
        except Exception as e:
            error_details = traceback.format_exc()
            logger.error(f"Error processing chat message: {str(e)}\n{error_details}")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error_type': 'processing_error',
                'message': f'Error processing your message: {str(e)}',
                'timestamp': timezone.now().isoformat()
            }))

    async def handle_heartbeat(self):
        """
        Handle heartbeat message for connection keep-alive
        """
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
        """
        Process chat message with improved error handling and response details
        """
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

            # Use ThreadPoolExecutor for making OpenAI API calls concurrently
            from concurrent.futures import ThreadPoolExecutor
            import time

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

            with ThreadPoolExecutor(max_workers=2) as executor:
                # Generate summary and prepare prompt concurrently
                summary_future = executor.submit(
                    self.generate_summary, 
                    combined_text
                )

                # Wait for summary
                try:
                    summary_text = summary_future.result(timeout=10)  # 10 second timeout
                except Exception as e:
                    logger.error(f"Error generating summary: {str(e)}")
                    summary_text = "Contract summary unavailable due to processing error."

                # Create prompt with all available information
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
                try:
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

    def generate_summary(self, text):
        """
        Generate or retrieve summary with caching
        """
        from django.core.cache import cache
        
        # Try to get from cache first
        cache_key = f'summary_{hash(text[:500])}'
        cached_summary = cache.get(cache_key)
        if cached_summary:
            return cached_summary
        
        # Generate new summary
        try:
            summary_prompt = f"Summarize this contract briefly: {text[:4000]}"
            
            summary_response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract summary assistant."},
                    {"role": "user", "content": summary_prompt}
                ],
                max_tokens=200,
                temperature=0.3
            )
            
            summary_text = summary_response.choices[0].message.content
            
            # Cache the summary
            cache.set(cache_key, summary_text, 3600)
            
            return summary_text
        except Exception as e:
            logger.error(f"Error generating summary: {str(e)}")
            return "Contract summary not available"
        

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

            elif message_type == 'handshake':
                # Handle handshake
                client_info = data.get('client_info', {})
                await self.send(text_data=json.dumps({
                    'type': 'handshake_ack',
                    'status': 'success',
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

class ExtractionConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for handling contract extraction progress updates."""
    
    async def connect(self):
        self.contract_id = self.scope['url_route']['kwargs'].get('contract_id', 'default')
        self.room_group_name = f"contract_{self.contract_id}"
        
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
        
        logger.info(f"WebSocket extraction connection established for contract {self.contract_id}")
    
    async def disconnect(self, close_code):
        # Leave room group with error handling
        try:
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
            logger.info(f"WebSocket connection closed for contract {self.contract_id}, code: {close_code}")
        except Exception as e:
            logger.error(f"Error during disconnect: {str(e)}")
    
    async def receive(self, text_data):
        """Handle messages from the client"""
        try:
            data = json.loads(text_data)
            message_type = data.get('type', '')
            
            if message_type == 'start_extraction':
                # Start extraction process
                from rizz.pages.tasks import async_contract_extraction
                
                await self.send(text_data=json.dumps({
                    'type': 'extraction_started',
                    'message': 'Extraction process has been queued'
                }))
                
                # Start extraction as Celery task
                async_contract_extraction.delay(self.contract_id)
            
            elif message_type == 'heartbeat':
                # Respond to heartbeat
                await self.send(text_data=json.dumps({
                    'type': 'heartbeat_response',
                    'timestamp': timezone.now().isoformat()
                }))

            elif message_type == 'handshake':
                # Handle handshake
                client_info = data.get('client_info', {})
                await self.send(text_data=json.dumps({
                    'type': 'handshake_ack',
                    'status': 'success',
                    'timestamp': timezone.now().isoformat()
                }))

        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Invalid JSON data received'
            }))
        except Exception as e:
            logger.error(f"Error in WebSocket receive: {str(e)}")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'An error occurred processing your request'
            }))
    
    # Handler methods for channel layer messages
    
    async def extraction_progress(self, event):
        """Send extraction progress updates to the client"""
        await self.send(text_data=json.dumps({
            'type': 'extraction_progress',
            'message': event['message']
        }))
    
    async def extraction_complete(self, event):
        """Send extraction completion notification to the client"""
        await self.send(text_data=json.dumps({
            'type': 'extraction_complete',
            'message': event['message']
        }))
    
    async def extraction_error(self, event):
        """Send extraction error notification to the client"""
        await self.send(text_data=json.dumps({
            'type': 'extraction_error',
            'message': event['message']
        }))