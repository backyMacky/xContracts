import json
from typing import Any, Dict, List, Optional
from crewai import Agent, Crew, Process, Task
from datetime import datetime
import PyPDF2
from openai import OpenAI, RateLimitError, APIError, APITimeoutError
from django.conf import settings
import logging
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log
)

logger = logging.getLogger(__name__)

class MetadataProcessor:
    """
    Enhanced metadata processor with improved error handling and retry logic.
    """
    def __init__(self):
        self.client = OpenAI(
            api_key=settings.OPENAI_API_KEY
        )
        self.model = "gpt-3.5-turbo-1106"  # Using the latest GPT-3.5-turbo model

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10),
        retry=retry_if_exception_type((RateLimitError, APIError, APITimeoutError)),
        before_sleep=before_sleep_log(logger, logging.INFO)
    )
    
    def process_document(self, document) -> Dict[str, Any]:
        """Process document and extract metadata with enhanced error handling."""
        try:
            # Set initial status
            document.status = 'processing'
            document.error_message = None  # Clear any previous error messages
            document.save()

            # Extract text from the PDF document
            text = self._extract_text(document.file)
            if not text:
                raise Exception("No text content could be extracted from the PDF")
            
            document.raw_text = text
            document.save()

            # Extract metadata using OpenAI GPT
            metadata = self._extract_metadata(text)
            validated_metadata = self._validate_metadata(metadata)
            self._update_document_metadata(document, validated_metadata)

            document.status = 'completed'
            document.save()

            return validated_metadata

        except Exception as e:
            logger.error(f"Error processing document: {str(e)}", exc_info=True)
            document.status = 'failed'
            document.error_message = str(e)
            document.save()
            raise

    def _extract_text(self, file) -> str:
        """Extract text from a PDF file with enhanced error handling."""
        text = ""
        try:
            with open(file.path, 'rb') as pdf_file:
                reader = PyPDF2.PdfReader(pdf_file)
                for page in reader.pages:
                    extracted = page.extract_text()
                    if extracted:
                        text += extracted + "\n"
            
            if not text.strip():
                raise Exception("No text content extracted from PDF")
                
            return text
        except Exception as e:
            logger.error(f"PDF extraction failed: {str(e)}", exc_info=True)
            raise Exception(f"PDF extraction failed: {str(e)}")

    def _extract_metadata(self, text: str) -> Dict[str, Any]:
        """Extract metadata using OpenAI's GPT model with enhanced error handling."""
        try:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are an expert metadata extractor specializing in contract and legal document analysis. "
                        "Extract metadata fields from the document text and return a structured JSON object. "
                        "If uncertain about a field, use 'undefined' rather than making assumptions. "
                        "Be thorough but concise in your analysis."
                    )
                },
                {
                    "role": "user",
                    "content": f"""
                    Analyze the following document text and extract metadata for these fields:
                    1. Basic Information:
                    - document_title: Extract the official title
                    - document_type: Identify the type (e.g., Contract, Agreement, Amendment)
                    - document_id: Find any unique identifier

                    2. Content Summary:
                    - summary: Provide a minimum 250-word summary
                    - keywords: Extract 10 most relevant keywords
                    - industry: Identify the primary industry sector

                    3. Parties and Signatories:
                    - parties: List all involved parties
                    - parties_obligations: Detail key obligations
                    - signatories: List all signatories

                    4. Dates and Terms:
                    - creation_date: Document creation date
                    - start_date: Agreement start date
                    - end_date: Agreement end date
                    - renewal_terms: Renewal conditions

                    5. Legal and Financial:
                    - jurisdiction: Governing law jurisdiction
                    - dispute_resolution: Dispute resolution mechanism
                    - territory: Geographical scope
                    - contract_value: Total contract value
                    - payment_terms: Payment conditions
                    - termination: Termination clauses

                    6. Products/Services:
                    - products_services_items: List all products/services covered

                    Document Text:
                    {text[:8000]}  # Limit text length to avoid token limits

                    Return only the JSON object without any additional text or markdown formatting.
                    """
                }
            ]

            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0.2,
                    max_tokens=2000,
                    response_format={"type": "json_object"}  # Force JSON response
                )

                metadata = json.loads(response.choices[0].message.content)
                return metadata

            except Exception as api_error:
                logger.error(f"OpenAI API error: {str(api_error)}")
                raise Exception(f"Error calling OpenAI API: {str(api_error)}")

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse OpenAI response as JSON: {response.choices[0].message.content if 'response' in locals() else 'No response'}")
            raise Exception(f"Failed to parse metadata JSON: {str(e)}")
        except Exception as e:
            logger.error(f"Metadata extraction failed: {str(e)}", exc_info=True)
            raise

    def _validate_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and clean extracted metadata with enhanced error handling."""
        try:
            required_fields = [
                'document_title', 'document_type', 'document_id', 'summary',
                'keywords', 'parties', 'parties_obligations', 'signatories',
                'start_date', 'end_date', 'renewal_terms', 'jurisdiction',
                'dispute_resolution', 'industry', 'products_services_items',
                'territory', 'contract_value', 'payment_terms', 'creation_date',
                'author', 'termination'
            ]

            validated_metadata = {}
            
            # Process each field
            for field in required_fields:
                value = metadata.get(field, "undefined")
                
                # Handle array fields
                if field in ['keywords', 'parties', 'signatories', 'products_services_items']:
                    if isinstance(value, str):
                        # Convert comma-separated strings to lists
                        value = [item.strip() for item in value.split(',')] if value != "undefined" else []
                    elif not isinstance(value, list):
                        value = []
                    validated_metadata[field] = value
                
                # Handle date fields
                elif field in ['start_date', 'end_date', 'creation_date']:
                    if value and value != "undefined":
                        try:
                            # Attempt to parse and standardize date format
                            date_obj = datetime.strptime(value, '%Y-%m-%d')
                            validated_metadata[field] = date_obj.strftime('%Y-%m-%d')
                        except ValueError:
                            validated_metadata[field] = None
                    else:
                        validated_metadata[field] = None
                
                # Handle all other fields
                else:
                    validated_metadata[field] = str(value) if value else "undefined"

            return validated_metadata

        except Exception as e:
            logger.error(f"Metadata validation failed: {str(e)}", exc_info=True)
            raise Exception(f"Metadata validation failed: {str(e)}")

    def _update_document_metadata(self, document, metadata: Dict[str, Any]):
        """Update the document with extracted metadata."""
        try:
            # Update each field if it exists on the document model
            for field, value in metadata.items():
                if hasattr(document, field):
                    setattr(document, field, value)
            
            # Store the complete metadata as JSON
            document.raw_metadata = metadata
            document.save()
            
        except Exception as e:
            logger.error(f"Metadata update failed: {str(e)}", exc_info=True)
            raise Exception(f"Metadata update failed: {str(e)}")





 