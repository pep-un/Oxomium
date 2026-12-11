"""Validate untrusted integer primary keys before ORM lookups."""
from django.db import connections, router
from django.http import Http404


def validate_pk(value, model):
    """Return a positive integer PK supported by the model's read database.

    This validates format and storage bounds only; it does not query for
    existence or grant object access. Intended for integer primary keys.
    """
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise Http404("Invalid object identifier.")
    if isinstance(value, str) and (not value.isascii() or not value.isdecimal()):
        raise Http404("Invalid object identifier.")
    try:
        pk = int(value)
    except ValueError as exc:
        raise Http404("Invalid object identifier.") from exc

    connection = connections[router.db_for_read(model)]
    lower, upper = connection.ops.integer_field_range(model._meta.pk.get_internal_type())
    if pk <= 0 or (lower is not None and pk < lower) or (upper is not None and pk > upper):
        raise Http404("Invalid object identifier.")
    return pk
