"""
Script to fix the missing combine_inputs method in the ContractContextView class
in rizz/pages/views.py
"""

import re
import os
import sys

def fix_contract_context_view():
    """Add the missing combine_inputs method to ContractContextView class"""
    views_path = 'rizz/pages/views.py'
    
    # Check if file exists
    if not os.path.exists(views_path):
        print(f"Error: {views_path} not found")
        return False
    
    with open(views_path, 'r', encoding='utf-8') as file:
        content = file.read()
    
    # Find the ContractContextView class
    class_pattern = r'class ContractContextView\(View\):[\s\S]*?def post\(self, request, contract_id\):'
    match = re.search(class_pattern, content)
    
    if not match:
        print("Error: ContractContextView class not found")
        return False
    
    class_content = match.group(0)
    
    # Check if combine_inputs is already defined
    if 'def combine_inputs(self, contract):' in class_content:
        print("combine_inputs method already exists")
        return True
    
    # Create the new content with the combine_inputs method added
    # We want to insert it right before the post method
    
    methods_to_add = '''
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
                        combined_parts.append(("VOICE MESSAGE TRANSCRIPT:", transcript))
                        # Store transcript in contract
                        contract.voice_transcript = transcript
                        contract.save()
            except Exception as e:
                logger.error(f"Error processing voice message: {str(e)}")
    
        # Combine all parts with clear separation
        combined_text = "\\n\\n".join([f"{header}\\n{content}" for header, content in combined_parts])
        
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
                    
            return "\\n".join(text_content)
        except Exception as e:
            logger.error(f"PDF extraction error: {str(e)}")
            raise Exception(f"Error extracting PDF content: {str(e)}")
    
    def extract_from_docx(self, file_path):
        """Extract text from DOCX"""
        try:
            doc = DocxDocument(file_path)
            return "\\n".join([paragraph.text for paragraph in doc.paragraphs])
        except Exception as e:
            logger.error(f"DOCX extraction error: {str(e)}")
            raise Exception(f"Error extracting DOCX content: {str(e)}")

    '''
    
    # Replace the post method pattern with our new methods + post
    new_content = re.sub(
        r'(\s+)def post\(self, request, contract_id\):',
        methods_to_add + r'\1def post(self, request, contract_id):',
        content
    )
    
    # Make sure we actually changed something
    if new_content == content:
        print("Error: Failed to add methods")
        return False
    
    # Write the file
    with open(views_path, 'w', encoding='utf-8') as file:
        file.write(new_content)
    
    print("Successfully added combine_inputs method to ContractContextView")
    return True

if __name__ == "__main__":
    fix_contract_context_view() 