"""Server-owned correlation for a single business form submission."""
from contextvars import ContextVar
from uuid import uuid4

from django.conf import settings
from django.urls import Resolver404, resolve
from django.views.generic import CreateView, UpdateView

CID_PREFIX = 'ox-save-v1:'
_business_cid = ContextVar('oxomium_business_cid', default=None)


def get_cid():
    """Expose the current correlation, with server-owned IDs for business saves."""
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
        if cid is None:
            # Preserve ordinary external correlation metadata without permitting
            # a caller to forge the reserved business-save namespace.
            header = settings.AUDITLOG_CID_HEADER
            external = (request.headers.get(header) or request.META.get(header)) if header else None
            if external and not external.lower().startswith(CID_PREFIX):
                cid = external[:255]
        token = _business_cid.set(cid)
        try:
            return self.get_response(request)
        finally:
            _business_cid.reset(token)
