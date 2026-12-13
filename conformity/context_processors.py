"""Shared template context for Oxomium."""
from django.conf import settings


def application_version(_request):
    """Read the application version from the packaged source tree."""
    try:
        version = (settings.BASE_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        version = ""
    return {"oxomium_version": version}
