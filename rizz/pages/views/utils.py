
from django.shortcuts import render
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.template import TemplateDoesNotExist
import logging

logger = logging.getLogger(__name__)

def root_page_view(request):
    try:
        return render(request, 'pages/index.html')
    except TemplateDoesNotExist:
        return render(request, 'pages/pages-404.html')

def dynamic_pages_view(request, template_name):
    try:
        return render(request, f'pages/{template_name}.html')
    except TemplateDoesNotExist:
        return render(request, f'pages/pages-404.html')