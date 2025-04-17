# Standard library imports
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
import threading
import requests
            
# Django imports
from django.shortcuts import get_object_or_404
from django.http import JsonResponse
from django.core.cache import cache
from django.views import View
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

# pdf reader
from PyPDF2 import PdfReader

# OpenAI API
from openai import OpenAI
from config.settings.base import OPENAI_API_KEY

# Local models
from rizz.pages.models import Contract, ContractLearningFeedback

# Set up logger
logger = logging.getLogger(__name__)

# Initialize OpenAI client
client = OpenAI(api_key=OPENAI_API_KEY)
@method_decorator(csrf_exempt, name='dispatch')
class ContractContextView(View):
    """Handle contract context conversations with improved fallback support"""

    def get(self, request, contract_id):
        """Return conversation history"""
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            
            # Get conversation history from session
            history = request.session.get(f'conversation_history_{contract_id}', [])
            
            return JsonResponse({
                'status': 'success',
                'history': history
            })
            
        except Exception as e:
            logger.error(f"Error getting conversation history: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
        
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript with enhanced error handling."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file_name}")
                # Check if file exists
                if not os.path.exists(contract.file.path):
                    logger.error(f"File not found: {contract.file.path}")
                else:
                    file_text = self.extract_file_content(contract.file.path)
                    if file_text:
                        logger.info(f"Successfully extracted text: {len(file_text)} characters")
                        combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                    else:
                        logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists - skip transcription to avoid errors
        if contract.voice_transcript:
            combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", "<content>"+contract.voice_transcript+"</content>"))
        elif contract.voice_message:
            logger.info("Voice message exists but skipping transcription")
    
        # Combine all parts with clear separation
        combined_text = "\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        # Return a default message if no content extracted
        if not combined_text:
            logger.warning("No content could be extracted, using fallback")
            combined_text = f"Contract {contract.title or contract.file_name}"
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files with simplified error handling"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            logger.warning(f"Unsupported file format: {file_path}")
            return ""
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            return ""  # Return empty string instead of raising an exception
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF with simplified error handling"""
        try:
            
            text_content = []
            with open(file_path, 'rb') as file:
                pdf = PdfReader(file)
                for page in pdf.pages:
                    try:
                        text = page.extract_text()
                        if text:
                            text_content.append(text)
                    except:
                        # Silently skip problematic pages
                        continue
            return "\n\n".join(text_content)
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            return ""
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX with simplified error handling"""
        try:
            from docx import Document
            doc = Document(file_path)
            return "\n\n".join([paragraph.text for paragraph in doc.paragraphs if paragraph.text])
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            return ""

    def clean_text(self, text):
        """Clean text of special characters with enhanced robustness"""
        if not text:
            return ''

        # Convert non-string values to string
        if not isinstance(text, str):
            text = str(text)

        try:
            # Replace problematic characters
            replacements = {
                '\u2019': "'",  # Right single quotation mark
                '\u201c': '"',  # Left double quotation mark
                '\u201d': '"',  # Right double quotation mark
                '\u2018': "'",  # Left single quotation mark
                '\u2013': '-',  # En dash
                '\u2014': '--', # Em dash
                '\u00a0': ' ',  # Non-breaking space
                '\r': '',       # Carriage return
                '#': '',        # Hash
                '@': '',        # At sign
                '*': '',        # Asterisk
                '&': 'and',     # Ampersand
                '<': 'less than', # Less than
                '>': 'greater than', # Greater than
                '|': '',        # Pipe
                '\\': '',       # Backslash
            }

            for char, replacement in replacements.items():
                text = text.replace(char, replacement)

            # Remove other control characters
            text = ''.join(ch for ch in text if ch >= ' ' or ch in ['\n', '\t'])

            return text
        except Exception as e:
            logger.error(f"Error cleaning text: {str(e)}")
            return text  # Return original text if cleaning fails

    def post(self, request, contract_id):
        """Handle new conversation messages with improved error handling and HTTP fallback support"""
        try:
            logger.info(f"Processing context message for contract: {contract_id}")
            contract = get_object_or_404(Contract, id=contract_id)

            # Extract message from either JSON or form data
            message = ""
            using_fallback = False

            try:
                # Check if the request is JSON or form data
                if request.content_type and 'application/json' in request.content_type:
                    data = json.loads(request.body)
                    message = data.get('message', '').strip()
                    using_fallback = data.get('using_fallback', False)
                else:
                    message = request.POST.get('message', '').strip()
                    using_fallback = request.POST.get('using_fallback') == 'true'

                if using_fallback:
                    logger.info("Request indicates HTTP fallback is being used")
            except Exception as e:
                logger.error(f"Error extracting message: {str(e)}")
                return JsonResponse({
                    'status': 'error',
                    'message': "Could not process your message. Please try again."
                }, status=400)

            if not message:
                logger.warning("Empty message received")
                return JsonResponse({
                    'status': 'error',
                    'message': "Please provide a message"
                }, status=400)

            # Log message
            logger.info(f"Received message: {message[:50]}...")

            # Early company name identification for parallel processing
            try:
                # Try to identify company name from contract title first
                company_name = contract.title if contract.title else None

                # If no title, check if we can extract from file_name
                if not company_name and contract.file_name:
                    # Extract potential company name from file name
                    # Remove extension and common prefixes/suffixes
                    potential_name = os.path.splitext(contract.file_name)[0]
                    potential_name = re.sub(r'(contract|agreement|_|-|[0-9])', ' ', potential_name, flags=re.IGNORECASE)
                    potential_name = ' '.join(word for word in potential_name.split() if len(word) > 2)

                    if potential_name and len(potential_name) > 3:
                        company_name = potential_name

                # If still no company name, quickly get it from combined text
                if not company_name:
                    # Get combined text with error handling
                    try:
                        combined_text = self.combine_inputs(contract)

                        # Use a simplified prompt specifically for fast company name extraction
                        prompt = f"""
                        Extract ONLY the company name from the following text.
                        Return ONLY the company name, nothing else.
                        If multiple companies are mentioned, return the most prominent one.
                        If you cannot find a company name, return "Unknown".

                        Text:
                        {combined_text[:1000]}
                        """

                        response = client.chat.completions.create(
                            model="gpt-4o-mini",  # Use the fastest available model
                            messages=[
                                {"role": "system", "content": "You extract company names from text. Be brief and exact."},
                                {"role": "user", "content": prompt}
                            ],
                            max_tokens=20,  # Limit tokens for speed
                            temperature=0.1  # Low temperature for consistency
                        )

                        extracted_name = response.choices[0].message.content.strip()
                        # Filter out non-answers
                        if extracted_name.lower() not in ['unknown', 'not found', 'not specified', 'not provided']:
                            company_name = extracted_name
                    except Exception as e:
                        logger.error(f"Error in early company name extraction: {str(e)}")

                # If company name found, trigger company info retrieval in background
                if company_name:
                    logger.info(f"Early company name identification: {company_name}")
                    # Trigger company info retrieval without blocking
                    self.trigger_company_info_retrieval(request, contract_id, company_name)
            except Exception as e:
                logger.error(f"Error in early company name identification: {str(e)}")
                # Continue with regular processing - this shouldn't block the main flow

            # Get combined text with error handling
            try:
                combined_text = self.combine_inputs(contract)
                logger.info(f"Combined text length: {len(combined_text)}")
            except Exception as e:
                logger.error(f"Error in combine_inputs: {str(e)}")
                return JsonResponse({
                    'status': 'error',
                    'message': "Error processing contract content. Please try again."
                }, status=500)

            # Clean input message
            message = self.clean_text(message)
            logger.info(f"Cleaned message: {message[:50]}...")

            # Get conversation history
            history = request.session.get(f'conversation_history_{contract_id}', [])
            logger.info(f"Retrieved history with {len(history)} messages")

            # Add user message to history
            history.append({
                'role': 'user',
                'content': message,
                'timestamp': timezone.now().isoformat()
            })

            # Get a simpler summary to avoid errors
            try:
                summary_prompt = f"Summarize this contract briefly: {combined_text[:4000]}"

                summary_response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a contract summary assistant."},
                        {"role": "user", "content": summary_prompt}
                    ],
                    max_tokens=200,
                    temperature=0.3
                )

                summary = summary_response.choices[0].message.content
                logger.info(f"Generated summary of {len(summary)} characters")
            except Exception as e:
                logger.error(f"Error generating summary: {str(e)}")
                summary = "Contract summary not available"

            # Create simplified prompt for chat
            prompt = f"""
            This is a contract analysis question. The contract is about:
            {summary}

            User question: {message}

            Provide a helpful answer based on the contract content. If you don't know, say so.
            """

            # Get AI response
            try:
                logger.info("Making API call to OpenAI")
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a helpful contract analysis assistant."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=500,
                    temperature=0.2
                )

                assistant_message = response.choices[0].message.content
                logger.info(f"Received response: {len(assistant_message)} characters")
            except Exception as e:
                logger.error(f"OpenAI API error: {str(e)}")
                return JsonResponse({
                    'status': 'error',
                    'message': "I'm having trouble generating a response. Please try again later."
                }, status=500)

            # Clean the response text
            assistant_message = self.clean_text(assistant_message)

            # Add assistant response to history
            history.append({
                'role': 'assistant',
                'content': assistant_message,
                'timestamp': timezone.now().isoformat()
            })

            # Update session history
            request.session[f'conversation_history_{contract_id}'] = history[-50:]

            # Try to store feedback but don't fail if it doesn't work
            try:
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback=f"Chat: {message}",
                    original_content=message,
                    regenerated_content=assistant_message,
                    successful=True
                )
            except Exception as e:
                logger.error(f"Error storing feedback: {str(e)}")

            return JsonResponse({
                'status': 'success',
                'response': assistant_message
            })

        except Exception as e:
            logger.error(f"Error handling context message: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': "An error occurred. Please try again."
            }, status=500)

    def process_chat_message(self, contract_id, message):
        """Process chat message with improved concurrency and error handling"""
        try:
            logger.info(f"Processing chat message for contract ID {contract_id}")

            # Get the contract
            contract = Contract.objects.get(id=contract_id)
            logger.info(f"Found contract: {contract.title or contract.file_name}")

            # Get the combined text with error handling
            try:
                combined_text = self.combine_inputs(contract)
                if not combined_text:
                    logger.warning(f"Empty combined text for contract {contract_id}")
                    return "I couldn't extract any content from this contract. Please check the file and try again."
            except Exception as input_error:
                logger.error(f"Error combining inputs: {str(input_error)}", exc_info=True)
                return "I encountered an error reading the contract content. Please check the file format."

            # Generate summary with better error handling
            logger.info(f"Generating summary using OpenAI API")
            summary_text = None

            # Use ThreadPoolExecutor for concurrent operations
            with ThreadPoolExecutor(max_workers=2) as executor:
                # Submit API requests concurrently
                summary_future = executor.submit(
                    self.generate_summary, 
                    combined_text
                )

                # Prepare prompt while summary is being generated
                prompt_future = executor.submit(
                    self.prepare_chat_prompt,
                    contract,
                    message,
                    combined_text
                )

                # Get results from futures
                try:
                    summary_text = summary_future.result()
                    logger.info(f"Generated/retrieved summary of {len(summary_text)} characters")
                except Exception as summary_error:
                    logger.error(f"Error generating summary: {str(summary_error)}", exc_info=True)
                    summary_text = "Contract summary unavailable due to processing error."

                try:
                    prompt = prompt_future.result()
                except Exception as prompt_error:
                    logger.error(f"Error preparing prompt: {str(prompt_error)}", exc_info=True)
                    # Fallback to a simple prompt
                    prompt = f"""
                    User Question: {message}
                    Please provide a helpful response about this contract.
                    """

            # Get AI response
            logger.info(f"Sending chat prompt to OpenAI API")
            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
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

                # Clean the response text
                assistant_message = self.clean_text(assistant_message)

                # Store feedback for learning
                self.store_feedback(contract, message, assistant_message)

                return assistant_message

            except Exception as openai_error:
                logger.error(f"OpenAI API error: {str(openai_error)}", exc_info=True)
                return "I apologize, but I encountered an error with the AI service. Please try again later."

        except Contract.DoesNotExist:
            logger.error(f"Contract not found: {contract_id}")
            return "I apologize, but I couldn't find the contract information. Please try again."
        except Exception as e:
            logger.error(f"Error processing chat message: {str(e)}", exc_info=True)
            return "I apologize, but I encountered an error processing your request. Please try again."

    def generate_summary(self, text):
        """Generate or retrieve summary with caching"""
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

    def prepare_chat_prompt(self, contract, message, text):
        """Prepare the chat prompt with context"""
        # Try to get summary from cache or session
        summary_text = cache.get(f'contract_summary_{contract.id}')
        if not summary_text:
            # Look in session or try to generate a new one
            pass
    
        # Create conversation prompt
        prompt = f"""
        Context: This is a contract analysis conversation.
        Contract ID: {contract.id}
        Contract Title: {contract.title or 'Untitled'}
        Contract Type: {contract.file_type}
        Contract Summary: {summary_text[:1000] if summary_text else 'Not available'}

        Previous conversation:
        {json.dumps(self.get_conversation_history(contract)) if hasattr(self, 'get_conversation_history') else "No previous conversation"}

        User Question: {message}

        Please provide a helpful response regarding the contract details.
        Be clear and concise in your response. Focus on facts and data.
        If you reference specific parts of the contract, explain their significance.

        IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, in your responses.
        Use clean, plain text only. Avoid using markdown formatting.
        """
    
        return prompt

    def store_feedback(self, contract, message, response):
        """Store feedback for learning"""
        try:
            ContractLearningFeedback.objects.create(
                contract=contract,
                feedback=f"Context Conversation: <context>{message}</context>",
                user_feedback=message,
                original_content=message,
                regenerated_content=response,
                successful=True
            )
        except Exception as e:
            logger.error(f"Error storing feedback: {str(e)}")    
        
    def extract_company_name(self, text):
        """Quick extraction of company name from text."""
        try:
            # Use a simplified prompt specifically for fast company name extraction
            prompt = f"""
            Extract ONLY the company name from the following text.
            Return ONLY the company name, nothing else.
            If you cannot find a company name, return "Unknown".

            Text:
            {text[:1000]}
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",  # Use the fastest available model
                messages=[
                    {"role": "system", "content": "You extract company names from text. Be brief and exact."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=20,  # Limit tokens for speed
                temperature=0.1  # Low temperature for consistency
            )

            company_name = response.choices[0].message.content.strip()
            # Filter out non-answers
            if company_name.lower() in ['unknown', 'not found', 'not specified', 'not provided']:
                return None
            return company_name
        
        except Exception as e:
            logger.error(f"Error extracting company name: {str(e)}")
            return None    
        
    def trigger_company_info_retrieval(self, request, contract_id, company_name):
        """Trigger company info retrieval in a non-blocking way."""
        try:
            
            def make_request():
                try:
                    # Get CSRF token
                    csrf_token = None
                    for cookie in request.COOKIES:
                        if 'csrf' in cookie.lower():
                            csrf_token = request.COOKIES[cookie]
                            break
                        
                    # Make API call to status endpoint with company_name
                    api_url = request.build_absolute_uri(f'/pages/contracts/{contract_id}/status/')
                    headers = {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrf_token,
                        'X-Requested-With': 'XMLHttpRequest'
                    }
                    response = requests.post(
                        api_url,
                        json={'company_name': company_name},
                        headers=headers,
                        cookies=request.COOKIES
                    )

                    logger.info(f"Background company info retrieval status: {response.status_code}")
                except Exception as e:
                    logger.error(f"Error in background company info retrieval: {str(e)}")

            # Start thread to make request in background
            thread = threading.Thread(target=make_request)
            thread.daemon = True
            thread.start()

        except Exception as e:
            logger.error(f"Error triggering company info retrieval: {str(e)}")    

# handle  rethink analysis
class ContractRethinkView(View):
    """Handle contract rethinking analysis"""
    
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []
    
        if contract.file:
            try:
                logger.info(f"Processing contract file: {contract.file.name}")
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    logger.info(f"Successfully extracted text: {len(file_text)} characters")
                    combined_parts.append(("DOCUMENT CONTENT:", "<content>"+file_text+"</content>"))
                else:
                    logger.error("No text extracted from file")
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")
    
        # Add text message if exists
        if contract.text_message:
            logger.info("Processing text message")
            combined_parts.append(("TEXT MESSAGE:", "<content>"+contract.text_message+"</content>"))
    
        # Add voice transcript if exists
        if contract.voice_message:
            try:
                logger.info("Processing voice message")
                voice_transcript = contract.voice_transcript
                
                # If transcript doesn't exist yet, create it
                if not voice_transcript and os.path.exists(contract.voice_message.path):
                    try:
                        # Convert voice message to text using OpenAI Whisper
                        voice_file_path = contract.voice_message.path
                        with open(voice_file_path, 'rb') as audio_file:
                            transcript = client.audio.transcriptions.create(
                                model="whisper-1",
                                file=audio_file,
                                response_format="text"
                            )
                            if transcript:
                                logger.info("Successfully transcribed voice message")
                                voice_transcript = transcript
                                # Store transcript in contract
                                contract.voice_transcript = voice_transcript
                                contract.save()
                    except Exception as e:
                        logger.error(f"Error transcribing voice message: {str(e)}")
                
                if voice_transcript:
                    combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", voice_transcript))
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = f"\n\n".join([f"{header}\n{content}" for header, content in combined_parts])
        
        if not combined_text:
            raise ValueError("No content could be extracted from any source")
        
        logger.info(f"Final combined text length: {len(combined_text)}")
        return combined_text
    
    def extract_file_content(self, file_path):
        """Extract text from PDF or DOCX files"""
        try:
            if file_path.lower().endswith('.pdf'):
                return self.extract_from_pdf(file_path)
            elif file_path.lower().endswith('.docx'):
                return self.extract_from_docx(file_path)
            raise ValueError("Unsupported file format")
        except Exception as e:
            logger.error(f"File extraction error: {str(e)}")
            raise Exception(f"Error extracting file content: {str(e)}")
    
    def extract_from_pdf(self, file_path):
        """Extract text from PDF using PyPDF2"""
        try:
            text_content = []
            with open(file_path, 'rb') as file:
                # Create PDF reader object
                pdf = PdfReader(file)
                
                # Extract text from each page
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
                    
            return f"\n\n".join(text_content)
        
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            from docx import Document
            doc = Document(file_path)
            return f"\n\n".join([paragraph.text for paragraph in doc.paragraphs])
        
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")
    
    def post(self, request, contract_id):
        """Generate alternative analysis"""
        try:
            logger.info(f"Rethink analysis requested for contract: {contract_id}")
            contract = get_object_or_404(Contract, id=contract_id)

            # Get original text and current analysis
            try:
                combined_text = self.combine_inputs(contract)
                logger.info(f"Successfully combined text of length: {len(combined_text)}")
            except Exception as e:
                logger.error(f"Error combining inputs: {str(e)}")
                return JsonResponse({
                    'status': 'error',
                    'message': f'Error extracting contract text: {str(e)}'
                }, status=500)
                
            from django.core.cache import cache
            current_analysis = cache.get(f'contract_summary_{contract_id}')
            if not current_analysis:
                logger.info("No current analysis found in cache")
                # Try to get from session
                current_analysis = request.session.get(f'summary_{contract_id}', {})

            # Create rethink prompt with better guidance
            prompt = f"""
            Please provide a fresh, alternative analysis of this contract.
            
            I need a completely different perspective on this document, challenging the common assumptions and offering a contrarian viewpoint.
            
            Focus on:
            1. Alternative interpretations of key clauses that might not be obvious
            2. Different risk perspectives that could be overlooked
            3. New potential implications for the business relationship
            4. Additional considerations for negotiation
            5. Contrasting viewpoints to the standard analysis
            
            Structure your response with clear sections and explain your reasoning clearly.
            Highlight any significant departures from conventional analysis.
            
            IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses.
            Use clean, plain text only. Keep your response concise and focused.
            
            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """

            # Log the API request
            logger.info("Sending request to OpenAI API for rethink analysis")
            
            # Get AI response
            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",  # Using the latest available model
                    messages=[
                        {
                            "role": "system", 
                            "content": "You are a contract analysis expert specializing in providing alternative perspectives and challenging conventional interpretations. You excel at seeing angles others miss and offering constructive alternative viewpoints. IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."
                        },
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=1500,
                    temperature=0.8  # Higher temperature for more creative responses
                )
                
                analysis = response.choices[0].message.content
                logger.info(f"Received analysis of length: {len(analysis)}")
            except Exception as api_error:
                logger.error(f"OpenAI API error: {str(api_error)}")
                return JsonResponse({
                    'status': 'error',
                    'message': f'Error generating analysis: {str(api_error)}'
                }, status=500)

            # Clean the response text
            analysis = self.clean_text(analysis)

            # Format the response with HTML
            formatted_analysis = f"""
            <div class="rethink-analysis">
                <div class="alert alert-warning">
                    <i class="fas fa-lightbulb me-2"></i>
                    <strong>Alternative Perspective</strong>
                </div>
                <div class="analysis-content">
                    {analysis}
                </div>
                <div class="alert alert-info mt-3">
                    <i class="fas fa-info-circle me-2"></i>
                    This analysis provides an alternative viewpoint and may highlight different aspects of the contract.
                </div>
            </div>
            """

            # Store rethink history
            rethink_history = request.session.get(f'rethink_history_{contract_id}', [])
            rethink_history.append({
                'timestamp': timezone.now().isoformat(),
                'analysis': analysis
            })
            request.session[f'rethink_history_{contract_id}'] = rethink_history[-5:]  # Keep last 5 rethinks

            # Store feedback for learning
            try:
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback="Rethink Analysis Requested",
                    original_content=json.dumps(current_analysis) if current_analysis else '',
                    regenerated_content=analysis,
                    successful=True
                )
                logger.info("Successfully stored learning feedback")
            except Exception as db_error:
                logger.error(f"Error storing feedback: {str(db_error)}")
                # Continue anyway as this is not critical

            logger.info("Returning successful response")
            return JsonResponse({
                'status': 'success',
                'analysis': formatted_analysis
            })

        except Exception as e:
            logger.error(f"Error handling rethink: {str(e)}", exc_info=True)
            return JsonResponse({
                'status': 'error',
                'message': f'An error occurred: {str(e)}'
            }, status=500)
        

    def clean_text(self, text):
        """Clean text of special characters"""
        if not text:
            return ''

        # Convert non-string values to string
        if not isinstance(text, str):
            text = str(text)

        # Replace problematic characters
        replacements = {
            '\u2019': "'",  # Right single quotation mark
            '\u201c': '"',  # Left double quotation mark
            '\u201d': '"',  # Right double quotation mark
            '\u2018': "'",  # Left single quotation mark
            '\u2013': '-',  # En dash
            '\u2014': '--', # Em dash
            '\u00a0': ' ',  # Non-breaking space
            '\r': '',       # Carriage return
            '#': '',        # Hash
            '@': '',        # At sign
            '*': '',        # Asterisk
            '&': 'and',     # Ampersand
            '<': 'less than', # Less than
            '>': 'greater than', # Greater than
            '|': '',        # Pipe
            '\\': '',       # Backslash
        }

        for char, replacement in replacements.items():
            text = text.replace(char, replacement)

        # Remove other control characters
        text = ''.join(ch for ch in text if ch >= ' ' or ch in ['\n', '\t'])

        return text