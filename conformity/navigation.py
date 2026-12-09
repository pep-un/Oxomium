"""Explicit, validated local return destinations for contextual forms."""
from urllib.parse import urlencode, urlsplit

from django.shortcuts import redirect
from django.urls import Resolver404, get_script_prefix, resolve, reverse
from django.utils.http import url_has_allowed_host_and_scheme


RETURN_VIEWS = frozenset({
    'conformity:home',
    'conformity:action_index', 'conformity:audit_index', 'conformity:audit_detail',
    'conformity:conformity_index', 'conformity:conformity_detail_index',
    'conformity:conformity_detail', 'conformity:control_index',
    'conformity:control_detail', 'conformity:controlpoint_index',
    'conformity:finding_index', 'conformity:finding_detail',
    'conformity:framework_index', 'conformity:framework_detail',
    'conformity:indicator_index', 'conformity:indicator_detail',
    'conformity:organization_index', 'conformity:organization_detail',
})


def validate_return_url(value):
    """Allow only absolute local paths resolving to known read destinations."""
    if not value or len(value) > 2048 or not value.startswith('/') or value.startswith('//'):
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in value) or '\\' in value:
        return None
    if not url_has_allowed_host_and_scheme(value, allowed_hosts=set()):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme or parts.netloc or parts.fragment or '%' in parts.path:
            return None
        prefix = get_script_prefix()
        if not parts.path.startswith(prefix):
            return None
        path = '/' + parts.path[len(prefix):]
        if resolve(path).view_name in RETURN_VIEWS:
            return value
    except (ValueError, Resolver404):
        pass
    return None


def get_return_url(request):
    """An explicitly posted context takes precedence over the query string."""
    return validate_return_url(request.POST.get('return_to', request.GET.get('return_to')))


def contextual_url(route_name, *args, return_url=None):
    url = reverse(route_name, args=args)
    valid = validate_return_url(return_url)
    return f"{url}?{urlencode({'return_to': valid})}" if valid else url


class ContextualReturnMixin:
    """Preserve existing fallback navigation when no explicit context exists."""

    def get_success_url(self):
        return get_return_url(self.request) or super().get_success_url()

    def get_contextual_stay_url(self):
        return contextual_url(self.stay_url_name, self.object.pk, return_url=get_return_url(self.request))

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.request.POST.get('action') == 'save_stay':
            return redirect(self.get_contextual_stay_url())
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        url = get_return_url(self.request)
        context['return_url'] = url
        if url:
            context['return_label'] = 'Back to Home' if urlsplit(url).path == reverse('conformity:home') else 'Back to previous page'
        return context
