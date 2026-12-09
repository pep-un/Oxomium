"""
Forms for front-end editing of Models instance
"""

from django.forms import ModelForm, FileField, ClearableFileInput, BooleanField, ModelChoiceField
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from .models import Conformity, Organization, Audit, Finding, Action, Control, ControlPoint, Indicator, IndicatorPoint
from .validators import attachment_accept, attachment_max_size_help, validate_attachment


class MultipleFileInput(ClearableFileInput):
    """Native file input supporting several selected files."""

    allow_multiple_selected = True


class MultipleFileField(FileField):
    """Validate every file submitted through a multiple file input."""

    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            return [FileField.clean(self, item, initial) for item in data]
        if data:
            return [FileField.clean(self, data, initial)]
        return []


class AttachmentUploadFormMixin:
    """Apply the shared attachment policy to every multi-upload form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields.get('attachments')
        if field:
            field.widget.attrs['accept'] = attachment_accept()
            field.widget.attrs['form'] = 'object-form'
            field.widget.attrs['class'] = 'visually-hidden js-attachment-input'
            field.help_text = attachment_max_size_help()

    def clean_attachments(self):
        uploaded_files = self.cleaned_data.get('attachments') or []
        for uploaded_file in uploaded_files:
            validate_attachment(uploaded_file)
        return uploaded_files


class ConformityForm(ModelForm):
    propagate_to_children = BooleanField(
        required=False, label='Apply applicability and comment to child requirements'
    )

    class Meta:
        model = Conformity
        fields = ['applicable', 'responsible', 'status', 'comment']

    def __init__(self, *args, **kwargs):
        super(ConformityForm, self).__init__(*args, **kwargs)
        if self.instance.get_descendants().exists():
            self.fields['status'].disabled = True


class OrganizationForm(AttachmentUploadFormMixin, ModelForm):
    attachments = MultipleFileField(required=False)
    class Meta:
        model = Organization
        fields = ['name', 'administrative_id', 'description', 'applicable_frameworks']


class AuditForm(AttachmentUploadFormMixin, ModelForm):
    attachments = MultipleFileField(required=False)
    class Meta:
        model = Audit
        fields = ['name', 'organization', 'description', 'conclusion', 'auditor', 'audited_frameworks', 'start_date',
                  'end_date', 'report_date', 'type', 'attachments']


class FindingForm(ModelForm):
    class Meta:
        model = Finding
        fields = ['name', 'audit', 'conformity', 'severity', 'short_description', 'description', 'observation', 'recommendation', 'reference', 'cvss', 'cvss_descriptor', 'archived']
    def __init__(self, *args, **kwargs):
        super(FindingForm, self).__init__(*args, **kwargs)
        self.fields['severity'].required = False
        self.fields['cvss_descriptor'].strip = False
        self.fields['cvss_descriptor'].widget.attrs['class'] = 'form-control'
        self.fields['cvss'].label = _('CVSS Score')
        self.fields['cvss'].widget.attrs['class'] = 'form-control'
        self.fields['cvss'].widget.attrs.update({'min': '0', 'max': '10', 'step': '0.1'})
        self.fields['severity'].help_text = _('Select a severity manually only when no CVSS score or vector is provided.')
        self.fields['cvss_descriptor'].help_text = _('Paste a CVSS vector (2.0, 3.0, 3.1 or 4.0). Score and severity are calculated automatically.')
        self.fields['cvss'].help_text = _('Optional manual score from 0.0 to 10.0; ignored when a vector is provided.')

        # Only lock the audit when creating a finding from an audit page.
        # Existing findings carry their audit in initial too and must stay editable.
        if self.instance.pk is None and self.initial.get('audit'):
            audit = self.initial['audit']
            self.fields['audit'].disabled = True
            if isinstance(audit, Audit):
                self.initial['organization'] = audit.organization
            self.fields['organization'] = ModelChoiceField(
                queryset=Organization.objects.all(), required=False, disabled=True
            )
            self.order_fields([
                'name', 'audit', 'organization', 'conformity', 'severity', 'short_description',
                'description', 'observation', 'recommendation', 'reference', 'cvss',
                'cvss_descriptor', 'archived',
            ])
        # A Finding belongs to an Audit. Only leaf conformities of its organization are eligible.
        self.fields['conformity'].queryset = Conformity.objects.filter(
            organization__isnull=False, requirement__rght=F('requirement__lft') + 1,
        )
        self.fields['conformity'].label = _('Associated conformities')
        contextual_organization = self.initial.get('conformity_organization_id')
        if self.instance.pk is None and contextual_organization is not None:
            self.fields['audit'].queryset = Audit.objects.filter(organization_id=contextual_organization)
            self.fields['conformity'].queryset = self.fields['conformity'].queryset.filter(
                organization_id=contextual_organization,
            )
            self.fields['conformity'].disabled = True
        else:
            audit = self.initial.get('audit')
            if self.is_bound and not self.fields['audit'].disabled:
                audit = self.data.get(self.add_prefix('audit'))
            if audit:
                try:
                    organization_id = Audit.objects.filter(pk=getattr(audit, 'pk', audit)).values_list(
                        'organization_id', flat=True,
                    ).first()
                except (ValueError, TypeError):
                    organization_id = None
                if organization_id is not None:
                    self.fields['conformity'].queryset = self.fields['conformity'].queryset.filter(
                        organization_id=organization_id,
                    )
        if self.get_initial_for_field(self.fields['archived'], 'archived') :
            for key, value in self.fields.items():
                self.fields[key].disabled = True

    def clean(self):
        cleaned = super().clean()
        audit = cleaned.get('audit')
        conformities = cleaned.get('conformity')
        if audit and conformities is not None and conformities.exclude(
            organization_id=audit.organization_id,
        ).exists():
            self.add_error('conformity', _('Associated conformities must belong to the audit organization.'))
        vector = cleaned.get('cvss_descriptor')
        score = cleaned.get('cvss')
        severity = cleaned.get('severity')
        if vector or score is not None:
            # Disabled browser fields are absent from POST. Derive their values
            # server-side, but reject explicit incompatible Positive assessments.
            if not severity:
                cleaned['severity'] = Finding.Severity.OBSERVATION
            if vector:
                cleaned['cvss'] = None
        elif not severity:
            self.add_error('severity', _('Select a severity.'))
        return cleaned


class ActionForm(ModelForm):
    class Meta:
        model = Action
        fields = [
            'title', 'create_date', 'update_date', 'owner', 'status', 'status_comment',
            'reference', 'active', 'priority', 'description', 'organization', 'associated_conformity',
            'associated_findings', 'associated_controlPoints', 'plan_start_date',
            'plan_end_date', 'plan_comment', 'implement_start_date', 'implement_end_date',
            'implement_status', 'implement_comment', 'control_date', 'control_comment',
            'control_user',
        ]

    def __init__(self, *args, **kwargs):
        super(ActionForm, self).__init__(*args, **kwargs)
        self.fields['create_date'].disabled = True
        self.fields['update_date'].disabled = True
        self.fields['priority'].choices = [('', _('Not defined')), *Action.Priority.choices]

        organization = self.initial.get('organization')
        if organization is None:
            organization_id = self.instance.organization_id
        else:
            organization_id = getattr(organization, 'pk', organization)
        if organization_id:
            self.fields['associated_conformity'].queryset = Conformity.objects.filter(
                organization_id=organization_id
            )
            self.fields['associated_findings'].queryset = Finding.objects.filter(
                audit__organization_id=organization_id
            )
            self.fields['associated_controlPoints'].queryset = ControlPoint.objects.filter(
                control__organization_id=organization_id
            )

        if self.instance.pk is None and self.initial.get('associated_findings'):
            self.fields['associated_findings'].disabled = True
        if self.instance.pk is None and self.initial.get('associated_conformity'):
            self.fields['associated_conformity'].disabled = True
        if self.instance.pk is None and 'organization' in self.initial:
            self.fields['organization'].disabled = True

        generic_fields = ['title', 'owner', 'status', 'status_comment', 'reference', 'priority']
        analyse_fields = ['organization', 'associated_conformity', 'associated_findings', 'associated_controlPoints', 'description']
        plan_fields = ['plan_start_date', 'plan_end_date', 'plan_comment']
        implement_fields = ['implement_start_date', 'implement_end_date', 'implement_status', 'implement_comment']
        control_fields = ['control_date', 'control_comment', 'control_user']
        fields_by_status = {
            Action.Status.ANALYSING.value: generic_fields + analyse_fields,
            Action.Status.PLANNING.value: generic_fields + plan_fields,
            Action.Status.IMPLEMENTING.value: generic_fields + implement_fields,
            Action.Status.CONTROLLING.value: generic_fields + control_fields,
            Action.Status.FROZEN.value: generic_fields,
            Action.Status.CANCELED.value: generic_fields,
            Action.Status.ENDED.value: generic_fields,
        }

        current_status = self.get_initial_for_field(self.fields['status'], 'status')
        for key, value in self.fields.items():
            if key not in fields_by_status[current_status]:
                self.fields[key].disabled = True

        if (
            self.instance.pk is not None
            and current_status != Action.Status.ANALYSING.value
            and self.instance.priority is not None
        ):
            self.fields['priority'].disabled = True


class ControlForm(ModelForm):
    class Meta:
        model = Control
        fields = ['title', 'description', 'organization', 'conformity', 'control', 'frequency', 'level']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        organization = self.initial.get('organization')
        if organization is None:
            organization_id = self.instance.organization_id
        else:
            organization_id = getattr(organization, 'pk', organization)
        if organization_id:
            self.fields['conformity'].queryset = Conformity.objects.filter(
                organization_id=organization_id
            )
            self.fields['control'].queryset = Control.objects.filter(
                organization_id=organization_id
            )
        if self.instance.pk is None and 'organization' in self.initial:
            self.fields['organization'].disabled = True
        if self.instance.pk is None and self.initial.get('conformity'):
            self.fields['conformity'].disabled = True


class ControlPointForm(AttachmentUploadFormMixin, ModelForm):
    attachments = MultipleFileField(required=False)
    class Meta:
        model = ControlPoint
        fields = ['control_date', 'control_user', 'status', 'comment', 'attachments']

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super(ControlPointForm, self).__init__(*args, **kwargs)

        # Set some value for all situation
        self.fields['control_date'].disabled = True
        self.fields['control_user'].disabled = True

        # Set some value if the ControlPoint has to be evaluated
        if self.get_initial_for_field(self.fields['status'], 'status') == ControlPoint.Status.TOBEEVALUATED.value:
            self.initial['control_date'] = timezone.now()
            self.initial['control_user'] = self.user
            self.fields['status'].widget.choices = [
                (ControlPoint.Status.COMPLIANT, ControlPoint.Status.COMPLIANT.label),
                (ControlPoint.Status.NONCOMPLIANT, ControlPoint.Status.NONCOMPLIANT.label),
            ]
        # Keep attachment uploads available even when the control result is read-only.
        else:
            for field_name, field in self.fields.items():
                if field_name != 'attachments':
                    field.disabled = True


class IndicatorForm(ModelForm):
    class Meta:
        model = Indicator
        fields = [
            'name', 'goal', 'source', 'formula', 'worst', 'critical', 'warning', 'best',
            'responsible', 'organization', 'conformity', 'frequency',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Match contextual action/control creation without changing ordinary indicator forms.
        if self.instance.pk is None and self.initial.get('conformity') and 'organization' in self.initial:
            organization = self.initial['organization']
            organization_id = getattr(organization, 'pk', organization)
            self.fields['conformity'].queryset = Conformity.objects.filter(
                organization_id=organization_id,
            )
            self.fields['conformity'].disabled = True
            self.fields['organization'].disabled = True


class IndicatorPointForm(AttachmentUploadFormMixin, ModelForm):
    attachments = MultipleFileField(required=False)

    class Meta:
        model = IndicatorPoint
        fields = ['value', 'comment', 'attachments']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.editable = self.instance._state.adding or self.instance.can_evaluate
        if not self.editable:
            self.fields.pop('attachments')
            for field in self.fields.values():
                field.disabled = True
        if self.editable and self.instance.indicator_id is not None:
            lower, upper = self.instance.indicator.value_bounds
            self.fields['value'].widget.attrs.update(min=lower, max=upper, step=1)
            self.fields['value'].help_text = _(
                'Enter an integer between %(lower)s and %(upper)s (inclusive).'
            ) % {'lower': lower, 'upper': upper}
