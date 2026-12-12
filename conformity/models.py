"""
Conformity module manage all the manual declarative aspect of conformity management.
It's Organized around Organization, Framework, Requirement and Conformity classes.
"""
# Standard library
from datetime import date
from typing import List, Literal, Tuple

# Django (third-party)
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, router, transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# Third-party
from mptt.models import MPTTModel, TreeForeignKey
from pycountry import languages

User = get_user_model()


def language_choices():
    """Resolve language labels when the form is built, not in migration state."""
    return [(lang.alpha_2, lang.name) for lang in languages if hasattr(lang, 'alpha_2')]


class FrameworkManager(models.Manager):
    def get_by_natural_key(self, name):
        return self.get(name=name)


class Framework(models.Model):
    """
    Framework class represent the conformity framework you will apply on Organization.
    A Framework is simply a collections of Requirement with publication parameter.
    """

    class Type(models.TextChoices):
        """ List of the Type of framework """
        INTERNATIONAL = 'INT', _('International Standard')
        LAW = 'LAW', _('Law')
        NATIONAL = 'NAT', _('National Standard')
        TECHNICAL = 'TECH', _('Technical Standard')
        RECOMMENDATION = 'RECO', _('Technical Recommendation')
        POLICY = 'POL', _('Internal Policy')
        OTHER = 'OTHER', _('Other')

    class Language:
        @classmethod
        def choices(cls):
            return language_choices()

    objects = FrameworkManager()
    name = models.CharField(max_length=256, unique=True)
    version = models.IntegerField(default=0)
    publish_by = models.CharField(max_length=256)
    type = models.CharField(max_length=5, choices=Type.choices, default=Type.OTHER)
    attachment = models.ManyToManyField('Attachment', blank=True, related_name='frameworks')
    language = models.CharField(max_length=2, choices=language_choices, default='en')

    class Meta:
        ordering = ['name']
        verbose_name = 'framework'
        verbose_name_plural = 'frameworks'

    def __str__(self):
        return str(self.name)

    def natural_key(self):
        return (self.name,)

    def get_type(self):
        """return the readable version of the Framework Type"""
        return self.type_label

    @property
    def type_label(self):
        return self.get_type_display()

    def get_requirements(self):
        """return all non-root requirements for this framework"""
        return (Requirement.objects
                .filter(framework=self)
                .exclude(parent__isnull=True)
                .order_by('tree_id', 'lft'))

    def get_requirements_number(self):
        """Return the number of leaf requirements in this framework."""
        return sum(1 for requirement in self.requirements.all() if requirement.is_leaf_node())

    def get_root_requirement(self):
        """return the root Requirement of the Framework"""
        return Requirement.objects.filter(framework=self, parent__isnull=True)

    def get_first_requirements(self):
        """return the Requirement of the first hierarchical level of the Framework"""
        return Requirement.objects.filter(framework=self, parent__parent__isnull=True).order_by('order')


class OrganizationManager(models.Manager):
    def get_by_natural_key(self, name):
        return self.get(name=name)


class Organization(models.Model):
    """
    Organization class is a representation of a company, a division of company, an administration...
    The Organization may answer to one or several Framework.
    """
    objects = OrganizationManager()
    name = models.CharField(max_length=256, unique=True)
    administrative_id = models.CharField(max_length=256, blank=True)
    description = models.TextField(max_length=4096, blank=True)
    applicable_frameworks = models.ManyToManyField(Framework, blank=True)
    attachment = models.ManyToManyField('Attachment', blank=True, related_name='organizations')

    class Meta:
        ordering = ['name']

    def __str__(self):
        return str(self.name)

    def natural_key(self):
        return (self.name,)

    @staticmethod
    def get_absolute_url():
        """return the absolute URL for Forms, could probably do better"""
        return reverse('conformity:organization_index')

    def get_frameworks(self):
        """return all Framework applicable to the Organization"""
        return self.applicable_frameworks.all()

    def get_framework_conformity_links(self):
        """One canonical root link per applied framework; never choose an ambiguous root."""
        roots = getattr(self, 'prefetched_conformity_roots', None)
        if roots is None:
            roots = Conformity.objects.roots().filter(organization_id=self.pk).select_related('requirement')
        by_framework = {}
        for root in roots:
            framework_id = root.requirement.framework_id
            by_framework[framework_id] = root if framework_id not in by_framework else None
        return [
            {'framework': framework, 'root': by_framework.get(framework.pk)}
            for framework in self.get_frameworks()
        ]

    def remove_conformity(self, framework):
        """Explicitly remove a framework and its assessments."""
        from .services.conformities import unapply_framework
        unapply_framework(self, framework)

    def add_conformity(self, framework):
        """Explicitly apply a framework and create missing assessments."""
        from .services.conformities import apply_framework
        apply_framework(self, framework)


class RequirementQuerySet(models.QuerySet):
    """Common requirement queries used by framework views and services."""

    def for_framework(self, framework):
        return self.filter(framework=framework)

    def roots(self):
        return self.filter(parent__isnull=True)

    def in_tree_order(self):
        return self.order_by('tree_id', 'lft')

    def with_tree_relations(self):
        return self.select_related('framework').prefetch_related('children')


class RequirementManager(models.Manager.from_queryset(RequirementQuerySet)):
    def get_by_natural_key(self, name):
        return self.get(name=name)


class Requirement(MPTTModel):
    """
    A Requirement is a precise requirement.
    Requirement can be hierarchical in order to form a collection of Requirement, aka Framework.
    A Requirement is not representing the conformity level, see Conformity class.
    """
    objects = RequirementManager()
    code = models.CharField(max_length=10, blank=True)
    name = models.CharField(max_length=255, blank=True, unique=True)
    order = models.IntegerField(default=1)
    framework = models.ForeignKey(Framework, on_delete=models.CASCADE, related_name='requirements')
    parent = TreeForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='children')
    title = models.CharField(max_length=256, blank=True)
    description = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['framework', 'code'],
                condition=Q(parent__isnull=True),
                name='uq_req_root_code',
            ),
            models.UniqueConstraint(
                fields=['framework', 'parent', 'code'],
                condition=Q(parent__isnull=False),
                name='uq_req_sibling_code',
            ),
        ]

    class MPTTMeta:
        order_insertion_by = ['order']

    def __str__(self):
        return str(self.name) + ": " + str(self.title)

    def natural_key(self):
        return (self.name,)

    natural_key.dependencies = ['conformity.framework']

    def get_parent(self):
        return self.get_ancestors().last()

    @property
    def full_path(self):
        """Display the mnemonic requirement codes without falling back to long names."""
        return "-".join(node.code for node in (*self.get_ancestors(), self) if node.code)

    @property
    def has_children(self):
        return self.children.exists()


class ConformityQuerySet(models.QuerySet):
    """Common conformity queries for the dashboard and framework views."""

    def update(self, **kwargs):
        if {'organization', 'organization_id', 'requirement', 'requirement_id'} & kwargs.keys():
            raise ValidationError("Move conformities through individual model saves.")
        if 'applicable' not in kwargs:
            return super().update(**kwargs)
        if not isinstance(kwargs['applicable'], bool) or any(
                hasattr(value, 'resolve_expression') for value in kwargs.values()):
            raise ValidationError("Applicability updates require literal values.")
        with transaction.atomic(using=self.db):
            items = list(self.order_by('organization_id', 'requirement__level', 'pk'))
            for item in items:
                for field, value in kwargs.items():
                    setattr(item, field, value)
                item.save(using=self.db, update_fields=list(kwargs))
            return len(items)

    def bulk_create(self, objs, **kwargs):
        raise ValidationError("Create conformities individually to enforce applicability.")

    def bulk_update(self, objs, fields, batch_size=None):
        if {'applicable', 'organization', 'organization_id', 'requirement', 'requirement_id'} & set(fields):
            raise ValidationError("Save applicability and conformity identity individually.")
        return super().bulk_update(objs, fields, batch_size=batch_size)

    def applicable(self):
        return self.filter(applicable=True)

    def for_organization(self, organization):
        return self.filter(organization=organization)

    def for_framework(self, framework):
        return self.filter(requirement__framework=framework)

    def roots(self):
        return self.filter(requirement__level=0)

    def with_related(self):
        return self.select_related('organization', 'requirement__framework')


class ConformityManager(models.Manager.from_queryset(ConformityQuerySet)):
    def get_by_natural_key(self, organization_name, requirement_name):
        return self.get(
            organization__name=organization_name,
            requirement__name=requirement_name,
        )


class Conformity(models.Model):
    """
    Conformity represent the conformity of an Organization to a Requirement.
    Value are automatically update for parent requirement conformity
    """

    class StatusJustification(models.TextChoices):
        EXPERT = 'EXPT', _('From expert statement')
        CONTROL = 'CTRL', _('From successful control')
        ACTION = 'ACT', _('From completed action')
        FINDING = 'FIN', _('From an audit finding')
        CONFORMITY = 'CONF', _('From conformity aggregation')

    objects = ConformityManager()
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, related_name='conformities')
    requirement = models.ForeignKey(Requirement, on_delete=models.CASCADE, related_name='conformities')
    applicable = models.BooleanField(default=True)
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    comment = models.TextField(max_length=4096, blank=True)
    status = models.IntegerField(default=None, validators=[MinValueValidator(0), MaxValueValidator(100)], null=True, blank=True)
    status_last_update = models.DateTimeField(null=True, blank=True)
    status_justification = models.CharField(
        max_length=4,
        choices=StatusJustification.choices,
        default=StatusJustification.EXPERT,
        blank=True,
    )

    class Meta:
        ordering = ['organization', 'requirement__framework', 'requirement__tree_id', 'requirement__lft']
        verbose_name = 'conformity'
        verbose_name_plural = 'conformities'
        constraints = [
            models.UniqueConstraint(fields=['organization', 'requirement'], name='uq_conformity_org_req'),
            models.CheckConstraint(
                condition=Q(status__isnull=True) | (Q(status__gte=0) & Q(status__lte=100)),
                name='chk_conformity_status_0_100',
            ),
        ]

    def __str__(self):
        return "[" + str(self.organization) + "] " + str(self.requirement)

    def natural_key(self):
        return (
            self.organization.name if self.organization_id else None,
            self.requirement.name,
        )

    natural_key.dependencies = ['conformity.framework', 'conformity.requirement', 'conformity.organization']

    def clean(self):
        super().clean()
        from .services.conformities import has_non_applicable_ancestor
        if self.pk and type(self).objects.filter(pk=self.pk).exclude(
                organization_id=self.organization_id, requirement_id=self.requirement_id).exists():
            raise ValidationError("An existing conformity cannot be moved; create a new assessment instead.")
        if self.applicable and self.requirement_id and has_non_applicable_ancestor(self):
            raise ValidationError({'applicable': "An ancestor is not applicable. Reactivate it first."})

    def save(self, *args, **kwargs):
        """Keep applicability consistent for forms, admin, imports and direct saves."""
        from .services.conformities import (
            exclude_descendants, has_non_applicable_ancestor, lock_applicability_scope,
            recompute_parent_chain,
        )
        using = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        fields = kwargs.get('update_fields')
        if fields is not None and not {'applicable', 'organization', 'organization_id',
                                      'requirement', 'requirement_id'} & set(fields):
            return super().save(*args, **kwargs)
        with transaction.atomic(using=using):
            lock_applicability_scope(self, using)
            previous = type(self).objects.using(using).filter(pk=self.pk).values(
                'applicable', 'organization_id', 'requirement_id',
            ).first() if self.pk else None
            if previous and (previous['organization_id'] != self.organization_id
                             or previous['requirement_id'] != self.requirement_id):
                raise ValidationError("An existing conformity cannot be moved; create a new assessment instead.")
            if self.applicable and has_non_applicable_ancestor(self, using=using):
                if previous is None:
                    self.applicable = False
                else:
                    raise ValidationError({'applicable': "An ancestor is not applicable. Reactivate it first."})
            super().save(*args, **kwargs)
            if not self.applicable:
                exclude_descendants(self, using=using)
            if (previous is not None and previous['applicable'] != self.applicable
                    or previous is None and not self.applicable):
                recompute_parent_chain(self, applicability_changed=True, using=using)

    def get_leaf(self):
        """Return all descendant leaves, excluding the current conformity."""
        return [
            node for node in self.get_descendants().select_related('requirement')
            if node.requirement.is_leaf_node()
        ]

    def get_completeness(self):
        """Return evaluated applicable leaf coverage, or None when not applicable."""
        if not self.applicable:
            return None
        terminal_nodes = [self] if self.requirement.is_leaf_node() else self.get_leaf()
        leaves = [node for node in terminal_nodes if node.applicable]
        if not leaves:
            return None

        complete = sum(1 for conformity in leaves if conformity.status is not None)
        return round((complete / len(leaves)) * 100)

    def get_absolute_url(self):
        """Canonical individual conformity detail, including after Save."""
        return reverse('conformity:conformity_detail', kwargs={'pk': self.pk})

    def get_descendants(self):
        """Return all children Conformity based on Requirement hierarchy"""
        return (Conformity.objects
                .filter(organization=self.organization,
                        requirement__in=self.requirement.get_descendants()))

    def get_children(self):
        """Return all children Conformity based on Requirement hierarchy"""
        return (Conformity.objects
                .filter(organization=self.organization,
                        requirement__in=self.requirement.get_children()))
    def get_parent(self):
        """Return the parent Conformity based on Requirement hierarchy"""
        req_parent = self.requirement.get_parent()
        if not req_parent:
            return None
        return (Conformity.objects
                .filter(organization=self.organization, requirement=req_parent)
                .first())

    def get_action(self):
        """Return the list of Action associated with this Conformity"""
        return Action.objects.filter(associated_conformity=self.id).filter(active=True)

    def get_control(self):
        """Return the list of Control associated with this Conformity"""
        return Control.objects.filter(conformity=self.id)

    def get_related(self,*,include_actions: bool = True,include_controls: bool = True,
            only_active: bool = False,negative_only: bool = False,
            sort: Literal["type_then_title", "recent_first", "alpha"] = "type_then_title",
            ) -> List[Tuple[Literal["action", "control", "controlpoint"], object]]:
        """
        Return a flat list of (kind, instance).

        Modes:
          - Default (negative_only=False):
              * 'action'  -> all actions (optionally filtered by only_active -> active=True)
              * 'control' -> Control objects (no 'active' notion)
          - Negative evidence (negative_only=True):
              * 'action'       -> actions IN PROGRESS (non-terminated)
              * 'controlpoint' -> current-period ControlPoints with NEGATIVE result (NONCOMPLIANT)
                (If you consider MISSED as negative too, add it in the status filter below.)

        Notes:
          - 'only_active' affects Actions only in the default mode.
          - Sorting tries to do something sensible across mixed kinds.
        """
        if negative_only:
            items = self._get_negative_related(include_actions, include_controls)
        else:
            items = self._get_related(include_actions, include_controls, only_active)
        return self._sort_related(items, sort)

    def _get_related(self, include_actions, include_controls, only_active):
        items = []
        if include_actions:
            actions = self.actions.filter(active=True) if only_active else self.actions.all()
            items.extend(("action", action) for action in actions)
        if include_controls:
            items.extend(("control", control) for control in self.get_control())
        return items

    def _get_negative_related(self, include_actions, include_controls):
        items = []
        if include_actions:
            statuses = [
                Action.Status.ANALYSING, Action.Status.PLANNING,
                Action.Status.IMPLEMENTING, Action.Status.CONTROLLING,
            ]
            items.extend(("action", action) for action in self.actions.filter(status__in=statuses))
        if include_controls:
            today = date.today()
            statuses = [
                ControlPoint.Status.NONCOMPLIANT, ControlPoint.Status.MISSED,
                ControlPoint.Status.SCHEDULED, ControlPoint.Status.TOBEEVALUATED,
            ]
            points = ControlPoint.objects.filter(
                control__conformity=self,
                period_start_date__lte=today,
                period_end_date__gte=today,
                status__in=statuses,
            )
            items.extend(("controlpoint", point) for point in points)
        return items

    @staticmethod
    def _related_label(obj):
        return (
            getattr(obj, "title", None)
            or getattr(obj, "name", None)
            or getattr(obj, "short_description", None)
            or str(obj)
        )

    @classmethod
    def _sort_related(cls, items, sort):
        if sort == "type_then_title":
            order_kind = {"action": 0, "control": 1, "controlpoint": 2}
            items.sort(key=lambda item: (order_kind.get(item[0], 99), cls._related_label(item[1])))
        elif sort == "recent_first":
            items.sort(
                key=lambda item: (
                    getattr(item[1], "update_date", None)
                    or getattr(item[1], "period_end_date", None)
                    or date.min,
                    cls._related_label(item[1]),
                ),
                reverse=True,
            )
        elif sort == "alpha":
            items.sort(key=lambda item: cls._related_label(item[1]))
        return items

    def update_responsible(self):
        """Update the responsible in the descendants when added"""
        from .services.audit import update_with_audit
        update_with_audit(Conformity.objects.filter(
            organization=self.organization,
            requirement__in=self.requirement.get_descendants()
        ), responsible=self.responsible)

    def update_status(self):
        """Update this node's conformity status and propagate update to its parent."""
        from .services.conformities import recompute_parent_chain
        recompute_parent_chain(self)

    def update_applicable(self):
        """Persist explicit applicability; N/A cascades, reactivation does not."""
        from .services.conformities import propagate_applicable_and_comment
        propagate_applicable_and_comment(self, self.applicable)

    def set_status_from(self, value: int, justification: "Conformity.StatusJustification"):
        """Single point to update status + provenance + timestamp."""
        # Re-read applicability under the same lock as explicit changes.
        from .services.conformities import has_non_applicable_ancestor, lock_applicability_scope
        using = self._state.db or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            lock_applicability_scope(self, using)
            current = type(self).objects.using(using).get(pk=self.pk)
            if not current.applicable or has_non_applicable_ancestor(current, using=using):
                return False
            self.status = current.status
            self.status_justification = current.status_justification
            self.applicable = current.applicable
            changed = (self.status != value) or (self.status_justification != justification)
            if not changed:
                return False

            if justification == Conformity.StatusJustification.EXPERT and not self.requirement.is_leaf_node():
                return False

            if justification in [Conformity.StatusJustification.ACTION, Conformity.StatusJustification.CONTROL]:
                negatives_exist = bool(self.get_related(negative_only=True))
                if value == 0 and not negatives_exist:
                    return False
                if value == 100 and negatives_exist:
                    return False

            self.status = value
            self.status_justification = justification
            self.status_last_update = timezone.now()
            self.save(update_fields=['status', 'status_justification', 'status_last_update'])
            return True


class AuditManager(models.Manager):
    def get_by_natural_key(self, organization_name, name, start_date):
        return self.get(
            organization__name=organization_name,
            name=name,
            start_date=start_date,
        )


class Audit(models.Model):
    """
    Audit class represent the auditing event, on an Organization.
    An Audit is a collections of findings.
    """

    class Type(models.TextChoices):
        """ List of the Type of audit """
        INTERNAL = 'INT', _('Internal Audit')
        CUSTOMER = 'CUS', _('Customer Audit')
        AUTHORITY = 'NAT', _('National Authority')
        AUDITOR = 'AUD', _('3rd party auditor')
        OTHER = 'OTHER', _('Other')

    objects = AuditManager()
    name = models.CharField(max_length=256, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    description = models.TextField(max_length=4096, blank=True)
    conclusion = models.TextField(max_length=4096, blank=True)
    auditor = models.CharField(max_length=256)
    audited_frameworks = models.ManyToManyField(Framework, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    report_date = models.DateField(null=True, blank=True)
    type = models.CharField(
        max_length=5,
        choices=Type.choices,
        default=Type.OTHER,
    )
    attachment = models.ManyToManyField('Attachment', blank=True, related_name='audits')

    class Meta:
        ordering = ['-report_date','-start_date']

    def __str__(self):

        date_format='%b %Y'

        if self.report_date:
            display_date = self.report_date.strftime(date_format)
        elif self.start_date:
            display_date = self.start_date.strftime(date_format)
        elif self.end_date:
            display_date = self.end_date.strftime(date_format)
        else:
            display_date = ""

        if self.name :
            return self.name
        else :
            return str(self.auditor) + "/" + str(self.organization) + " (" + display_date + ")"

    def natural_key(self):
        return (self.organization.name, self.name, self.start_date)

    natural_key.dependencies = ['conformity.organization']

    @staticmethod
    def get_absolute_url():
        """return the absolute URL for Forms, could probably do better"""
        return reverse('conformity:audit_index')

    def get_frameworks(self):
        """return all Framework within the Audit scope"""
        return self.audited_frameworks.all()

    @property
    def type_label(self):
        """return the readable version of the Audit Type"""
        return self.Type(self.type).label

    def get_type(self):
        """Keep the existing template and Python API available."""
        return self.type_label

    def get_findings(self):
        """return all the findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id)

    def get_findings_number(self):
        """return the number of findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id).count()

    def get_critical_findings(self):
        """return critical findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id).filter(severity=Finding.Severity.CRITICAL)

    def get_major_findings(self):
        """return major findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id).filter(severity=Finding.Severity.MAJOR)

    def get_minor_findings(self):
        """return minor findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id).filter(severity=Finding.Severity.MINOR)

    def get_observation_findings(self):
        """return observational findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id).filter(severity=Finding.Severity.OBSERVATION)

    def get_positive_findings(self):
        """return positive findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id).filter(severity=Finding.Severity.POSITIVE)

    def get_other_findings(self):
        """return other findings associated to an Audit"""
        return Finding.objects.filter(audit=self.id).filter(severity=Finding.Severity.OTHER)


class FindingManager(models.Manager):
    def get_by_natural_key(self, organization_name, audit_name, audit_start_date, reference):
        return self.get(
            audit__organization__name=organization_name,
            audit__name=audit_name,
            audit__start_date=audit_start_date,
            reference=reference,
        )


class Finding(models.Model):
    """
    Finding class represent the element discover during and Audit.
    """

    class Severity(models.TextChoices):
        """ List of the Type of finding """
        CRITICAL = 'CRT', _('Critical non-conformity')
        MAJOR = 'MAJ', _('Major non-conformity')
        MINOR = 'MIN', _('Minor non-conformity')
        OBSERVATION = 'OBS', _('Opportunity For Improvement')
        POSITIVE = 'POS', _('Positive finding')
        OTHER = 'OTHER', _('Other comment')

    objects = FindingManager()
    name = models.CharField(max_length=256, blank=True)
    short_description = models.CharField(max_length=256)
    description = models.TextField(max_length=4096, blank=True)
    observation = models.TextField(max_length=4096, blank=True)
    recommendation = models.TextField(max_length=4096, blank=True)
    reference = models.TextField(max_length=4096, blank=True)
    audit = models.ForeignKey(Audit, on_delete=models.CASCADE)
    severity = models.CharField(
        max_length=5,
        choices=Severity.choices,
        default=Severity.OBSERVATION,
    )
    archived = models.BooleanField(default=False)
    cvss = models.FloatField('CVSS', blank=True, null=True, default=None)
    cvss_descriptor = models.CharField('CVSS Vector',max_length=256, blank=True)

    class Meta:
        ordering = ['severity']

    def clean(self):
        from .services.finding_assessment import resolve_assessment

        self.cvss, self.severity = resolve_assessment(
            self.cvss_descriptor, self.cvss, self.severity
        )
        super().clean()

    def save(self, *args, **kwargs):
        # Archiving is a technical update, not a reassessment of historical data.
        fields = kwargs.get("update_fields")
        assessment_fields = {"cvss", "cvss_descriptor", "severity"}
        if fields is None or assessment_fields.intersection(fields):
            self.clean()
            if fields is not None:
                kwargs["update_fields"] = set(fields) | assessment_fields
        return super().save(*args, **kwargs)

    def __str__(self):
        return str(self.short_description)

    def natural_key(self):
        return (
            self.audit.organization.name,
            self.audit.name,
            self.audit.start_date,
            self.reference,
        )

    natural_key.dependencies = ['conformity.audit']

    def get_severity(self):
        """return the readable version of the Findings Severity"""
        return self.severity_label

    @property
    def severity_label(self):
        return self.get_severity_display()

    def get_absolute_url(self):
        """return somewhere else when an edit has work"""
        return reverse('conformity:finding_detail', kwargs={'pk': self.id})

    def get_action(self):
        """Return the list of Action associated with this Findings"""
        return Action.objects.filter(associated_findings=self.id)

    def is_active(self) -> bool:
        return (not self.archived) and (self.severity != Finding.Severity.POSITIVE)

    def update_archived(self):
        """
        Keep `archived` consistent with linked Actions, using a single DB query:
        - If there are actions AND none is active -> archived = True
        - Otherwise (no actions OR at least one active) -> archived = False
        Idempotent: only writes when the value actually changes.
        """
        agg = self.actions.aggregate(
            total=Count("pk"),
            active=Count("pk", filter=Q(active=True)),
        )
        total = agg["total"] or 0
        active = agg["active"] or 0

        new_archived = (total > 0 and active == 0)

        if self.archived != new_archived:
            self.archived = new_archived
            self.save(update_fields=["archived"])


class ControlManager(models.Manager):
    def get_by_natural_key(self, organization_name, title):
        return self.get(organization__name=organization_name, title=title)


class Control(models.Model):
    """
    Control class represent the periodic control needed to verify the security and the effectiveness of the security requirement.
    """

    class Frequency(models.IntegerChoices):
        """ List of frequency possible for a control"""
        YEARLY = 1, _('Yearly')
        HALFYEARLY = 2, _('Half-Yearly')
        QUARTERLY = 4, _('Quarterly')
        BIMONTHLY = 6, _('Bimonthly')
        MONTHLY = 12, _('Monthly')

    class Level(models.IntegerChoices):
        """ List of control level possible for a control """
        FIRST = 1, _('1st level')
        SECOND = 2, _('2nd level')

    objects = ControlManager()
    title = models.CharField(max_length=256)
    description = models.TextField(max_length=4096, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, blank=True, null=True)
    conformity = models.ManyToManyField(Conformity, blank=True, related_name="controls")
    control = models.ManyToManyField('self', blank=True)
    frequency = models.IntegerField(
        choices=Frequency.choices,
        default=Frequency.YEARLY,
    )
    level = models.IntegerField(
        choices=Level.choices,
        default=Level.FIRST,
    )

    class Meta:
        ordering = ['level','frequency','title']

    def __str__(self):
        return "[" + str(self.organization) + "] " + str(self.title)

    def natural_key(self):
        return (self.organization.name if self.organization_id else None, self.title)

    natural_key.dependencies = ['conformity.organization']

    @staticmethod
    def get_absolute_url():
        """return the absolute URL for Forms, could probably do better"""
        return reverse('conformity:control_index')

    def save(self, *args, **kwargs):
        with transaction.atomic(using=kwargs.get('using') or self._state.db):
            return super().save(*args, **kwargs)

    @staticmethod
    def controlpoint_bootstrap(instance, *, resize_current=True):
        from .services.controls import generate_controlpoints
        generate_controlpoints(instance, today=date.today(), resize_current=resize_current)


    def get_controlpoint(self):
        """Return all control point based on this control"""
        return ControlPoint.objects.filter(control=self).order_by('period_start_date')


class ControlPointManager(models.Manager):
    def get_by_natural_key(self, organization_name, control_title, start_date, end_date):
        return self.get(
            control__organization__name=organization_name,
            control__title=control_title,
            period_start_date=start_date,
            period_end_date=end_date,
        )


class ControlPoint(models.Model):
    """
    A control point is a specific point of verification of a periodic Control.
    """

    class Status(models.TextChoices):
        """ List of status possible for a ControlPoint"""
        SCHEDULED = 'SCHD', _('Scheduled')
        TOBEEVALUATED = 'TOBE', _('To evaluate')
        COMPLIANT = 'OK', _('Compliant')
        NONCOMPLIANT = 'NOK', _('Non-Compliant')
        MISSED = 'MISS', _('Missed')

    objects = ControlPointManager()
    control = models.ForeignKey(Control, on_delete=models.CASCADE, null=True, blank=True)
    control_date = models.DateTimeField(blank=True, null=True)
    control_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    period_start_date = models.DateField()
    period_end_date = models.DateField()
    status = models.CharField(choices=Status.choices, max_length=4, default=Status.SCHEDULED)
    comment = models.TextField(max_length=4096, blank=True)
    attachment = models.ManyToManyField('Attachment', blank=True, related_name='ControlPoint')

    class Meta:
        ordering = ['period_end_date']

    def natural_key(self):
        if self.control_id is None:
            return (None, None, self.period_start_date, self.period_end_date)
        return (
            self.control.organization.name,
            self.control.title,
            self.period_start_date,
            self.period_end_date,
        )

    natural_key.dependencies = ['conformity.control']

    @staticmethod
    def get_absolute_url():
        """return the absolute URL for Forms, could probably do better"""
        return reverse('conformity:control_index')

    @staticmethod
    def update_status(instance):
        if instance.status != ControlPoint.Status.COMPLIANT and instance.status != ControlPoint.Status.NONCOMPLIANT:
            today = date.today()
            if instance.period_end_date < today:
                instance.status = ControlPoint.Status.MISSED
            elif instance.period_start_date <= today <= instance.period_end_date:
                instance.status = ControlPoint.Status.TOBEEVALUATED
            else:
                instance.status = ControlPoint.Status.SCHEDULED

    def __str__(self):
        return "[" + str(self.control.organization) + "] " + self.control.title + " (" \
            + self.period_start_date.strftime('%b-%Y') + "⇒" \
            + self.period_end_date.strftime('%b-%Y') + ")"

    def get_action(self):
        """Return the list of Action associated with this Findings"""
        return Action.objects.filter(associated_controlPoints=self)

    def is_current_period(self, when: date | None = None) -> bool:
        when = when or date.today()
        return self.period_start_date <= when <= self.period_end_date

    def is_final_status(self) -> bool:
        return self.status in (ControlPoint.Status.COMPLIANT, ControlPoint.Status.NONCOMPLIANT)


class ActionManager(models.Manager):
    def get_by_natural_key(self, organization_name, title):
        return self.get(organization__name=organization_name, title=title)


class Action(models.Model):
    """
    Action class represent the actions taken by the Organization to improve security.
    """

    class Status(models.TextChoices):
        """ List of possible Status for an action """
        ANALYSING = '1', _('Analysing')
        PLANNING = '2', _('Planning')
        IMPLEMENTING = '3', _('Implementing')
        CONTROLLING = '4', _('Controlling')
        ENDED = '5', _('Closed')
        """MISC status"""
        FROZEN = '7', _('Frozen')
        CANCELED = '9', _('Canceled')

    class Priority(models.IntegerChoices):
        """Business priority, from most important (1) to least important (5)."""
        PRIORITY_1 = 1, _('Priority 1')
        PRIORITY_2 = 2, _('Priority 2')
        PRIORITY_3 = 3, _('Priority 3')
        PRIORITY_4 = 4, _('Priority 4')
        PRIORITY_5 = 5, _('Priority 5')

    PRIORITY_REQUIRED_STATUSES = frozenset({
        Status.PLANNING,
        Status.IMPLEMENTING,
        Status.CONTROLLING,
    })

    ' Generic'
    objects = ActionManager()
    title = models.CharField(max_length=256)
    create_date = models.DateField(default=timezone.now)
    update_date = models.DateField(default=timezone.now)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    status = models.CharField(
        max_length=5,
        choices=Status.choices,
        default=Status.ANALYSING,
    )
    status_comment = models.TextField(max_length=4096, blank=True)
    reference = models.URLField(blank=True)
    active = models.BooleanField(default=True)

    ' Analyse Phase'
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, null=True, blank=True)
    description = models.TextField(max_length=4096, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, blank=True, null=True)
    associated_conformity = models.ManyToManyField(Conformity, blank=True, related_name='actions')
    associated_findings = models.ManyToManyField(Finding, blank=True, related_name='actions')
    associated_controlPoints = models.ManyToManyField(ControlPoint, blank=True, related_name='actions')

    ' PLAN phase'
    plan_start_date = models.DateField(null=True, blank=True)
    plan_end_date = models.DateField(null=True, blank=True)
    plan_comment = models.TextField(max_length=4096, blank=True)

    ' IMPLEMENT Phase'
    implement_start_date = models.DateField(null=True, blank=True)
    implement_end_date = models.DateField(null=True, blank=True)
    implement_status = models.IntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    implement_comment = models.TextField(max_length=4096, blank=True)

    ' CONTROL Phase'
    control_date = models.DateField(null=True, blank=True)
    control_comment = models.TextField(max_length=4096, blank=True)
    control_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                     null=True, blank=True, related_name='controller')

    class Meta :
        ordering = ['status', '-update_date']

    def __str__(self):
        return "[" + str(self.organization) + "] " + str(self.title)

    def natural_key(self):
        return (self.organization.name if self.organization_id else None, self.title)

    natural_key.dependencies = ['conformity.organization']

    @staticmethod
    def get_absolute_url():
        """return the absolute URL for Forms, could probably do better"""
        return reverse('conformity:action_index')

    def get_associated(self):
        conformities = list(self.associated_conformity.all())
        findings = list(self.associated_findings.all())
        control_points = list(self.associated_controlPoints.all())

        return conformities + findings + control_points


    def is_in_progress(self) -> bool:
        return self.status in (
            Action.Status.ANALYSING,
            Action.Status.PLANNING,
            Action.Status.IMPLEMENTING,
            Action.Status.CONTROLLING,
        )

    def is_completed(self) -> bool:
        return self.status == Action.Status.ENDED

    def validate_priority_transition(self, update_fields=None):
        """Enforce priority when an Action leaves Analysis for the active workflow."""
        previous = None
        if self.pk:
            previous = (
                Action.objects
                .filter(pk=self.pk)
                .values('status', 'priority')
                .first()
            )

        effective_status = self.status
        effective_priority = self.priority
        if previous is not None and update_fields is not None:
            if 'status' not in update_fields:
                effective_status = previous['status']
            if 'priority' not in update_fields:
                effective_priority = previous['priority']

        try:
            cleaned_priority = self._meta.get_field('priority').clean(
                effective_priority,
                self,
            )
        except ValidationError as exc:
            raise ValidationError({'priority': exc}) from exc

        if update_fields is None or 'priority' in update_fields:
            self.priority = cleaned_priority

        # New objects have not transitioned from Analysis. This preserves
        # compatibility with existing paths that create non-Analysis Actions
        # directly, while transition validation still applies to persisted rows.
        if previous is None:
            return

        if (
            previous['status'] == Action.Status.ANALYSING
            and effective_status in Action.PRIORITY_REQUIRED_STATUSES
            and cleaned_priority is None
        ):
            raise ValidationError({
                'priority': _('Priority is required before leaving the Analysis phase.')
            })

        # Legacy rows that were already outside Analysis with NULL priority stay
        # editable. Once a priority has been established, it cannot be cleared
        # while the Action remains in an active post-Analysis workflow state.
        if (
            previous['priority'] is not None
            and cleaned_priority is None
            and effective_status in Action.PRIORITY_REQUIRED_STATUSES
        ):
            raise ValidationError({
                'priority': _('Priority is required in post-Analysis workflow states.')
            })

    def clean(self):
        super().clean()
        self.validate_priority_transition()

    def save(self, *args, **kwargs):
        """ On save, update timestamps """
        self.validate_priority_transition(update_fields=kwargs.get('update_fields'))
        if not self.id:
            self.create_date = timezone.now()
        self.update_date = timezone.now()

        """Update active flag depending on status."""
        if self.status in [Action.Status.FROZEN, Action.Status.ENDED, Action.Status.CANCELED]:
            self.active = False
        else :
            self.active = True

        return super(Action, self).save(*args, **kwargs)


class Attachment(models.Model):
    file = models.FileField(upload_to='attachments/')
    comment = models.TextField(max_length=4096, blank=True)
    mime_type = models.CharField(max_length=255, blank=True)
    sha256 = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    create_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-create_date', 'file']

    def __str__(self):
        return self.file.name.rsplit("/", 1)[-1]

    def clean(self):
        super().clean()
        if self.file and (self._state.adding or not self.file._committed or not self.sha256):
            from .validators import validate_attachment
            self.mime_type, self.sha256 = validate_attachment(self.file)

    def save(self, *args, **kwargs):
        # Enforce the upload policy for every Attachment persistence path,
        # including direct ORM creation outside ModelForms.
        self.full_clean()
        if kwargs.get("update_fields") is not None and "file" in kwargs["update_fields"]:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"mime_type", "sha256"}
        return super().save(*args, **kwargs)

    @classmethod
    def get_or_create_for_upload(cls, uploaded_file):
        """Validate an upload and reuse an existing identical attachment when possible."""
        from .validators import validate_attachment

        mime_type, checksum = validate_attachment(uploaded_file)
        existing = cls.objects.filter(sha256=checksum).first()
        if existing:
            return existing, False

        attachment = cls(file=uploaded_file, mime_type=mime_type, sha256=checksum)
        attachment.save()
        return attachment, True

    def calculate_checksum_and_merge(self):
        """Calculate a missing checksum and merge this attachment into an existing duplicate."""
        if self.sha256:
            return self, False

        from .validators import validate_attachment

        mime_type, checksum = validate_attachment(self.file)
        existing = type(self).objects.filter(sha256=checksum).exclude(pk=self.pk).first()
        if not existing:
            self.mime_type = mime_type
            self.sha256 = checksum
            self.save(update_fields=['mime_type', 'sha256'])
            return self, False

        for relation in self._meta.related_objects:
            if not relation.many_to_many:
                continue
            source_manager = getattr(self, relation.get_accessor_name())
            target_manager = getattr(existing, relation.get_accessor_name())
            target_manager.add(*source_manager.all())

        duplicate_file = self.file
        self.delete()
        duplicate_file.delete(save=False)
        return existing, True



class Indicator (models.Model):
    """ Indicator used to measure risk level or performance """

    class Frequency(models.IntegerChoices):
        """ List of frequency possible for a control or an indicator"""
        YEARLY = 1, _('Yearly')
        HALFYEARLY = 2, _('Half-Yearly')
        QUARTERLY = 4, _('Quarterly')
        BIMONTHLY = 6, _('Bimonthly')
        MONTHLY = 12, _('Monthly')

    name = models.CharField(max_length=256)
    goal = models.TextField(max_length=4096, blank=True)
    source = models.TextField(max_length=4096, blank=True)
    formula = models.TextField(max_length=4096, blank=True)
    worst = models.IntegerField(default=0)
    best = models.IntegerField(default=100)
    warning = models.IntegerField(default=80)
    critical = models.IntegerField(default=20)
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, blank=True, null=True)
    conformity = models.ManyToManyField(Conformity, blank=True)
    frequency = models.IntegerField(
        choices=Frequency.choices,
        default=Frequency.QUARTERLY,
    )

    @staticmethod
    def get_absolute_url():
        """return the absolute URL for Forms, could probably do better"""
        return reverse('conformity:indicator_index')

    @property
    def value_bounds(self):
        """Inclusive numeric bounds, also for indicators where lower is better."""
        return min(self.worst, self.best), max(self.worst, self.best)

    @property
    def direction_label(self):
        """Human-readable direction of improvement for the indicator."""
        if self.best > self.worst:
            return _('Higher is better')
        if self.best < self.worst:
            return _('Lower is better')
        return _('Invalid scale')

    @property
    def threshold_ranges(self):
        """Inclusive integer ranges matching IndicatorPoint.status_update()."""
        ascending = self.worst < self.critical < self.warning < self.best
        descending = self.worst > self.critical > self.warning > self.best
        if ascending:
            ranges = (
                (_('Critical'), 'text-danger', self.worst, self.critical),
                (_('Warning'), 'text-warning', self.critical + 1, self.warning),
                (_('Compliant'), 'text-success', self.warning + 1, self.best),
            )
        elif descending:
            ranges = (
                (_('Critical'), 'text-danger', self.worst, self.critical),
                (_('Warning'), 'text-warning', self.critical - 1, self.warning),
                (_('Compliant'), 'text-success', self.warning - 1, self.best),
            )
        else:
            return ()

        return tuple(
            {'label': label, 'css_class': css_class, 'start': start, 'end': end}
            for label, css_class, start, end in ranges
        )

    def validate_thresholds(self):
        """Validate one monotonic threshold scale from worst to best.

        The outer bounds must differ so the scale has a direction. Thresholds
        are strictly ordered so every status band is reachable and the UI
        cannot display overlapping ranges.
        """
        field_names = ('worst', 'critical', 'warning', 'best')
        cleaned = {}
        field_errors = {}
        for field_name in field_names:
            try:
                cleaned[field_name] = self._meta.get_field(field_name).clean(
                    getattr(self, field_name), self
                )
            except ValidationError as exc:
                field_errors[field_name] = exc

        if field_errors:
            raise ValidationError(field_errors)

        for field_name, value in cleaned.items():
            setattr(self, field_name, value)

        if self.worst == self.best:
            raise ValidationError({
                'best': ValidationError(
                    _('Best must differ from worst to define the scale direction.'),
                    code='equal_bounds',
                ),
            })

        if self.best > self.worst:
            valid = self.worst < self.critical < self.warning < self.best
            expected = 'worst < critical < warning < best'
        else:
            valid = self.worst > self.critical > self.warning > self.best
            expected = 'worst > critical > warning > best'

        if not valid:
            error = ValidationError(
                _('Thresholds must follow %(expected)s.'),
                code='invalid_threshold_order',
                params={'expected': expected},
            )
            raise ValidationError({'critical': error, 'warning': error})

    def clean(self):
        super().clean()
        self.validate_thresholds()

    def save(self, *args, **kwargs):
        # ModelForm/admin call clean(); direct model writes need the same guard.
        self.validate_thresholds()
        with transaction.atomic(using=kwargs.get('using') or self._state.db):
            return super().save(*args, **kwargs)

    def indicator_point_init(self, *, resize_current=True):
        from .services.indicators import generate_indicatorpoints

        generate_indicatorpoints(self, resize_current=resize_current)

    def get_current_point(self):
        today = timezone.localdate()
        return (
            IndicatorPoint.objects
            .filter(indicator=self, period_start_date__lte=today, period_end_date__gte=today)
            .first()
        )


class IndicatorPoint(models.Model):
    """ Measurement point of an Indicator """

    class Status(models.TextChoices):
        """ List of status possible for a IndicatorPoint"""
        SCHEDULED = 'SCHD', _('Scheduled')
        TOBEEVALUATED = 'TOBE', _('To evaluate')
        COMPLIANT = 'OK', _('Compliant')
        WARNING = 'WARN', _('Warning')
        CRITICAL = 'CRIT', _('Critical')
        MISSED = 'MISS', _('Missed')

    indicator = models.ForeignKey(Indicator, on_delete=models.CASCADE, null=True, blank=True)
    control_date = models.DateTimeField(blank=True, null=True)
    control_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    period_start_date = models.DateField()
    period_end_date = models.DateField()
    status = models.CharField(choices=Status.choices, max_length=4, default=Status.SCHEDULED)
    comment = models.TextField(max_length=4096, blank=True)
    value = models.IntegerField(null=True)
    attachment = models.ManyToManyField('Attachment', blank=True, related_name='IndicatorPoint')

    @staticmethod
    def get_absolute_url():
        """return the absolute URL for Forms, could probably do better"""
        return reverse('conformity:indicator_index')

    @property
    def can_evaluate(self):
        return self.value is None and (
            self.status == self.Status.TOBEEVALUATED
            or (self.status == self.Status.SCHEDULED
                and self.period_start_date is not None and self.period_end_date is not None
                and self.period_start_date <= timezone.localdate() <= self.period_end_date)
        )

    def measurement_changed(self):
        if self._state.adding:
            return True
        previous = type(self).objects.filter(pk=self.pk).values_list('value', 'indicator_id').first()
        return previous != (self.value, self.indicator_id)

    def validate_value_bounds(self):
        if self.value is None or not self.measurement_changed():
            # Historical measurements are not validated against newer thresholds.
            return
        try:
            self.value = self._meta.get_field('value').clean(self.value, self)
        except ValidationError as exc:
            raise ValidationError({'value': exc}) from exc
        if self.indicator_id is None:
            raise ValidationError({'value': _('A measurement requires an indicator.')})
        lower, upper = self.indicator.value_bounds
        if not lower <= self.value <= upper:
            raise ValidationError({'value': ValidationError(
                _('Enter a value between %(lower)s and %(upper)s (inclusive).'),
                code='out_of_bounds', params={'lower': lower, 'upper': upper},
            )})

    def clean(self):
        super().clean()
        self.validate_value_bounds()

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None):
        # Validate and derive status before auditlog's pre_save receiver.
        if update_fields is not None:
            update_fields = set(update_fields)
        changed = (update_fields is None or bool(update_fields & {'value', 'indicator', 'indicator_id'})) and self.measurement_changed()
        if changed:
            self.validate_value_bounds()
            if self.value is None and not self._state.adding:
                today = timezone.localdate()
                self.status = (self.Status.MISSED if self.period_end_date < today else
                               self.Status.TOBEEVALUATED if self.period_start_date <= today else self.Status.SCHEDULED)
            else:
                self.status_update()
            if update_fields is not None:
                update_fields.add('status')
        return super().save(
            force_insert=force_insert, force_update=force_update,
            using=using, update_fields=update_fields,
        )

    def status_update(self):
        """Update the status according to the indicator thresholds."""
        if self.value is None or self.indicator_id is None:
            return

        if self.indicator.best > self.indicator.worst :
            if self.indicator.best >= self.value > self.indicator.warning :
                self.status = IndicatorPoint.Status.COMPLIANT
            elif self.indicator.warning >= self.value > self.indicator.critical :
                self.status = IndicatorPoint.Status.WARNING
            elif self.indicator.critical >= self.value >= self.indicator.worst :
                self.status = IndicatorPoint.Status.CRITICAL
            else:
                self.status = IndicatorPoint.Status.MISSED

        elif self.indicator.best < self.indicator.worst :
            if self.indicator.best <= self.value < self.indicator.warning :
                self.status = IndicatorPoint.Status.COMPLIANT
            elif self.indicator.warning <= self.value < self.indicator.critical :
                self.status = IndicatorPoint.Status.WARNING
            elif self.indicator.critical <= self.value <= self.indicator.worst :
                self.status = IndicatorPoint.Status.CRITICAL
            else:
                self.status = IndicatorPoint.Status.MISSED

        else:
            self.status = IndicatorPoint.Status.MISSED
