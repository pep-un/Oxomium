"""Read-only, object-scoped audit events and stable cursor pagination."""
from urllib.parse import urlencode

from auditlog.models import LogEntry
from auditlog.registry import auditlog
from constance import config
from django.contrib.contenttypes.models import ContentType
from django.core import signing
from django.core.exceptions import FieldDoesNotExist, ValidationError
from django.db.models import BooleanField, Case, CharField, F, Max, Min, Q, Value, When
from django.db.models.functions import Cast, Coalesce, Concat
from django.urls import reverse
from django.utils.dateparse import parse_datetime

from conformity.audit_correlation import CID_PREFIX

EVENT_TYPES = ((0, 'Creation'), (1, 'Update'), (2, 'Deletion'))
ICONS = {0: ('plus-circle', 'success'), 1: ('pencil-square', 'primary'), 2: ('trash', 'danger')}
# Explicit business model allowlist: no immutable points or unrelated models.
ELIGIBLE_MODELS = frozenset({
    'organization', 'framework', 'conformity', 'audit', 'finding',
    'control', 'indicator', 'action',
})
CURSOR_SALT = 'conformity.audit-timeline.v1'


def can_view_history(user):
    """Fail closed until #174 supplies object-level audit authorization."""
    return user.is_authenticated and user.is_active and user.is_superuser


def eligible_model(model):
    return (model is not None and model._meta.app_label == 'conformity'
            and model._meta.model_name in ELIGIBLE_MODELS and auditlog.contains(model))


def history_queryset(content_type, object_pk):
    return LogEntry.objects.filter(
        content_type=content_type, object_pk=str(object_pk), action__in=(0, 1, 2),
    )


def keyed_entries(queryset):
    """Only our server-generated form IDs are trusted; legacy CIDs stay separate."""
    return queryset.annotate(event_key=Case(
        When(cid__startswith=CID_PREFIX, then=Concat(
            Value('save:'), F('cid'), Value(':'),
            Coalesce(Cast('actor_id', CharField()), Value('unknown')),
        )),
        default=Concat(Value('entry:'), Cast('pk', CharField())),
        output_field=CharField(),
    ))


def event_groups(queryset):
    return keyed_entries(queryset).order_by().values('event_key').annotate(
        event_type=Min('action'), latest=Max('timestamp'), last_pk=Max('pk'),
    )


def filter_authors(queryset, authors):
    if authors is None:
        return queryset
    if not authors:
        return queryset.none()
    ids = [int(value) for value in authors if value != 'unknown']
    condition = Q(actor_id__in=ids)
    if 'unknown' in authors:
        condition |= Q(actor__isnull=True)
    return queryset.filter(condition)


def filter_event_types(queryset, types):
    """Return raw entries of the selected logical events (for full audit log)."""
    if types is None:
        return queryset
    if not types:
        return queryset.none()
    keys = event_groups(queryset).filter(event_type__in=types).values('event_key')
    return keyed_entries(queryset).filter(event_key__in=keys)


def author_choices(queryset):
    rows = queryset.order_by('actor__username', 'actor_id').values_list(
        'actor_id', 'actor__username',
    ).distinct()
    return [(str(pk) if pk is not None else 'unknown', username or 'Unknown author')
            for pk, username in rows]


def parse_filters(params, choices):
    """Missing selection = all; explicit empty selection = no events."""
    types = None
    authors = None
    if 'types_present' in params or 'action' in params:
        raw = params.getlist('action')
        if any(value not in {'0', '1', '2'} for value in raw):
            raise ValidationError('Invalid event type.')
        types = sorted({int(value) for value in raw})
    if 'authors_present' in params or 'actor' in params:
        raw = params.getlist('actor')
        valid = {value for value, _ in choices}
        if any(value not in valid for value in raw):
            raise ValidationError('Invalid author.')
        authors = sorted(set(raw))
    return types, authors


def batch_size():
    value = config.AUDIT_TIMELINE_PAGE_SIZE
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 10


def display_value(field, value):
    """Use model choices where available; retain stored historical identities."""
    if value is None or field is None:
        return value
    if isinstance(field, BooleanField) and str(value) in ('True', 'False'):
        return 'Yes' if str(value) == 'True' else 'No'
    return {str(key): str(label) for key, label in field.flatchoices}.get(str(value), value)


def render_changes(entry):
    """Preserve historical field names and values, including M2M deltas."""
    result = []
    model = entry.content_type.model_class()
    for field, values in entry.changes_dict.items():
        # Never render secrets from historical records, even if they were logged.
        lowered = field.lower()
        if any(part in lowered for part in ('password', 'secret', 'token', 'api_key', 'private_key')):
            continue
        try:
            model_field = model._meta.get_field(field) if model else None
        except FieldDoesNotExist:
            model_field = None
        label = str(model_field.verbose_name).capitalize() if model_field and hasattr(model_field, 'verbose_name') else field
        if isinstance(values, dict) and values.get('type') == 'm2m':
            result.append({'field': label, 'operation': values.get('operation'),
                           'objects': values.get('objects') or []})
        elif isinstance(values, (tuple, list)) and len(values) == 2:
            result.append({'field': label, 'before': display_value(model_field, values[0]),
                           'after': display_value(model_field, values[1])})
    return result


def page_events(queryset, types, authors, cursor, identity):
    """Snapshot new insertions out of later pages, then keyset-page logical events."""
    scope = [identity, types, authors]
    if cursor:
        try:
            if len(cursor) > 16384:
                raise ValueError('Cursor too long.')
            state = signing.loads(cursor, salt=CURSOR_SALT)
            if state['scope'] != scope:
                raise ValueError('Cursor belongs to another filter or object.')
            snapshot = int(state['snapshot'])
            latest = parse_datetime(state['latest'])
            last_pk = int(state['last_pk'])
            if latest is None:
                raise ValueError('Invalid date.')
        except (signing.BadSignature, KeyError, TypeError, ValueError) as exc:
            raise ValidationError('Invalid history cursor.') from exc
    else:
        snapshot = queryset.aggregate(last=Max('pk'))['last'] or 0
    scoped = filter_authors(queryset.filter(pk__lte=snapshot), authors)
    groups = event_groups(scoped)
    if types is not None:
        groups = groups.filter(event_type__in=types) if types else groups.none()
    if cursor:
        groups = groups.filter(Q(latest__lt=latest) | Q(latest=latest, last_pk__lt=last_pk))
    size = batch_size()
    selected = list(groups.order_by('-latest', '-last_pk')[:size + 1])
    has_more = len(selected) > size
    selected = selected[:size]
    entries = {row['event_key']: [] for row in selected}
    if selected:
        for entry in keyed_entries(scoped).filter(event_key__in=entries).select_related(
            'actor', 'content_type',
        ).order_by('timestamp', 'pk'):
            entries[entry.event_key].append(entry)
    events = []
    for row in selected:
        records = entries[row['event_key']]
        if not records:
            continue
        icon, color = ICONS[row['event_type']]
        events.append({
            'type': dict(EVENT_TYPES)[row['event_type']], 'icon': icon, 'color': color,
            'timestamp': row['latest'],
            'author': records[-1].actor.get_username() if records[-1].actor else 'Unknown author',
            'changes': [change for record in records for change in render_changes(record)],
        })
    next_cursor = ''
    if has_more:
        last = selected[-1]
        next_cursor = signing.dumps({
            'scope': scope, 'snapshot': snapshot,
            'latest': last['latest'].isoformat(), 'last_pk': last['last_pk'],
        }, salt=CURSOR_SALT)
    return events, next_cursor


def full_history_url(content_type, object_pk, types, authors):
    params = [('content_type', content_type.pk), ('object_pk', str(object_pk)),
              ('timeline', '1')]
    if types is not None:
        params += [('action', str(value)) for value in types] or [('action', 'none')]
    else:
        params += [('action', str(value)) for value, _ in EVENT_TYPES]
    if authors is not None:
        params += [('actor', value) for value in authors] or [('actor', 'none')]
    return reverse('conformity:auditlog_index') + '?' + urlencode(params)


def model_content_type(obj):
    return ContentType.objects.get_for_model(obj)
