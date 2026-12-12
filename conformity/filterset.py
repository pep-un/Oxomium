from cProfile import label
from random import choices

from auditlog.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django import forms
from django_filters import FilterSet, CharFilter, DateFilter, ModelChoiceFilter, ChoiceFilter, MultipleChoiceFilter
from .models import Action, Attachment, Control, ControlPoint, Conformity, Finding, Requirement, Framework, Organization, Audit, \
    Indicator, IndicatorPoint
from .services.conformity_associations import associated_queryset
from .services.audit_history import can_view_history, eligible_model, filter_event_types


def audit_actor_choices():
    return [
        ('system', 'Oxomium'),
        ('unknown', 'Unknown author'),
        ('none', 'No authors'),
        *(
            (str(user.pk), user.get_username())
            for user in get_user_model().objects.order_by('username')
        ),
    ]


class ConformityAssociationFilter(FilterSet):
    conformity_context = ModelChoiceFilter(
        queryset=Conformity.objects.filter(organization__isnull=False).select_related('requirement', 'organization'),
        label='Associated conformity', method='filter_conformity_context',
    )
    association_scope = ChoiceFilter(
        choices=(('node', 'Current node'), ('subtree', 'Entire subtree')),
        label='Association scope', method='filter_association_scope',
    )

    def filter_conformity_context(self, queryset, name, value):
        return associated_queryset(queryset, value, self.form.cleaned_data.get('association_scope') == 'subtree')

    def filter_association_scope(self, queryset, name, value):
        return queryset

    @property
    def qs(self):
        # Invalid context must not turn a scoped export into an unfiltered export.
        if self.is_bound and self.data.get('conformity_context') and not self.form.is_valid():
            return self.queryset.none()
        return super().qs


class ActionFilter(ConformityAssociationFilter):
    title = CharFilter(lookup_expr='icontains', label="Title")
    associated_conformity = ModelChoiceFilter(queryset=Conformity.objects.all(), label='Conformity')
    associated_findings = ModelChoiceFilter(queryset=Finding.objects.all(), label='Finding')
    associated_controlPoints = ModelChoiceFilter(queryset=ControlPoint.objects.all(), label='Control Point')

    class Meta:
        model = Action
        fields = ['title', 'owner', 'status', 'priority', 'organization',
                  'associated_conformity', 'associated_findings', 'associated_controlPoints']


class ControlFilter(ConformityAssociationFilter):
    title = CharFilter(lookup_expr='icontains', label="Title")
    conformity = ModelChoiceFilter(queryset=Conformity.objects.all(), label='Conformity')

    class Meta:
        model = Control
        fields = ['title', 'level', 'frequency', 'organization',
                  'conformity']


class ControlPointFilter(FilterSet):
    control = ModelChoiceFilter(queryset=Control.objects.all(), label='Control')
    action = ModelChoiceFilter(
        field_name='actions',
        queryset=Action.objects.all(),
        label='Action',
        distinct=True,
    )

    class Meta:
        model = ControlPoint
        fields = ['status', 'control', 'control__frequency', 'action']

class FrameworkFilter(FilterSet):
    name = CharFilter(lookup_expr='icontains', label="Name")
    publish_by = CharFilter(lookup_expr='icontains', label="Publish by")
    type = ChoiceFilter(choices=Framework.Type.choices, label='Type')
    language = ChoiceFilter(choices=Framework.Language.choices, label='Language')

    class Meta:
        model = Framework
        fields = [ 'name', 'version', 'language', 'publish_by', 'type' ]

class OrganizationFilter(FilterSet):
    name = CharFilter(lookup_expr='icontains', label="Name")
    description = CharFilter(lookup_expr='icontains', label="Description")
    administrative_id = CharFilter(lookup_expr='icontains', label="Administrative identifier")

    class Meta:
        model = Organization
        fields = [ 'name', 'description', 'administrative_id' ]

class ConformityFilter(FilterSet):
    organization = ModelChoiceFilter(queryset=Organization.objects.all(), label="Organization")
    requirement__framework = ModelChoiceFilter(queryset=Framework.objects.all(), label="Framework")
    action = ModelChoiceFilter(
        queryset=Action.objects.all(),
        label='Action',
        method='filter_action',
    )

    class Meta:
        model = Conformity
        fields = ['organization', 'requirement__framework', 'action']

    def filter_action(self, queryset, name, action):
        if not action:
            return queryset

        mappings = action.associated_conformity.values_list(
            'organization_id',
            'requirement__framework_id',
        ).distinct()

        condition = Q(pk__in=[])
        for organization_id, framework_id in mappings:
            condition |= Q(
                organization_id=organization_id,
                requirement__framework_id=framework_id,
            )
        return queryset.filter(condition)

class AuditFilter(FilterSet):
    name = CharFilter(lookup_expr='icontains', label='Name')
    auditor = CharFilter(lookup_expr='icontains', label='Auditor')
    type = ChoiceFilter(choices=Audit.Type.choices, label='Type')

    class Meta:
        model = Audit
        fields = [ 'name', 'auditor', 'type' ]

class FindingFilter(ConformityAssociationFilter):
    name = CharFilter(lookup_expr='icontains', label='Name')
    short_description = CharFilter(lookup_expr='icontains', label='Short Description')
    cvss = CharFilter(lookup_expr='icontains', label='CVSS')
    audit = ModelChoiceFilter(queryset=Audit.objects.all(), label='Audit')
    action = ModelChoiceFilter(
        field_name='actions',
        queryset=Action.objects.all(),
        label='Action',
        distinct=True,
    )

    class Meta:
        model = Finding
        fields = ['name', 'short_description', 'cvss', 'audit', 'action']

class IndicatorFilter(ConformityAssociationFilter):
    name = CharFilter(lookup_expr='icontains', label='Name')
    goal = CharFilter(lookup_expr='icontains', label='Goal')
    measurement_status = ChoiceFilter(
        field_name='indicatorpoint__status', choices=IndicatorPoint.Status.choices,
        label='Measurement status', distinct=True,
    )

    class Meta:
        model = Indicator
        fields = [ 'name', 'goal' ]



class AttachmentFilter(FilterSet):
    file = CharFilter(field_name='file', lookup_expr='icontains', label='File name')
    mime_type = CharFilter(lookup_expr='icontains', label='MIME type')
    sha256 = CharFilter(lookup_expr='icontains', label='SHA-256')
    organization = ModelChoiceFilter(field_name='organizations', queryset=Organization.objects.all(), label='Organization', distinct=True)
    framework = ModelChoiceFilter(field_name='frameworks', queryset=Framework.objects.all(), label='Framework', distinct=True)
    audit = ModelChoiceFilter(field_name='audits', queryset=Audit.objects.all(), label='Audit', distinct=True)
    control_point = ModelChoiceFilter(field_name='ControlPoint', queryset=ControlPoint.objects.all(), label='Control Point', distinct=True)
    indicator_point = ModelChoiceFilter(field_name='IndicatorPoint', queryset=IndicatorPoint.objects.all(), label='Indicator Point', distinct=True)
    create_date_after = DateFilter(
        field_name='create_date', lookup_expr='date__gte', label='Created from',
        input_formats=['%Y-%m-%d'], widget=forms.DateInput(attrs={'type': 'date'}),
    )
    create_date_before = DateFilter(
        field_name='create_date', lookup_expr='date__lte', label='Created to',
        input_formats=['%Y-%m-%d'], widget=forms.DateInput(attrs={'type': 'date'}),
    )

    class Meta:
        model = Attachment
        fields = [
            'file', 'mime_type', 'sha256', 'organization', 'framework', 'audit',
            'control_point', 'indicator_point', 'create_date_after', 'create_date_before',
        ]


class AuditLogFilter(FilterSet):
    timeline = CharFilter(method='filter_timeline', widget=forms.HiddenInput, label='Timeline context')
    object_repr = CharFilter(
        lookup_expr='icontains',
        label='Object',
    )
    object_pk = CharFilter(label='Object ID')
    content_type = ModelChoiceFilter(
        queryset=ContentType.objects.order_by('app_label', 'model'),
        label='Object type',
    )
    action = MultipleChoiceFilter(
        choices=(*LogEntry.Action.choices, ('none', 'No event types')),
        method='filter_action', label='Action', distinct=False,
    )
    actor = MultipleChoiceFilter(
        choices=audit_actor_choices, method='filter_actor', label='User', distinct=False,
    )
    remote_addr = CharFilter(lookup_expr='icontains', label='IP address')
    timestamp_after = DateFilter(
        field_name='timestamp',
        lookup_expr='date__gte',
        label='From date',
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    timestamp_before = DateFilter(
        field_name='timestamp',
        lookup_expr='date__lte',
        label='To date',
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(attrs={'type': 'date'}),
    )

    class Meta:
        model = LogEntry
        fields = [
            'object_repr', 'object_pk', 'content_type', 'action', 'actor',
            'remote_addr', 'timestamp_after', 'timestamp_before',
        ]

    def filter_timeline(self, queryset, name, value):
        return queryset  # Validated and applied together with object scope in qs.

    def filter_action(self, queryset, name, values):
        if not values:
            return queryset
        if 'none' in values:
            return queryset.none()
        if self.data.get('timeline') == '1':
            # Apply logical event type after object/author scoping in qs.
            return queryset
        return queryset.filter(action__in=values)

    def filter_actor(self, queryset, name, values):
        if not values:
            return queryset
        if 'none' in values:
            return queryset.none()
        condition = Q(actor_id__in=[value for value in values if value not in ('system', 'unknown')])
        if 'unknown' in values or 'system' in values:
            condition |= Q(actor__isnull=True)
        if 'system' in values:
            condition |= Q(actor_email='system')
        return queryset.filter(condition)

    @property
    def qs(self):
        if not self.is_bound:
            return super().qs
        if not self.form.is_valid():
            return self.queryset.none()
        if self.data.get('timeline') != '1':
            return super().qs
        content_type = self.form.cleaned_data.get('content_type')
        object_pk = self.form.cleaned_data.get('object_pk')
        if (self.request is None or not can_view_history(self.request.user)
                or not content_type or not eligible_model(content_type.model_class())
                or not object_pk or not object_pk.isdecimal()):
            return self.queryset.none()
        scoped = super().qs.filter(action__in=(0, 1, 2))
        values = self.form.cleaned_data.get('action') or ['0', '1', '2']
        if 'none' in values or any(str(value) not in ('0', '1', '2') for value in values):
            return scoped.none()
        return filter_event_types(scoped, [int(value) for value in values])