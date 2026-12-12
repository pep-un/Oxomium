"""Automatically insert a timeline shell for eligible DetailViews."""
from django import template
from django.urls import reverse
from django.views.generic import DetailView

from conformity.services.audit_history import can_view_history, eligible_model, model_content_type

register = template.Library()


@register.inclusion_tag('includes/audit_timeline.html', takes_context=True)
def audit_timeline(context):
    view = context.get('view')
    request = context.get('request')
    obj = getattr(view, 'object', None)
    if (request is not None and isinstance(view, DetailView) and obj is not None
            and eligible_model(type(obj)) and can_view_history(request.user)):
        content_type = model_content_type(obj)
        return {'timeline_url': reverse('conformity:audit_timeline', args=[content_type.pk, obj.pk])}
    return {}
