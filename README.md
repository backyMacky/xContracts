# 📄 Rizz: AI Contract Analysis Platform

[![Built with Cookiecutter Django](https://img.shields.io/badge/built%20with-Cookiecutter%20Django-ff69b4.svg?logo=cookiecutter)](https://github.com/cookiecutter/cookiecutter-django/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)

Rizz is an AI-powered Django web application for intelligent contract management and risk assessment.

## ✨ Key Features

- 📤 Contract Upload & Analysis (PDF/DOCX)
- 🚨 Automated Risk Assessment
- ✅ Compliance Verification
- 🔍 Intelligent Term Extraction
- 📊 Comprehensive Analytics
- 🔒 Secure Document Sharing

## 🏗️ System Architecture

```mermaid
flowchart TB
    Frontend[User Interface] --> Backend[Django Backend]
    Backend <--> AI[OpenAI API]
    Backend <--> Database[(PostgreSQL)]
    Backend <--> Async[Celery/Redis]
```

## 🔄 Contract Processing Workflow

```mermaid
stateDiagram-v2
    [*] --> Upload
    Upload --> Parsing
    Parsing --> AIAnalysis
    AIAnalysis --> RiskAssessment
    AIAnalysis --> ComplianceCheck
    RiskAssessment --> Report
    ComplianceCheck --> Report
    Report --> [*]
```

## 🚀 Quick Start

### Prerequisites
- Python 3.9+
- PostgreSQL
- Redis
- Docker (optional)

### Installation

#### Local Setup
```bash
git clone https://github.com/your-org/rizz.git
cd rizz
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

#### Docker Setup
```bash
# Build the docker image
docker-compose build

# Run the application
docker-compose up

# Create superuser
docker-compose exec web python manage.py createsuperuser

# Access the application
# http://localhost:8000 or http://127.0.0.1:8000
```

## 👥 User Management

### Creating Users
- **Normal User**: Sign up through the web interface
- **Superuser**: 
  ```bash
  python manage.py createsuperuser
  ```

## 🔍 Development Commands

### Type Checking
```bash
mypy rizz
```

### Running Tests
```bash
# Run tests
pytest

# Check test coverage
coverage run -m pytest
coverage html
```

## 📊 Data Model Overview

- **Users**: Manage access and permissions
- **Contracts**: Store uploaded documents
- **ExtractedData**: AI-processed contract insights
- **ContractAnalytics**: Performance and risk tracking

## 🔒 Security Highlights

- Data anonymization
- Secure sharing links
- GDPR-compliant processing
- Role-based access control

## 📦 Project Structure
```
rizz/
├── config/       # Project configuration
├── rizz/
│   ├── pages/    # Contract processing
│   ├── users/    # User management
│   └── metadata/ # Metadata extraction
```

## 🚢 Deployment

### Heroku
See [Cookiecutter Django Heroku Documentation](http://cookiecutter-django.readthedocs.io/en/latest/deployment-on-heroku.html)

## 📜 License

Apache Software License 2.0 - see LICENSE file for details.

## 🤝 Contributing

Contributions welcome! Submit pull requests or open issues.

## 🛠 Customization

### Bootstrap Customization
- Customize Bootstrap variables in `static/sass/custom_bootstrap_vars`
- Bootstrap v5 installed via npm
- JavaScript dependencies concatenated in `static/js/vendors.js`
