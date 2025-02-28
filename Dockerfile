# Use a lightweight Python base image
FROM python:3.10-slim-bullseye AS base

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/code \
    CREWAI_STORAGE_DIR=/code/storage \
    DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=300 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_RETRIES=10  

# Fix Debian security repository issue & remove duplicate entries
RUN sed -i 's|http://ftp.debian.org|http://deb.debian.org|' /etc/apt/sources.list && \
    echo "deb http://deb.debian.org/debian-security bullseye-security main" >> /etc/apt/sources.list && \
    sort -u /etc/apt/sources.list -o /etc/apt/sources.list

# Refresh package list before installing
RUN apt-get update --fix-missing && apt-get upgrade -y

# Install required system dependencies (Updated package names)
RUN apt-get install -y --no-install-recommends \
    build-essential \
    python3-dev \
    libpq-dev \
    postgresql-client \
    libpango-1.0-0 \
    libharfbuzz0b \
    libpangoft2-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    libffi-dev \
    libcairo2 \
    libglib2.0-0 \
    curl \
    git \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*  

# Create a non-root user before using it
RUN groupadd -r appuser && useradd -r -g appuser appuser

# Ensure the directory exists and assign correct ownership
WORKDIR /code
RUN mkdir -p /code/storage /code/media /code/static && \
    chown -R appuser:appuser /code

# Use a virtual environment for dependencies
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy requirements file first (leverages caching)
COPY requirements.txt /code/requirements.txt
RUN pip install --no-cache-dir --timeout=300 --retries=10 -r /code/requirements.txt

# Copy the rest of the application **after user creation**
COPY . /code

# Change ownership of files (prevents permission errors)
RUN chown -R appuser:appuser /code

# Switch to the non-root user for security
USER appuser

# Expose port 8000
EXPOSE 8000

# Start application using Gunicorn
CMD ["gunicorn", "config.wsgi:application", "--bind", "localhost:8000", "--workers", "4"]
