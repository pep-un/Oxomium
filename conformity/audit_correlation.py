"""Server-owned correlation for a single business form submission."""
from contextvars import ContextVar
from uuid import uuid4

from django.urls import Resolver404, resolve
from django.views.generic import CreateView, UpdateView

CID_PREFIX = 'ox-save-v1:'
_business_cid = ContextVar('oxomium_business_cid', default=None)


def get_cid():
    """Never trust a client-supplied correlation header for grouping."""
    return _business_cid.get()


class BusinessAuditCorrelationMiddleware:
    """One trusted ID per application CreateView/UpdateView POST, reset on exit."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        cid = None
        if request.method == 'POST':
            try:
                match = resolve(request.path_info)
                view = getattr(match.func, 'view_class', None)
                model = getattr(view, 'model', None)
                if (match.app_name == 'conformity' and view and model
                        and issubclass(view, (CreateView, UpdateView))
                        and model._meta.app_label == 'conformity'):
                    cid = CID_PREFIX + uuid4().hex
            except Resolver404:
                pass
        token = _business_cid.set(cid)
        try:
            return self.get_response(request)
        finally:
            _business_cid.reset(token)
