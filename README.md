# RIZZ

<div align="center">
  <img src="https://img.shields.io/badge/Status-Production_Ready-blue?style=for-the-badge" alt="Status: Production Ready">
  <img src="https://img.shields.io/badge/Python-3.9+-blue?style=for-the-badge&logo=python" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Framework-Django-green?style=for-the-badge&logo=django" alt="Framework: Django">
  <img src="https://img.shields.io/badge/License-Apache_2.0-yellow?style=for-the-badge" alt="License: Apache 2.0">
  <img src="https://img.shields.io/badge/Built_with-Cookiecutter_Django-ff69b4?style=for-the-badge&logo=cookiecutter" alt="Built with: Cookiecutter Django">
  <a href="https://github.com/astral-sh/ruff">
    <img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&style=for-the-badge" alt="Ruff">
  </a>
</div>

<div align="center">
  <h3>A modern web application built with Django, Celery, Redis and PostgreSQL</h3>
</div>

## 📋 Table of Contents

- [Overview](#-overview)
- [Features](#-features)
- [Architecture](#-architecture)
  - [System Architecture](#system-architecture)
  - [Data Flow](#data-flow)
  - [Application Components](#application-components)
- [API and Integration](#-api-and-integration)
  - [REST API Endpoints](#rest-api-endpoints)
  - [WebSocket API](#websocket-api)
  - [Celery Tasks](#celery-tasks)
- [Data Models](#-data-models)
- [Development Setup](#-development-setup)
- [Docker Commands](#-docker-commands)
- [Basic Django Commands](#-basic-django-commands)
- [Testing](#-testing)
- [Deployment](#-deployment)
- [Bootstrap Customization](#-bootstrap-customization)
- [License](#-license)

## 🔍 Overview

RIZZ is a web application built with Django, using the Cookiecutter Django template as a foundation. It features a modern tech stack including PostgreSQL for database, Redis for caching, Celery for task processing, and Daphne for ASGI support. The application follows modern development practices including:

- **Type Safety**: Comprehensive type hints and MyPy integration
- **Security Best Practices**: CSRF protection, XSS prevention, and secure headers
- **Performance Optimization**: Caching strategies and database query optimization
- **Modern Frontend**: Bootstrap 5 with responsive design and progressive enhancement
- **CI/CD Integration**: Ready for GitHub Actions or similar CI/CD platforms
- **Containerization**: Docker-based development and deployment
- **Monitoring**: Built-in metrics and health checks
- **Documentation**: Comprehensive API documentation and inline code comments

## ✨ Features

- **User Authentication** - Complete user registration and authentication system
- **Async Task Processing** - Background task processing with Celery and Redis
- **WebSocket Support** - Real-time communication using Django Channels and Daphne
- **Customizable Bootstrap UI** - Easily customizable Bootstrap 5 interface
- **Type Checking** - MyPy integration for Python type checking
- **Docker-based Deployment** - Complete Docker configuration for easy deployment
- **Admin Interface** - Powerful Django admin interface for content management
- **Test Coverage** - Comprehensive test suite with coverage reporting
- **Metadata Extraction** - Intelligent document analysis and metadata extraction
- **Analytics Dashboard** - Real-time metrics and performance monitoring
- **Risk Analysis** - Document risk identification and categorization
- **API Documentation** - Swagger/OpenAPI documentation for REST endpoints
- **Health Checks** - Built-in health monitoring endpoints
- **Rate Limiting** - API rate limiting for security and performance
- **CORS Support** - Cross-Origin Resource Sharing configuration
- **Error Tracking** - Integration with error tracking services
- **Logging** - Structured logging with different severity levels
- **Cache Management** - Redis-based caching with cache invalidation
- **Background Jobs** - Asynchronous task processing with retry mechanisms

## 🏗 Architecture

### System Architecture

The system uses a modern architecture with multiple services:

```mermaid
graph TB
    subgraph Services
        Web["Django Web Server"]
        Daphne["Daphne ASGI Server"]
        Celery["Celery Worker"]
        CeleryBeat["Celery Beat"]
    end
    
    subgraph Infrastructure
        Postgres["PostgreSQL Database"]
        Redis["Redis Cache/Queue"]
    end
    
    Web --> Postgres
    Web --> Redis
    Daphne --> Redis
    Celery --> Postgres
    Celery --> Redis
    CeleryBeat --> Redis
    CeleryBeat --> Celery
    
    User(User) --> Web
    User --> Daphne
```

### Data Flow

The following diagram illustrates the data flow within the application:

```mermaid
sequenceDiagram
    participant User
    participant Web as Django Web Server
    participant WS as WebSocket (Daphne)
    participant Queue as Redis Queue
    participant Worker as Celery Worker
    participant DB as PostgreSQL
    
    User->>Web: Upload Document
    Web->>DB: Store Document Metadata
    Web->>Queue: Enqueue Processing Task
    Web->>User: Return Upload Confirmation
    
    Worker->>Queue: Pull Task
    Worker->>DB: Fetch Document
    Worker->>Worker: Process Document
    Worker->>DB: Update Document Metadata
    
    User->>WS: Connect for Real-time Updates
    Worker->>WS: Send Processing Updates
    WS->>User: Deliver Real-time Updates
    
    User->>Web: View Document Analytics
    Web->>DB: Fetch Analytics Data
    Web->>User: Display Dashboard
```

### Application Components

The application is organized into several Django apps and components:

```mermaid
flowchart TB
    subgraph Django ["Django Project"]
        direction TB
        
        subgraph Core ["Core Components"]
            Settings[Settings]
            URLs[URL Configuration]
            ASGI[ASGI Configuration]
            WSGI[WSGI Configuration]
        end
        
        subgraph Apps ["Django Apps"]
            Users[Users App]
            Pages[Pages App]
            Metadata[Metadata App]
        end
        
        subgraph Services ["Services"]
            Celery[Celery Tasks]
            WebSockets[WebSocket Consumers]
            StaticFiles[Static File Handling]
        end
        
        Core --> Apps
        Core --> Services
    end
    
    subgraph Frontend ["Frontend"]
        Templates[Django Templates]
        CSS[CSS/SASS]
        JS[JavaScript]
        Bootstrap[Bootstrap 5]
    end
    
    Django <--> Frontend
```

## 🔌 API and Integration

### REST API Endpoints

The application provides the following REST API endpoints:

| Endpoint | Description | Methods |
|----------|-------------|---------|
| `/metadata/dashboard/` | Displays metadata dashboard | GET |
| `/metadata/contract_results/` | View contract processing results | GET, POST |
| `/metadata/delete_contract/<uuid:contract_id>/` | Delete a specific contract | DELETE |
| `/metadata/analytics_dashboard/` | View analytics dashboard | GET |
| `/metadata/monitoring/task-queue/` | View task queue status | GET |
| `/metadata/monitoring/metrics/queue/` | Get queue metrics | GET |
| `/users/` | User management | GET, POST |
| `/pages/` | Content pages | GET |

### WebSocket API

The application provides real-time communication through WebSocket endpoints:

| WebSocket Endpoint | Description |
|----------|-------------|
| `ws/users/<user_id>/` | User-specific updates |
| `ws/pages/<page_id>/` | Page-specific updates |
| `ws/metadata/` | General metadata updates |
| `ws/metadata/<contract_id>/` | Contract-specific updates |
| `ws/metadata/default/` | Default metadata channel |

Example WebSocket usage:

```javascript
// Connect to WebSocket
const contractId = "your-contract-id";
const socket = new WebSocket(`ws://localhost:8000/ws/metadata/${contractId}/`);

// Handle connection open
socket.onopen = function(e) {
  console.log("WebSocket connection established");
};

// Listen for messages
socket.onmessage = function(event) {
  const data = JSON.parse(event.data);
  console.log("Message received:", data);
};

// Send a message
socket.send(JSON.stringify({
  type: "request_update",
  message: "Request contract status"
}));

// Handle connection close
socket.onclose = function(event) {
  console.log("WebSocket connection closed");
};
```

### Celery Tasks

The application uses Celery for asynchronous task processing:

| Task | Description | Schedule |
|------|-------------|----------|
| `cleanup_expired_exports` | Remove expired document exports | Every hour |
| `notify_expiring_exports` | Send notifications for soon-to-expire exports | Every 6 hours |

Celery worker processes are configured with task routing:

```python
app.conf.task_routes = {
    'rizz.pages.tasks.cleanup_expired_exports': {'queue': 'housekeeping'},
    'rizz.pages.tasks.notify_expiring_exports': {'queue': 'notifications'},
}
```

## 📊 Data Models

The application uses the following key data models:

### Document Model

Stores document metadata and processing state:

```mermaid
classDiagram
    class Document {
        +UUIDField id
        +FileField file
        +CharField status
        +CharField document_title
        +CharField document_type
        +TextField summary
        +ArrayField keywords
        +ArrayField parties
        +DateField start_date
        +DateField end_date
        +DateTimeField created_at
        +DateTimeField updated_at
        +TextField raw_text
        +JSONField raw_metadata
        +clean()
    }
```

### Analytics Models

```mermaid
classDiagram
    class AnalyticsMetric {
        +CharField metric_type
        +FloatField value
        +DateTimeField timestamp
        +JSONField metadata
    }
    
    class RiskIndicator {
        +CharField risk_type
        +CharField level
        +TextField description
        +ForeignKey document
        +DateTimeField detected_at
        +DateTimeField resolved_at
        +TextField resolution_notes
        +JSONField metadata
        +is_resolved()
    }
    
    class TaskQueueItem {
        +CharField task_id
        +CharField task_type
        +CharField status
        +IntegerField priority
        +DateTimeField created_at
        +DateTimeField started_at
        +DateTimeField completed_at
        +TextField error_message
        +IntegerField retry_count
        +JSONField metadata
    }
    
    Document "1" -- "many" RiskIndicator
```

## 🚀 Development Setup

### Prerequisites

- Docker and Docker Compose
- Python 3.9+
- Node.js and npm (for frontend assets)
- Git for version control
- Make (optional, for using Makefile commands)

### Environment Variables

Create a `.env` file with the following variables:

```bash
# Django
DJANGO_SETTINGS_MODULE=config.settings.local
DJANGO_SECRET_KEY=your-secret-key
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1

# Database
POSTGRES_DB=rizz
POSTGRES_USER=rizz
POSTGRES_PASSWORD=your-password
POSTGRES_HOST=postgres
POSTGRES_PORT=5432

# Redis
REDIS_URL=redis://redis:6379/0

# Celery
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/0

# Email
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
DEFAULT_FROM_EMAIL=webmaster@localhost

# Security
DJANGO_SECURE_SSL_REDIRECT=False
SESSION_COOKIE_SECURE=False
CSRF_COOKIE_SECURE=False
```

### Setup with Docker (Recommended)

1. Clone the repository
2. Configure environment variables in `.env` file
3. Build and run the Docker containers:

```bash
# Build and start all services
docker-compose up --build

# Access the application
# http://localhost:8000 or http://127.0.0.1:8000
```

### Local Setup (Alternative)

1. Create and activate a virtual environment:

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Set up database and run migrations:

```bash
python manage.py migrate
```

4. Create a superuser:

```bash
python manage.py createsuperuser
```

5. Run the development server:

```bash
python manage.py runserver
```

## 🐳 Docker Commands

Here's a quick reference for common Docker operations:

```bash
# Build the docker image
docker-compose build

# Build without cache
docker-compose build --no-cache

# Run the application
docker-compose up

# Run in detached mode
docker-compose up -d

# Check the running containers
docker ps -a

# Stop all containers
docker stop $(docker ps -q)

# Run Django commands
docker-compose exec web python manage.py [command]

# Run the development server
docker-compose exec web python manage.py runserver 0.0.0.0:8000

# Make migrations
docker-compose exec web python manage.py makemigrations

# Apply migrations
docker-compose exec web python manage.py migrate

# Create superuser
docker-compose exec web python manage.py createsuperuser

# Verify database connectivity
docker-compose exec web ping postgres

# Build and run
docker-compose up --build
```

## 🔧 Basic Django Commands

### Setting Up Users

- To create a **normal user account**, go to Sign Up and fill out the form. You'll see a "Verify Your E-mail Address" page. Check your console for a simulated email verification message. Copy the link into your browser to verify the email.

- To create a **superuser account**:

```bash
python manage.py createsuperuser
```

For convenience, you can keep your normal user logged in on Chrome and your superuser logged in on Firefox (or similar), so that you can see how the site behaves for both kinds of users.

### Type Checks

Running type checks with mypy:

```bash
mypy rizz
```

## 🧪 Testing

### Running Tests with Pytest

```bash
# Run all tests
pytest

# Run specific test file
pytest tests/test_views.py

# Run tests with coverage
pytest --cov=rizz

# Run tests in parallel
pytest -n auto

# Run tests with specific marker
pytest -m "not integration"
```

### Test Coverage

To run tests, check test coverage, and generate an HTML coverage report:

```bash
# Generate coverage report
coverage run -m pytest
coverage html
open htmlcov/index.html

# Check coverage threshold
coverage report --fail-under=80
```

### Linting and Code Quality

```bash
# Run Ruff linter
ruff check .

# Run type checking
mypy rizz

# Run security checks
bandit -r rizz

# Run all checks
make check
```

## 🌐 Deployment

### Production Checklist

Before deploying to production, ensure:

1. **Security Settings**:
   - Set `DEBUG=False`
   - Configure proper `ALLOWED_HOSTS`
   - Set secure cookie settings
   - Configure SSL/TLS
   - Set proper CORS settings

2. **Performance Settings**:
   - Configure caching
   - Set up static file serving
   - Configure database connection pooling
   - Set up Celery workers

3. **Monitoring**:
   - Set up error tracking
   - Configure logging
   - Set up health checks
   - Configure metrics collection

4. **Backup Strategy**:
   - Database backups
   - Media file backups
   - Configuration backups

### Deployment Options

1. **Docker Deployment**:
   ```bash
   # Build production images
   docker-compose -f docker-compose.prod.yml build

   # Run production stack
   docker-compose -f docker-compose.prod.yml up -d
   ```

2. **Platform as a Service**:
   - Heroku
   - DigitalOcean App Platform
   - Railway
   - Render

3. **Infrastructure as Code**:
   - Terraform
   - Ansible
   - Kubernetes

## 🎨 Bootstrap Customization

The generated CSS is set up with automatic Bootstrap recompilation with variables of your choice. Bootstrap v5 is installed using npm and customized by tweaking your variables in `static/sass/custom_bootstrap_vars`.

You can find a list of available variables [in the bootstrap source](https://github.com/twbs/bootstrap/blob/v5.1.3/scss/_variables.scss), or get explanations on them in the [Bootstrap docs](https://getbootstrap.com/docs/5.1/customize/sass/).

Bootstrap's javascript and its dependencies are concatenated into a single file: `static/js/vendors.js`.

## 📄 License

This project is licensed under the Apache Software License 2.0 - see the LICENSE file for details.

---

<div align="center">
  <p>Made with ❤️ using Cookiecutter Django</p>
</div>


