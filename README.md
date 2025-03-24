# xContract: AI-Powered Contract Analysis Platform

<div align="center">
  <img src="https://img.shields.io/badge/Status-Production-green?style=for-the-badge" alt="Status: Production">
  <img src="https://img.shields.io/badge/Python-3.9+-blue?style=for-the-badge&logo=python" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Framework-Django-darkgreen?style=for-the-badge&logo=django" alt="Framework: Django">
  <img src="https://img.shields.io/badge/AI-OpenAI_GPT-purple?style=for-the-badge&logo=openai" alt="AI: OpenAI GPT">
  <img src="https://img.shields.io/badge/License-Apache_2.0-yellow?style=for-the-badge" alt="License: Apache 2.0">
</div>

<div align="center">
  <h3>Intelligent contract analysis and risk assessment powered by AI</h3>
</div>

## 📋 Table of Contents

- [Overview](#-overview)
- [Key Features](#-key-features)
- [Architecture](#-architecture)
- [Project Structure](#-project-structure)
- [Core Components](#-core-components)
- [Installation](#-installation)
- [Configuration](#-configuration)
- [Contract Processing](#-contract-processing)
- [Analytics](#-analytics)
- [Export and Sharing](#-export-and-sharing)
- [Contributing](#-contributing)
- [License](#-license)

## 🔍 Overview

xContract is a sophisticated Django-based web application that leverages AI to analyze, extract, and assess contractual documents. It processes PDF and DOCX files to identify key terms, assess risks, verify compliance, and provide actionable insights for procurement and legal professionals.

The platform combines advanced natural language processing through OpenAI's GPT models with a structured extraction framework to deliver comprehensive contract analysis with minimal human intervention.

## ✨ Key Features

- **📤 Document Upload & Processing**: Support for PDF and DOCX contract files
- **🔍 Intelligent Term Extraction**: Identification of key terms, clauses, and deliverables
- **🚨 Risk Assessment**: Automatic detection and classification of high, medium, and low-risk elements
- **✅ Compliance Verification**: Identification of compliant and non-compliant contract elements
- **📊 Analytics Dashboard**: Comprehensive contract performance and risk distribution metrics
- **📑 Multi-format Export**: Export analysis to DOCX, PDF, CSV, or JSON
- **🔒 Secure Sharing**: Generate time-limited secure links for sharing contract analyses
- **💬 Contract Context**: AI-powered contextual Q&A about contract terms and conditions
- **🔄 Regeneration**: Ability to regenerate analyses based on feedback
- **📱 Responsive Design**: Support for desktop and mobile interfaces

## 🏗 Architecture

The xContract platform follows a modular architecture with several key components:

```mermaid
flowchart TB
    subgraph Frontend["User Interface Layer"]
        UI["Web Interface"]
        Forms["Contract Forms"]
        Dashboard["Analysis Dashboard"]
    end
    
    subgraph Backend["Application Layer"]
        Views["Django Views"]
        Models["Data Models"]
        Controller["Process Controller"]
    end
    
    subgraph Services["Service Layer"]
        AI["OpenAI Integration"]
        FileProcessor["Document Processor"]
        Export["Export Service"]
        Analytics["Analytics Service"]
    end
    
    subgraph Data["Data Layer"]
        DB[(Database)]
        Cache["Redis Cache"]
        Files["File Storage"]
    end
    
    UI <--> Views
    Forms <--> Controller
    Dashboard <--> Analytics
    
    Views <--> Models
    Controller <--> FileProcessor
    Controller <--> AI
    Analytics <--> DB
    
    Models <--> DB
    FileProcessor <--> Files
    AI <--> Cache
    Export <--> Files
```

### Contract Processing Flow

```mermaid
stateDiagram-v2
    [*] --> Upload
    Upload --> Processing
    
    state Processing {
        [*] --> Extraction
        Extraction --> PartnerInfo
        Extraction --> Deliverables
        Extraction --> Clauses
        PartnerInfo --> Summary
        Deliverables --> Summary
        Clauses --> Summary
        Summary --> Analysis
        Analysis --> [*]
    }
    
    Processing --> Review
    Review --> Export
    Export --> [*]
```

## 📂 Project Structure

xContract follows a standard Django project structure with specialized apps for different functionalities:

```
xcontract/
├── config/                # Project configuration
├── rizz/                  # Main project module
│   ├── pages/             # Core contract analysis
│   │   ├── models.py      # Data models for contracts
│   │   ├── views.py       # Contract processing views
│   │   └── urls.py        # URL routing
│   ├── users/             # User management
│   ├── templates/         # HTML templates
│   │   ├── contracts/     # Contract-related templates
│   │   └── pages/         # Page templates
│   └── static/            # Static assets
├── requirements.txt       # Project dependencies
└── manage.py              # Django management script
```

## 🧩 Core Components

### Contract Upload View

The `ContractUploadView` handles the initial file upload process, supporting PDF and DOCX formats with proper validation:

```python
class ContractUploadView(CreateView):
   model = Contract
   template_name = 'contracts/upload.html'
   fields = ['file']
   
   # Methods for file upload handling, preview generation,
   # and initial processing
```

### Contract Extraction View

The `ContractExtractionView` manages the multi-step process of analyzing contracts:

```python
class ContractExtractionView(View):
    """Handles contract extraction, multi-step processing for 
    deliverables, clauses, and summary review."""
    
    # Methods for extracting contract data, processing with AI,
    # and presenting results
```

### Export Services

The `ExportDataView` enables exporting analysis results in multiple formats:

```python
class ExportDataView(View):
    def export_docx(self, data, filename):
        # Generate DOCX export
        
    def export_pdf(self, data, filename):
        # Generate PDF export
        
    def export_csv(self, data, filename):
        # Generate CSV export
        
    def export_json(self, data, filename):
        # Generate JSON export
```

### Analytics Dashboard

The `ContractAnalyticsView` presents comprehensive metrics:

```python
class ContractAnalyticsView(TemplateView):
    template_name = 'contracts/analytics.html'
    
    # Methods for gathering and displaying analytics
```

## 🚀 Installation

### Prerequisites
- Python 3.9+
- PostgreSQL
- Redis (for caching)
- OpenAI API key

### Local Development Setup

1. Clone the repository
```bash
git clone https://github.com/yourusername/xcontract.git
cd xcontract
```

2. Create a virtual environment
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies
```bash
pip install -r requirements.txt
```

4. Set up environment variables
```bash
# Create a .env file with the following variables
DATABASE_URL=postgres://user:password@localhost:5432/xcontract
REDIS_URL=redis://localhost:6379/1
OPENAI_API_KEY=your_openai_api_key
SECRET_KEY=your_secret_key
DEBUG=True
```

5. Initialize the database
```bash
python manage.py migrate
```

6. Create a superuser
```bash
python manage.py createsuperuser
```

7. Run the development server
```bash
python manage.py runserver
```

8. Access the application
```
http://localhost:8000 or http://127.0.0.1:8000
```

### Docker Setup

```bash
# Build and run with Docker Compose
docker-compose up -d

# Create superuser
docker-compose exec web python manage.py createsuperuser
```

## ⚙️ Configuration

### OpenAI API Integration

The application requires proper configuration of the OpenAI API for contract analysis:

```python
# config/settings/base.py
OPENAI_API_KEY = env("OPENAI_API_KEY")

# Initialize the OpenAI client with the API key
client = OpenAI(api_key=OPENAI_API_KEY)
```

### File Upload Settings

File upload limits and formats can be configured:

```python
# config/settings/base.py
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10MB
ALLOWED_FILE_EXTENSIONS = ['.pdf', '.docx']
```

### Export Configuration

Configure export options:

```python
# Export settings
EXPORT_EXPIRY_HOURS = 48  # Links expire after 48 hours
```

## 🔄 Contract Processing

### Multi-Step Analysis Flow

xContract processes contracts in multiple steps:

1. **Upload**: User uploads contract document (PDF or DOCX)
2. **Extraction Step 1**:
   - Extract partner information
   - Identify key deliverables
   - Extract standard clauses
   - Extract advanced clauses

3. **Extraction Step 2**:
   - Generate comprehensive summary
   - Perform risk assessment
   - Verify compliance
   - Categorize terms

4. **Review**: User reviews and can regenerate any section

### AI-Powered Analysis

xContract uses OpenAI's GPT models for intelligent extraction:

```python
def extract_and_assess(self, text, contract_id):
    """Extracts terms, clauses, deliverables and generates initial summary with detailed assessment."""
    
    # Process contract text with OpenAI API
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system", 
                "content": "You are a contract analysis expert."
            },
            {"role": "user", "content": prompt}
        ],
        max_tokens=500,
        temperature=0.3
    )
    
    # Extract and structure the response
    # Store in database
    # Return processed data
```

## 📊 Analytics

xContract provides comprehensive analytics on contract processing:

```python
class ContractAnalyticsView(TemplateView):
    """Handle analytics data display and export."""
    
    def get_context_data(self, **kwargs):
        # Get filter parameters
        time_range = self.request.GET.get('time_range', '7')
        
        # Calculate metrics
        total_contracts = Contract.objects.count()
        completed_contracts = Contract.objects.filter(status='completed').count()
        
        # Risk metrics
        risk_metrics = {
            'HIGH': extracted_data.filter(risk='HIGH').count(),
            'MEDIUM': extracted_data.filter(risk='MEDIUM').count(),
            'LOW': extracted_data.filter(risk='LOW').count()
        }
        
        # Compliance metrics
        compliance_metrics = {
            'COMPLIANT': extracted_data.filter(compliance='COMPLIANT').count(),
            'NON_COMPLIANT': extracted_data.filter(compliance='NON-COMPLIANT').count()
        }
        
        # Return compiled metrics
        # ...
```

## 🔄 Export and Sharing

### Export Options

xContract supports multiple export formats:

```python
def export_docx(self, data, filename):
    """Export data as DOCX with complete formatting."""
    doc = Document()
    # Format and populate document
    # Return as file response
    
def export_pdf(self, data, filename):
    """Export data as PDF with complete formatting."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    # Format and populate document
    # Return as file response
    
def export_csv(self, data, filename):
    """Export data as CSV with all sections."""
    response = HttpResponse(content_type='text/csv')
    writer = csv.writer(response)
    # Format and populate CSV
    # Return as file response
    
def export_json(self, data, filename):
    """Export data as JSON with proper structure and reliable serialization."""
    # Format data as JSON
    # Return as file response
```

### Secure Sharing

xContract allows secure sharing of analysis results:

```python
class ShareExportView(View):
    """Handle secure sharing of contract analysis."""
    
    def post(self, request, contract_id):
        # Generate secure export with expiry date
        # Send email with secure link
        # Return success response
```

## 🤝 Contributing

Contributions are welcome! Please follow these steps:

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/amazing-feature`
3. Make your changes and commit them: `git commit -m 'Add some amazing feature'`
4. Push to the branch: `git push origin feature/amazing-feature`
5. Open a pull request

Please ensure your code follows the project's coding standards and includes appropriate tests.

## 📄 License

This project is licensed under the Apache License 2.0 - see the LICENSE file for details.

---

<div align="center">
  <p>Made with ❤️ by the xContract Team</p>
</div>
