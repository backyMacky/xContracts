# Standard library imports
import json
import logging

# Django imports
from django.shortcuts import get_object_or_404
from django.views import View
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

# Third-party libraries
from openai import OpenAI
from config.settings.base import OPENAI_API_KEY

# Local imports
from rizz.pages.models import Contract, ContractClause, ExtractedData, ContractLearningFeedback

# Initialize OpenAI client
client = OpenAI(api_key=OPENAI_API_KEY)

# Set up logger
logger = logging.getLogger(__name__)

# Handle  editing process for sections
class SectionEditView(View):
    def post(self, request, contract_id, section_key):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            data = json.loads(request.body)
            content = data.get('content')
            
            if not content:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Content is required'
                }, status=400)

            # Get existing summary from session
            summary = request.session.get(f'summary_{contract_id}', {})
            
            # Create the section if it doesn't exist
            if not isinstance(summary, dict):
                summary = {}
            
            if section_key not in summary:
                summary[section_key] = {}
            
            # Update the content
            if isinstance(summary[section_key], dict):
                summary[section_key]['content'] = content
            else:
                summary[section_key] = {'content': content}

            # Save back to session
            request.session[f'summary_{contract_id}'] = summary
            
            return JsonResponse({
                'status': 'success',
                'message': 'Section updated successfully'
            })
            
        except Exception as e:
            logger.error(f"Error in section edit: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

# Handle redo section process
class SectionRedoView(View):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)
    
    def combine_inputs(self, contract):
        """Combine contract data into a unified text block."""
        extracted_texts = ExtractedData.objects.filter(contract=contract).values_list('description', flat=True)
        return "\n".join(extracted_texts)
    
    def post(self, request, contract_id, section_key):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            combined_text = self.combine_inputs(contract)  # Use combine_inputs to gather data

            # Create specific prompt for this section
            prompt = f"""
            Please regenerate the {section_key.replace('_', ' ').title()} section.
            Focus on providing fresh insights and analysis.
            
            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )

            new_content = response.choices[0].message.content
            
            # Update session
            summary = request.session.get(f'summary_{contract_id}', {})
            if not isinstance(summary, dict):
                summary = {}
            
            summary[section_key] = {'content': new_content}
            request.session[f'summary_{contract_id}'] = summary

            return JsonResponse({
                'status': 'success',
                'content': new_content
            })

        except Exception as e:
            logger.error(f"Error redoing section: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

# Rdit terms in a contract
class TermEditView(View):
    def post(self, request, contract_id, term_id):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            term = get_object_or_404(ExtractedData, id=term_id, contract=contract)
            
            # Parse JSON data
            try:
                data = json.loads(request.body)
            except json.JSONDecodeError:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Invalid JSON data'
                }, status=400)
            
            # Validate fields
            field_map = {
                'term': 'term',
                'description': 'description',
                'risk': 'risk',
                'compliance': 'compliance'
            }
            
            for field, model_field in field_map.items():
                if field in data:
                    value = data[field]
                    if not value:
                        return JsonResponse({
                            'status': 'error',
                            'message': f'{field} cannot be empty'
                        }, status=400)
                    
                    # Validate specific fields
                    if field == 'risk' and value not in ['HIGH', 'MEDIUM', 'LOW']:
                        return JsonResponse({
                            'status': 'error',
                            'message': 'Invalid risk level'
                        }, status=400)
                    if field == 'compliance' and value not in ['COMPLIANT', 'NON-COMPLIANT']:
                        return JsonResponse({
                            'status': 'error',
                            'message': 'Invalid compliance status'
                        }, status=400)
                    
                    setattr(term, model_field, value)
            
            term.save()
            
            return JsonResponse({
                'status': 'success',
                'term': {
                    'id': term.id,
                    'term': term.term,
                    'description': term.description,
                    'risk': term.risk,
                    'compliance': term.compliance
                }
            })
            
        except (Contract.DoesNotExist, ExtractedData.DoesNotExist):
            return JsonResponse({
                'status': 'error',
                'message': 'Term not found'
            }, status=404)
        except Exception as e:
            logger.error(f"Error in term edit: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

# Redo all terms in a category
class CategoryRedoView(View):
    """Handle redoing all terms in a category"""
    def post(self, request, contract_id, category):
        try:
            contract = get_object_or_404(Contract, id=contract_id)
            combined_text = self.combine_inputs(contract)
            
            prompt = f"""
            Regenerate analysis for all terms in the {category} category.
            For each term provide:
            1. Brief description
            2. Risk assessment (HIGH/MEDIUM/LOW)
            3. Compliance status (COMPLIANT/NON-COMPLIANT)
            
            Contract Text:
            <contract_text>{combined_text[:4000]}</contract_text>
            """
            
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a contract analysis expert.IMPORTANT: Do not use special characters such as #, @, *, &, <, >, |, \\ in your responses. Use clean, plain text only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.2
            )
            
            from django.db import transaction
            from django.forms.models import model_to_dict
            
            with transaction.atomic():
                # Store original terms for history
                original_terms = list(ExtractedData.objects.filter(
                    contract=contract,
                    category=category
                ).values())
                
                # Update terms
                terms = ExtractedData.objects.filter(contract=contract, category=category)
                updated_terms = []
                
                for term in terms:
                    term.description = self.extract_description(response.choices[0].message.content)
                    term.risk = self.extract_risk(response.choices[0].message.content)
                    term.compliance = self.extract_compliance(response.choices[0].message.content)
                    term.save()
                    updated_terms.append(model_to_dict(term))
                
                # Store regeneration history
                ContractLearningFeedback.objects.create(
                    contract=contract,
                    feedback=f"Category redone: {category}",
                    original_content=json.dumps(original_terms),
                    regenerated_content=json.dumps(updated_terms),
                    successful=True
                )
            
            return JsonResponse({
                'status': 'success',
                'terms': updated_terms
            })
            
        except Exception as e:
            logger.error(f"Error in category redo: {str(e)}")
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)
    
    def combine_inputs(self, contract):
        """Combines file content, text message, and voice transcript."""
        combined_parts = []

        if contract.file:
            try:
                file_text = self.extract_file_content(contract.file.path)
                if file_text:
                    combined_parts.append(("DOCUMENT CONTENT:", file_text))
            except Exception as e:
                logger.error(f"Error extracting file content: {str(e)}")

        return "\n\n".join([f"{header}\n{content}" for header, content in combined_parts])

    def extract_file_content(self, file_path):
        if file_path.lower().endswith('.pdf'):
            return self.extract_from_pdf(file_path)
        elif file_path.lower().endswith('.docx'):
            return self.extract_from_docx(file_path)
        return None

    def extract_from_pdf(self, file_path):
        try:
            from PyPDF2 import PdfReader
            text_content = []
            with open(file_path, 'rb') as file:
                pdf = PdfReader(file)
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        text_content.append(text)
            return "\n".join(text_content)
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            return None

    def extract_from_docx(self, file_path):
        try:
            from docx import Document
            doc = Document(file_path)
            return "\n".join([paragraph.text for paragraph in doc.paragraphs])
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            return None
            
    def extract_description(self, content):
        """Extract description from AI response"""
        import re
        try:
            match = re.search(r'description:\s*(.*?)(?=risk:|compliance:|$)', content, re.IGNORECASE | re.DOTALL)
            if match:
                return match.group(1).strip()
            return "Description not available"
        except Exception as e:
            logger.error(f"Error extracting description: {str(e)}")
            return "Description not available"
            
    def extract_risk(self, content):
        """Extract risk level from AI response"""
        import re
        try:
            match = re.search(r'risk:\s*(HIGH|MEDIUM|LOW)', content, re.IGNORECASE)
            if match:
                return match.group(1).upper()
            return "MEDIUM"  # Default risk level
        except Exception as e:
            logger.error(f"Error extracting risk: {str(e)}")
            return "MEDIUM"
            
    def extract_compliance(self, content):
        """Extract compliance status from AI response"""
        import re
        try:
            match = re.search(r'compliance:\s*(COMPLIANT|NON-COMPLIANT)', content, re.IGNORECASE)
            if match:
                return match.group(1).upper()
            return "COMPLIANT"  # Default compliance status
        except Exception as e:
            logger.error(f"Error extracting compliance: {str(e)}")
            return "COMPLIANT"