from django import template
from django.urls import reverse

register = template.Library()



@register.filter
def has_active_filters(querydict):
    if not querydict:
        return False
    ignored = {"page", "sort"}
    return any(key not in ignored and value for key, value in querydict.items())


@register.simple_tag(takes_context=True)
def active_filter_count(context):
    filterset = context.get("filter")
    request = context.get("request")
    if not filterset or not request:
        return 0

    return sum(
        1
        for name in filterset.form.fields
        if any(value not in ("", None) for value in request.GET.getlist(name))
    )


@register.simple_tag
def route_url(route_name, *args):
    return reverse(route_name, args=args)


@register.filter
def point_status_color(status):
    return {
        "SCHD": "secondary",
        "TOBE": "info",
        "OK": "success",
        "NOK": "danger",
        "WARN": "warning",
        "CRIT": "danger",
        "MISS": "danger",
    }.get(status, "secondary")


@register.filter
def conformity_color(conformity):
    if not conformity.applicable:
        return "secondary"
    if conformity.status is None:
        return "light"
    return percentage_color(conformity.status)


@register.filter
def percentage_color(value):
    """Use the shared conformity percentage thresholds, with N/A in gray."""
    if value is None:
        return "secondary"
    if value >= 80:
        return "success"
    if value >= 50:
        return "warning"
    return "danger"
