# Contract Processing API Documentation

This document provides a comprehensive overview of the contract processing functionality available in the `rizz.pages.views` module. This documentation is designed to help LLMs properly utilize the available functions, including parameter details, return values, and expected formats.

## Page Views

### `root_page_view(request)`
**Parameters:**
- `request`: HttpRequest object - The request from the user

**Returns:**
- HttpResponse - Rendered page response for the root/homepage

### `dynamic_pages_view(request, template_name)`
**Parameters:**
- `request`: HttpRequest object - The request from the user
- `template_name`: str - The name of the template to render

**Returns:**
- HttpResponse - Rendered dynamic page based on template name

## Contract Upload
### `ContractUploadView`
Handles the uploading of contract files.

#### `get_context_data(**kwargs)`
**Parameters:**
- `**kwargs`: dict - Additional context data

**Returns:**
- dict - Context data for template rendering, including form and other relevant information

#### `post(request, *args, **kwargs)`
**Parameters:**
- `request`: HttpRequest object - The HTTP request containing form data
- `*args`: Additional positional arguments
- `**kwargs`: Additional keyword arguments

**Returns:**
- HttpResponse - Redirect to success page or renders form with errors

#### `handle_upload(request)`
**Parameters:**
- `request`: HttpRequest object - The request containing the uploaded file

**Returns:**
- tuple - (success_status: bool, response_data: dict) with file information or error messages

#### `handle_save_profile(request)`
**Parameters:**
- `request`: HttpRequest object - The request containing profile information

**Returns:**
- tuple - (success_status: bool, profile_data: dict) containing saved profile information

#### `handle_preview(request)`
**Parameters:**
- `request`: HttpRequest object - The request containing the file to preview

**Returns:**
- dict - Preview data including HTML representation of the document

#### `generate_pdf_preview(file_path)`
**Parameters:**
- `file_path`: str - Path to the PDF file

**Returns:**
- str - HTML representation of the PDF preview

#### `generate_docx_preview(file_path)`
**Parameters:**
- `file_path`: str - Path to the DOCX file

**Returns:**
- str - HTML representation of the DOCX preview

**Example Usage:**
```python
# Example for handling file upload in a view
def my_upload_view(request):
    if request.method == 'POST':
        upload_view = ContractUploadView()
        success, data = upload_view.handle_upload(request)
        if success:
            # Handle successful upload
            return redirect('success_page', contract_id=data['contract_id'])
        else:
            # Handle errors
            return render(request, 'upload_form.html', {'errors': data['errors']})
    return render(request, 'upload_form.html')
```

## Success View
### `SuccessView`
Displays success page after contract upload.

#### `get_context_data(**kwargs)`
**Parameters:**
- `**kwargs`: dict - Additional context data

**Returns:**
- dict - Context data including contract information and next steps

## Contract Extraction
### `ContractExtractionView`
Handles multi-step processing for contract extraction, including deliverables, clauses, and summary review.

#### Session and Database Operations

##### `serialize_for_session(obj)`
**Parameters:**
- `obj`: object - The object to serialize (dict, model instance, etc.)

**Returns:**
- dict - JSON-serializable representation of the object

##### `save_partner_info_to_db(contract, partner_info)`
**Parameters:**
- `contract`: Contract - The contract model instance
- `partner_info`: dict - Dictionary containing partner information

**Returns:**
- bool - Success status

##### `save_deliverables_to_db(contract, deliverables)`
**Parameters:**
- `contract`: Contract - The contract model instance
- `deliverables`: list - List of deliverable dictionaries

**Returns:**
- bool - Success status

##### `save_clauses_to_db(contract, standard_clauses, advanced_clauses)`
**Parameters:**
- `contract`: Contract - The contract model instance
- `standard_clauses`: list - List of standard clause dictionaries
- `advanced_clauses`: list - List of advanced clause dictionaries

**Returns:**
- bool - Success status

#### Request Handling

##### `get(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - The ID of the contract to extract

**Returns:**
- HttpResponse - Rendered template with extraction interface

##### `post(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request containing extraction data
- `contract_id`: int - The ID of the contract to extract

**Returns:**
- HttpResponse - Redirect to next step or updated template

#### File Processing

##### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined text from all contract inputs

##### `extract_file_content(file_path)`
**Parameters:**
- `file_path`: str - Path to the file

**Returns:**
- str - Extracted text content from the file

##### `extract_from_pdf(file_path)`
**Parameters:**
- `file_path`: str - Path to the PDF file

**Returns:**
- str - Extracted text content from the PDF

##### `extract_from_docx(file_path)`
**Parameters:**
- `file_path`: str - Path to the DOCX file

**Returns:**
- str - Extracted text content from the DOCX

**Example Usage:**
```python
# Example for extracting content from a contract
def extract_content(contract_id):
    contract = Contract.objects.get(id=contract_id)
    extraction_view = ContractExtractionView()
    text_content = extraction_view.combine_inputs(contract)
    contract_details = extraction_view.extract_contract_details(text_content)
    return contract_details
```

#### Contract Analysis

##### `extract_contract_details(text)`
**Parameters:**
- `text`: str - The contract text to analyze

**Returns:**
- dict - Extracted contract details categorized by sections

##### `parse_contract_details(content)`
**Parameters:**
- `content`: str - The AI response content to parse

**Returns:**
- dict - Structured contract details

##### `organize_terms_by_category(extracted_items)`
**Parameters:**
- `extracted_items`: dict - Dictionary of extracted contract items

**Returns:**
- dict - Items organized by category

##### `extract_partner_info(text)`
**Parameters:**
- `text`: str - The contract text to extract partner info from

**Returns:**
- dict - Partner information including name, contact details, etc.

#### Section Management

##### `handle_section_redo(request, contract)`
**Parameters:**
- `request`: HttpRequest - The HTTP request containing section feedback
- `contract`: Contract - The contract model instance

**Returns:**
- dict - Updated section data

##### `handle_section_save(request, contract)`
**Parameters:**
- `request`: HttpRequest - The HTTP request containing section data
- `contract`: Contract - The contract model instance

**Returns:**
- dict - Result of save operation

##### `get_section_prompt(section_key, text)`
**Parameters:**
- `section_key`: str - The key/identifier for the section
- `text`: str - The contract text

**Returns:**
- str - Prompt for AI to analyze the section

##### `store_section_feedback(contract, section_key, comment, new_content)`
**Parameters:**
- `contract`: Contract - The contract model instance
- `section_key`: str - The key/identifier for the section
- `comment`: str - User feedback comment
- `new_content`: str - Updated content for the section

**Returns:**
- bool - Success status

#### Summary Generation

##### `update_ui_suggestions(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- dict - UI suggestions for improving contract analysis

##### `generate_initial_summary(text)`
**Parameters:**
- `text`: str - The contract text

**Returns:**
- dict - Initial summary of the contract structured by sections

##### `preprocess_text(text)`
**Parameters:**
- `text`: str - Text to preprocess

**Returns:**
- str - Cleaned and normalized text

#### Risk and Compliance

##### `get_risk_analysis(extracted_items)`
**Parameters:**
- `extracted_items`: dict - Dictionary of extracted contract items

**Returns:**
- dict - Risk analysis including risk levels and explanations

##### `get_compliance_status(extracted_items)`
**Parameters:**
- `extracted_items`: dict - Dictionary of extracted contract items

**Returns:**
- dict - Compliance status including compliance levels and explanations

##### `get_relevant_glossary_terms(extracted_items)`
**Parameters:**
- `extracted_items`: dict - Dictionary of extracted contract items

**Returns:**
- list - Relevant glossary terms and definitions

##### `generate_risk_mitigation(item)`
**Parameters:**
- `item`: dict - Contract item to generate risk mitigation for

**Returns:**
- dict - Risk mitigation strategies

##### `generate_compliance_recommendations(item)`
**Parameters:**
- `item`: dict - Contract item to generate compliance recommendations for

**Returns:**
- dict - Compliance recommendations

#### Summary Management

##### `handle_regeneration(request, contract, feedback)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract`: Contract - The contract model instance
- `feedback`: str - User feedback for regeneration

**Returns:**
- dict - Regenerated summary

##### `handle_summary_save(request, contract, new_summary)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract`: Contract - The contract model instance
- `new_summary`: dict - Updated summary data

**Returns:**
- dict - Result of save operation

##### `extract_description(content)`
**Parameters:**
- `content`: str - Content to extract description from

**Returns:**
- str - Extracted description

#### Deliverables Processing

##### `process_deliverables_response(response_text)`
**Parameters:**
- `response_text`: str - AI response text for deliverables

**Returns:**
- list - Processed deliverables structured as dictionaries

**Format:**
```json
[
    {
        "title": "Deliverable Title",
        "description": "Detailed description of deliverable",
        "due_date": "YYYY-MM-DD",
        "status": "pending",
        "priority": "high"
    },
    ...
]
```

##### `generate_recommended_deliverables(text)`
**Parameters:**
- `text`: str - Contract text

**Returns:**
- list - Recommended deliverables based on contract text

##### `extract_key_deliverables(text)`
**Parameters:**
- `text`: str - Contract text

**Returns:**
- list - Key deliverables extracted from text

##### `extract_deliverables(text, contract_id)`
**Parameters:**
- `text`: str - Contract text
- `contract_id`: int - Contract ID

**Returns:**
- list - Extracted deliverables with metadata

##### `save_deliverables(contract, summary)`
**Parameters:**
- `contract`: Contract - The contract model instance
- `summary`: dict - Summary containing deliverables

**Returns:**
- bool - Success status

#### Clause Processing

##### `extract_clauses(text, contract_id)`
**Parameters:**
- `text`: str - Contract text
- `contract_id`: int - Contract ID

**Returns:**
- tuple - (standard_clauses: list, advanced_clauses: list)

##### `process_standard_clauses(content)`
**Parameters:**
- `content`: str - AI response content

**Returns:**
- list - Processed standard clauses

**Format:**
```json
[
    {
        "type": "Payment",
        "content": "Payment clause text",
        "risk_level": "medium",
        "compliance_status": "compliant"
    },
    ...
]
```

##### `process_advanced_clauses(content)`
**Parameters:**
- `content`: str - AI response content

**Returns:**
- list - Processed advanced clauses with additional metadata

##### `generate_clause_data(text)`
**Parameters:**
- `text`: str - Contract text

**Returns:**
- dict - Clause data structured by type

##### `parse_clause_content(content)`
**Parameters:**
- `content`: str - Clause content to parse

**Returns:**
- dict - Parsed clause data

##### `process_clauses_response(response_text)`
**Parameters:**
- `response_text`: str - AI response text for clauses

**Returns:**
- tuple - (standard_clauses: list, advanced_clauses: list)

##### `is_similar_payment_term(content1, content2)`
**Parameters:**
- `content1`: str - First content to compare
- `content2`: str - Second content to compare

**Returns:**
- bool - True if similar, False otherwise

##### `parse_list(text)`
**Parameters:**
- `text`: str - Text containing list items

**Returns:**
- list - Extracted list items

##### `validate_and_clean_content(content, max_length=5000)`
**Parameters:**
- `content`: str - Content to validate and clean
- `max_length`: int - Maximum allowed length (default: 5000)

**Returns:**
- str - Validated and cleaned content

##### `extract_standard_clauses(text)`
**Parameters:**
- `text`: str - Contract text

**Returns:**
- list - Standard clauses extracted from text

##### `extract_advanced_clauses(text)`
**Parameters:**
- `text`: str - Contract text

**Returns:**
- list - Advanced clauses extracted from text

##### `limit_text_length(text, max_words=100)`
**Parameters:**
- `text`: str - Text to limit
- `max_words`: int - Maximum number of words (default: 100)

**Returns:**
- str - Limited text

**Example Usage:**
```python
# Example for extracting and processing clauses
def process_contract_clauses(contract_id):
    contract = Contract.objects.get(id=contract_id)
    extraction_view = ContractExtractionView()
    text_content = extraction_view.combine_inputs(contract)
    standard_clauses, advanced_clauses = extraction_view.extract_clauses(text_content, contract_id)
    extraction_view.save_clauses_to_db(contract, standard_clauses, advanced_clauses)
    return standard_clauses, advanced_clauses
```

#### Explanation Generation

##### `generate_missing_clause_explanation(clause_type, text)`
**Parameters:**
- `clause_type`: str - Type of missing clause
- `text`: str - Contract text

**Returns:**
- str - Explanation for missing clause

##### `analyze_implications(clause_type, text, max_words=50)`
**Parameters:**
- `clause_type`: str - Clause type to analyze
- `text`: str - Clause text
- `max_words`: int - Maximum words in response (default: 50)

**Returns:**
- str - Implication analysis

#### Risk Extraction

##### `extract_risks(text, max_entries=1)`
**Parameters:**
- `text`: str - Text to extract risks from
- `max_entries`: int - Maximum number of risks to extract (default: 1)

**Returns:**
- list - Extracted risks

##### `extract_opportunities(text, max_entries=1)`
**Parameters:**
- `text`: str - Text to extract opportunities from
- `max_entries`: int - Maximum number of opportunities to extract (default: 1)

**Returns:**
- list - Extracted opportunities

##### `extract_recommendations(text, max_entries=1)`
**Parameters:**
- `text`: str - Text to extract recommendations from
- `max_entries`: int - Maximum number of recommendations to extract (default: 1)

**Returns:**
- list - Extracted recommendations

##### `extract_risk_level(content)`
**Parameters:**
- `content`: str - Content to extract risk level from

**Returns:**
- str - Extracted risk level (low, medium, high)

##### `extract_compliance_status(content)`
**Parameters:**
- `content`: str - Content to extract compliance status from

**Returns:**
- str - Extracted compliance status (compliant, non-compliant, etc.)

##### `extract_risk_justification(content)`
**Parameters:**
- `content`: str - Content to extract risk justification from

**Returns:**
- str - Extracted risk justification

##### `extract_compliance_justification(content)`
**Parameters:**
- `content`: str - Content to extract compliance justification from

**Returns:**
- str - Extracted compliance justification

##### `structure_extraction(raw_extraction)`
**Parameters:**
- `raw_extraction`: str - Raw extraction text from AI

**Returns:**
- dict - Structured extraction

##### `normalize_risk_level(risk_text)`
**Parameters:**
- `risk_text`: str - Risk level text to normalize

**Returns:**
- str - Normalized risk level (low, medium, high)

##### `normalize_compliance_status(compliance_text)`
**Parameters:**
- `compliance_text`: str - Compliance status text to normalize

**Returns:**
- str - Normalized compliance status

#### Term Analysis

##### `identify_term_type(text)`
**Parameters:**
- `text`: str - Text to identify term type

**Returns:**
- str - Identified term type

##### `identify_key_terms(text)`
**Parameters:**
- `text`: str - Text to identify key terms

**Returns:**
- list - Identified key terms

##### `get_term_definition(term)`
**Parameters:**
- `term`: str - Term to get definition for

**Returns:**
- str - Definition of the term

##### `store_feedback_for_learning(contract, feedback, new_summary)`
**Parameters:**
- `contract`: Contract - The contract model instance
- `feedback`: str - User feedback
- `new_summary`: dict - Updated summary

**Returns:**
- bool - Success status

##### `assess_risk_level(content)`
**Parameters:**
- `content`: str - Content to assess risk level

**Returns:**
- str - Assessed risk level with justification

##### `assess_compliance_status(content)`
**Parameters:**
- `content`: str - Content to assess compliance status

**Returns:**
- str - Assessed compliance status with justification

##### `format_contract_summary(raw_summary)`
**Parameters:**
- `raw_summary`: dict - Raw summary to format

**Returns:**
- dict - Formatted contract summary

#### Term Management

##### `handle_term_redo(request, contract)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract`: Contract - The contract model instance

**Returns:**
- dict - Result of term redo operation

##### `handle_redo_all_terms(request, contract)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract`: Contract - The contract model instance

**Returns:**
- dict - Result of redoing all terms

##### `get_term_extraction_prompt(term, category, comment, text)`
**Parameters:**
- `term`: str - Term to extract
- `category`: str - Category of the term
- `comment`: str - User comment/feedback
- `text`: str - Contract text

**Returns:**
- str - Prompt for term extraction

##### `process_term_response(response_text)`
**Parameters:**
- `response_text`: str - AI response text for term extraction

**Returns:**
- dict - Processed term data

##### `store_term_feedback(term, comment, new_data)`
**Parameters:**
- `term`: str - Term receiving feedback
- `comment`: str - User comment/feedback
- `new_data`: dict - Updated term data

**Returns:**
- bool - Success status

##### `clean_text(text)`
**Parameters:**
- `text`: str - Text to clean

**Returns:**
- str - Cleaned text

## Data Export
### `ExportDataView`
Handles exporting contract data in various formats.

#### `get(request, contract_id, export_format)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of the contract to export
- `export_format`: str - Format to export to (pdf, docx, json, csv)

**Returns:**
- HttpResponse - File download response with appropriate content type

#### `gather_all_contract_data(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- dict - All contract data organized for export

**Format:**
```json
{
    "contract_info": {
        "id": 123,
        "title": "Contract Title",
        "...": "..."
    },
    "partner_info": {
        "name": "Partner Name",
        "...": "..."
    },
    "deliverables": [...],
    "clauses": {
        "standard": [...],
        "advanced": [...]
    },
    "summary": {
        "...": "..."
    }
}
```

#### `get_formatted_section(summary, section_key)`
**Parameters:**
- `summary`: dict - Contract summary
- `section_key`: str - Section key to format

**Returns:**
- str - Formatted section content

#### Export Methods

##### `export_docx(data, filename)`
**Parameters:**
- `data`: dict - Contract data to export
- `filename`: str - Output filename

**Returns:**
- BytesIO - DOCX file content

##### `export_json(data, filename)`
**Parameters:**
- `data`: dict - Contract data to export
- `filename`: str - Output filename

**Returns:**
- BytesIO - JSON file content

##### `export_csv(data, filename)`
**Parameters:**
- `data`: dict - Contract data to export
- `filename`: str - Output filename

**Returns:**
- BytesIO - CSV file content

##### `export_pdf(data, filename)`
**Parameters:**
- `data`: dict - Contract data to export
- `filename`: str - Output filename

**Returns:**
- BytesIO - PDF file content

**Example Usage:**
```python
# Example for exporting contract data
def export_contract(contract_id, format='pdf'):
    export_view = ExportDataView()
    response = export_view.get(
        HttpRequest(),
        contract_id=contract_id,
        export_format=format
    )
    return response
```

#### Helper Methods

##### `clean_text(text)`
**Parameters:**
- `text`: str - Text to clean

**Returns:**
- str - Cleaned text

##### `serialize_date(date_value)`
**Parameters:**
- `date_value`: date/datetime/str - Date value to serialize

**Returns:**
- str - Serialized date in ISO format

##### `serialize_value(value)`
**Parameters:**
- `value`: any - Value to serialize

**Returns:**
- serialized value (str, int, etc.)

##### `format_summary_section(section)`
**Parameters:**
- `section`: dict - Summary section to format

**Returns:**
- str - Formatted summary section

##### `format_key_deliverables(deliverables)`
**Parameters:**
- `deliverables`: list - Deliverables to format

**Returns:**
- str - Formatted deliverables

##### `format_date(date_value)`
**Parameters:**
- `date_value`: date/datetime/str - Date to format

**Returns:**
- str - Formatted date as string

##### `json_serializer(obj)`
**Parameters:**
- `obj`: any - Object to serialize to JSON

**Returns:**
- JSON-serializable representation of the object

## Sharing
### `ShareExportView`
Handles sharing of exported contracts.

#### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined contract inputs

#### `extract_file_content(file_path)`
**Parameters:**
- `file_path`: str - Path to file

**Returns:**
- str - Extracted file content

#### `extract_from_pdf(file_path)`
**Parameters:**
- `file_path`: str - Path to PDF file

**Returns:**
- str - Extracted PDF content

#### `extract_from_docx(file_path)`
**Parameters:**
- `file_path`: str - Path to DOCX file

**Returns:**
- str - Extracted DOCX content

#### `post(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request with share details
- `contract_id`: int - ID of contract to share

**Returns:**
- HttpResponse - Response after share operation

#### `send_share_email(request, export_doc, recipient_email)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `export_doc`: ExportDocument - Export document to share
- `recipient_email`: str - Email of recipient

**Returns:**
- bool - Success status

### `DownloadExportView`
Handles downloading of exported contracts.

#### `get_content_type(format)`
**Parameters:**
- `format`: str - File format

**Returns:**
- str - Content type for the format

#### `get(request, pk, token)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `pk`: int - Primary key of export document
- `token`: str - Security token

**Returns:**
- HttpResponse - File download response

### `ExportCleanupView`
Handles cleanup of expired exports.

#### `cleanup_expired_exports()`
**Parameters:** None

**Returns:**
- int - Number of exports cleaned up

#### `get(request)`
**Parameters:**
- `request`: HttpRequest - The HTTP request

**Returns:**
- HttpResponse - Status response

#### `post(request)`
**Parameters:**
- `request`: HttpRequest - The HTTP request

**Returns:**
- HttpResponse - Status response

#### `get_expiring_soon_exports(hours_threshold=24)`
**Parameters:**
- `hours_threshold`: int - Hours threshold for expiration (default: 24)

**Returns:**
- QuerySet - Exports expiring soon

#### `notify_expiring_exports()`
**Parameters:** None

**Returns:**
- int - Number of notifications sent

## Context and Analysis
### `ContractContextView`
Provides context for contracts.

#### `get(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract

**Returns:**
- HttpResponse - Contract context response

#### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined contract inputs

#### `extract_file_content(file_path)`
**Parameters:**
- `file_path`: str - Path to file

**Returns:**
- str - Extracted file content

#### `extract_from_pdf(file_path)`
**Parameters:**
- `file_path`: str - Path to PDF file

**Returns:**
- str - Extracted PDF content

#### `extract_from_docx(file_path)`
**Parameters:**
- `file_path`: str - Path to DOCX file

**Returns:**
- str - Extracted DOCX content

#### `post(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract

**Returns:**
- HttpResponse - Response after context operation

#### `clean_text(text)`
**Parameters:**
- `text`: str - Text to clean

**Returns:**
- str - Cleaned text

### `ContractRethinkView`
Handles rethinking of contracts.

#### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined contract inputs

#### `extract_file_content(file_path)`
**Parameters:**
- `file_path`: str - Path to file

**Returns:**
- str - Extracted file content

#### `extract_from_pdf(file_path)`
**Parameters:**
- `file_path`: str - Path to PDF file

**Returns:**
- str - Extracted PDF content

#### `extract_from_docx(file_path)`
**Parameters:**
- `file_path`: str - Path to DOCX file

**Returns:**
- str - Extracted DOCX content

#### `post(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract

**Returns:**
- HttpResponse - Response after rethink operation

#### `clean_text(text)`
**Parameters:**
- `text`: str - Text to clean

**Returns:**
- str - Cleaned text

### `ContractRatingView`
Handles rating of contracts.

#### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined contract inputs

#### `extract_file_content(file_path)`
**Parameters:**
- `file_path`: str - Path to file

**Returns:**
- str - Extracted file content

#### `extract_from_pdf(file_path)`
**Parameters:**
- `file_path`: str - Path to PDF file

**Returns:**
- str - Extracted PDF content

#### `extract_from_docx(file_path)`
**Parameters:**
- `file_path`: str - Path to DOCX file

**Returns:**
- str - Extracted DOCX content

#### `post(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract

**Returns:**
- HttpResponse - Response after rating operation

## Regeneration and Editing
### `RegenerateView`
Handles regeneration of contract analysis.

#### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined contract inputs

#### `extract_file_content(file_path)`
**Parameters:**
- `file_path`: str - Path to file

**Returns:**
- str - Extracted file content

#### `extract_from_pdf(file_path)`
**Parameters:**
- `file_path`: str - Path to PDF file

**Returns:**
- str - Extracted PDF content

#### `extract_from_docx(file_path)`
**Parameters:**
- `file_path`: str - Path to DOCX file

**Returns:**
- str - Extracted DOCX content

#### `post(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract

**Returns:**
- HttpResponse - Response after regeneration operation

#### `handle_regenerate_all(request, contract)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract`: Contract - The contract model instance

**Returns:**
- dict - Result of regenerating all sections

### `SectionEditView`
Handles editing of sections.

#### `post(request, contract_id, section_key)`
**Parameters:**
- `request`: HttpRequest - The HTTP request containing edit data
- `contract_id`: int - ID of contract
- `section_key`: str - Key of section to edit

**Returns:**
- HttpResponse - Response after edit operation

### `SectionRedoView`
Handles redoing sections.

#### `dispatch(*args, **kwargs)`
**Parameters:**
- `*args`: Additional positional arguments
- `**kwargs`: Additional keyword arguments

**Returns:**
- HttpResponse - Dispatched response

#### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined contract inputs

#### `post(request, contract_id, section_key)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract
- `section_key`: str - Key of section to redo

**Returns:**
- HttpResponse - Response after redo operation

### `TermEditView`
Handles editing of terms.

#### `post(request, contract_id, term_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request containing edit data
- `contract_id`: int - ID of contract
- `term_id`: int - ID of term to edit

**Returns:**
- HttpResponse - Response after edit operation

### `CategoryRedoView`
Handles redoing categories.

#### `post(request, contract_id, category)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract
- `category`: str - Category to redo

**Returns:**
- HttpResponse - Response after category redo

#### `combine_inputs(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- str - Combined contract inputs

#### `extract_file_content(file_path)`
**Parameters:**
- `file_path`: str - Path to file

**Returns:**
- str - Extracted file content

#### `extract_from_pdf(file_path)`
**Parameters:**
- `file_path`: str - Path to PDF file

**Returns:**
- str - Extracted PDF content

#### `extract_from_docx(file_path)`
**Parameters:**
- `file_path`: str - Path to DOCX file

**Returns:**
- str - Extracted DOCX content

## Analytics
### `ContractAnalyticsView`
Provides analytics for contracts.

#### `get_context_data(**kwargs)`
**Parameters:**
- `**kwargs`: dict - Additional context data

**Returns:**
- dict - Context data including analytics

#### `get_error_context()`
**Parameters:** None

**Returns:**
- dict - Error context for templates

#### `post(request, *args, **kwargs)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `*args`: Additional positional arguments
- `**kwargs`: Additional keyword arguments

**Returns:**
- HttpResponse - Response after analytics operation

#### `get(request, *args, **kwargs)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `*args`: Additional positional arguments
- `**kwargs`: Additional keyword arguments

**Returns:**
- HttpResponse - Response with analytics view

#### `export_analytics(export_format)`
**Parameters:**
- `export_format`: str - Format to export analytics (pdf, csv, etc.)

**Returns:**
- HttpResponse - File download response

### `ContractStatisticsView`
Provides statistics for contracts.

#### `get_file_statistics(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- dict - File statistics

#### `get_ai_model_statistics(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- dict - AI model statistics

#### `get_extraction_statistics(contract)`
**Parameters:**
- `contract`: Contract - The contract model instance

**Returns:**
- dict - Extraction statistics

#### `get(request, contract_id)`
**Parameters:**
- `request`: HttpRequest - The HTTP request
- `contract_id`: int - ID of contract

**Returns:**
- JsonResponse - JSON response with statistics 