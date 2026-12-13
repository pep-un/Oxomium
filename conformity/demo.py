"""Demo-only UI context, shared-account protection and readiness endpoint."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.http import Http404, HttpResponse
from django.views.decorators.http import require_GET


DEMO_READY_GROUP = '__oxomium_demo_initialized__'


def demo_context(_request):
    """Expose only the non-sensitive demo flag to templates."""
    return {'oxomium_demo_instance': settings.OXOMIUM_DEMO_INSTANCE}


class DemoAccountMiddleware:
    """The public shared account must not be able to change its password."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, _view_func, _view_args, _view_kwargs):
        if (
            settings.OXOMIUM_DEMO_INSTANCE
            and request.resolver_match
            and request.resolver_match.url_name in {
                'password_change', 'password_change_done', 'password_reset',
                'password_reset_done', 'password_reset_confirm',
                'password_reset_complete',
            }
        ):
            return HttpResponse('Password management is disabled in demo mode.', status=403)
        return None


@require_GET
def demo_health(request):
    """Check database readiness and identify the configured deployed image."""
    if not settings.OXOMIUM_DEMO_INSTANCE:
        raise Http404
    try:
        ready = (Group.objects.filter(name=DEMO_READY_GROUP).exists()
                 and get_user_model().objects.filter(
                     username=settings.DEMO_USERNAME, is_active=True,
                     is_staff=False, is_superuser=False,
                 ).exists())
    except DatabaseError:
        ready = False
    if not ready or not settings.DEMO_IMAGE_REF:
        response = HttpResponse('Not ready', status=503, content_type='text/plain')
        response['Cache-Control'] = 'no-store'
        return response
    response = HttpResponse(settings.DEMO_IMAGE_REF, content_type='text/plain')
    response['Cache-Control'] = 'no-store'
    return response
