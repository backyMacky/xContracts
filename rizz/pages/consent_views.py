from django.shortcuts import render
from django.views.generic import View, TemplateView
from django.http import HttpResponseRedirect
from django.conf import settings

class ConsentView(TemplateView):
    """View for showing the data processing consent page."""
    template_name = 'consent.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['return_path'] = self.request.GET.get('next', self.request.session.get('return_to', '/'))
        context['privacy_settings'] = settings.PRIVACY_SETTINGS
        return context

class ProvideConsentView(View):
    """View for handling consent submission."""
    
    def post(self, request, *args, **kwargs):
        if request.POST.get('consent') == 'on':
            request.session['data_processing_consent'] = True
            return_path = request.POST.get('return_path', '/')
            # Clear the stored return path if it exists
            if 'return_to' in request.session:
                del request.session['return_to']
            return HttpResponseRedirect(return_path)
        else:
            return render(request, 'consent.html', {
                'error': 'You must consent to continue',
                'return_path': request.POST.get('return_path', '/'),
                'privacy_settings': settings.PRIVACY_SETTINGS,
            }) 