"""
View of the Conformity Module
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, F, Max, OuterRef, Prefetch, Q, Subquery
from django.views.generic import DetailView, ListView, TemplateView
from django.views.generic.edit import UpdateView, CreateView
from django_filters import FilterSet
from django_filters.views import FilterView
from constance import config as constance_config
from django_tables2.views import SingleTableMixin
from django.utils import timezone
from auditlog.models import LogEntry
from import_export.formats import base_formats
from import_export.resources import ModelResource
from mptt.templatetags.mptt_tags import cache_tree_children

from .filterset import ActionFilter, ControlFilter, ControlPointFilter, FrameworkFilter, OrganizationFilter, \
    ConformityFilter, AuditFilter, FindingFilter, IndicatorFilter, AttachmentFilter, AuditLogFilter
from .forms import ConformityForm, AuditForm, FindingForm, ActionForm, OrganizationForm, ControlForm, ControlPointForm, \
    IndicatorForm, IndicatorPointForm, ConformityReviewParametersForm
from .models import Organization, Framework, Conformity, Audit, Action, Finding, Control, ControlPoint, Attachment, \
    Requirement, Indicator, IndicatorPoint
from .resources import ActionResource, AttachmentResource, AuditLogResource, AuditResource, ConformityResource, ControlPointResource, ControlResource, FindingResource, FrameworkResource, IndicatorResource, OrganizationResource
from .tables import ActionTable, AttachmentTable, AuditLogTable, AuditTable, ConformityTable, ControlTable, ControlPointTable, FindingTable, FrameworkTable, OrganizationTable
from .services.attachments import unlink_attachment
from .services.conformity_associations import associated_queryset, association_tooltip
from .services.conformity_tree import build_conformity_tree
from .services.conformity_index import populate_index_counts
from .services.control_index import populate_control_paths
from urllib.parse import urlencode
from datetime import timedelta, timezone as datetime_timezone
from django.utils.dateparse import parse_datetime
from django.urls import reverse

from django.views import View
from django.http import FileResponse, HttpResponse, Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect
import os

class SaveStayMixin:
    """Redirect back to the edit form when Save & Stay is requested."""

    stay_url_name = None

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.request.POST.get("action") == "save_stay":
            return redirect(self.stay_url_name, self.object.pk)
        return response


class RichTableMixin(SingleTableMixin):
    """Common pagination policy and result counts for filtered rich tables."""

    def get_paginate_by(self, table_data):
        return constance_config.TABLE_PAGE_SIZE

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        table = context.get("table")
        if table is not None and getattr(table, "paginator", None) is not None:
            context["result_total_count"] = table.paginator.count
            context["result_visible_count"] = len(table.page.object_list)
            context["result_is_paginated"] = table.paginator.num_pages > 1
        else:
            object_list = context.get("object_list", ())
            context["result_visible_count"] = len(object_list)
            context["result_total_count"] = len(object_list)
            context["result_is_paginated"] = False
        return context


class FilteredExportMixin:
    """Export all rows or the current filtered selection."""

    resource_class = ModelResource
    filterset_class = FilterSet
    filename = "export"

    def get_export_queryset(self, request):
        raise NotImplementedError

    def get_selection_queryset(self, request):
        return self.get_export_queryset(request)

    def get_queryset_for_export(self, request):
        if request.GET.get("scope") != "selection":
            return self.get_export_queryset(request)

        data = request.GET.copy()
        for key in ("format", "scope", "page", "sort"):
            data.pop(key, None)
        filterset_class = getattr(self, "filterset_class")
        return filterset_class(
            data=data,
            queryset=self.get_selection_queryset(request),
            request=request,
        ).qs

    def get(self, request, *args, **kwargs):
        resource_class = getattr(self, "resource_class")
        dataset = resource_class().export(self.get_queryset_for_export(request))
        export_format = (
            base_formats.CSV()
            if request.GET.get("format") == "csv"
            else base_formats.XLSX()
        )
        response = HttpResponse(
            export_format.export_data(dataset),
            content_type=export_format.get_content_type(),
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{self.filename}.{export_format.get_extension()}"'
        )
        return response


#
# Home
#


class HomeView(LoginRequiredMixin, TemplateView):
    template_name = "home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        limit = constance_config.HOME_ITEMS_LIMIT
        lists = {
            'organization_list': Organization.objects.order_by('name', 'pk'),
            'framework_list': Framework.objects.annotate(
                organization_count=Count('organization', distinct=True)
            ).order_by('-organization_count', 'name', 'pk'),
            'conformity_list': Conformity.objects.with_related().roots(),
            'audit_list': Audit.objects.order_by('-report_date', '-start_date', 'pk'),
            'action_list': Action.objects.order_by('status', '-update_date', 'pk'),
            'my_action': Action.objects.filter(owner=user, active=True).order_by('status', 'pk'),
            'my_conformity': Conformity.objects.with_related().filter(
                responsible=user
            ).order_by('status', 'pk'),
            'cp_list': ControlPoint.objects.filter(status='TOBE').order_by('period_end_date', 'pk'),
            'ip_list': IndicatorPoint.objects.filter(
                status=IndicatorPoint.Status.TOBEEVALUATED, indicator__isnull=False,
            ).select_related('indicator').order_by('period_end_date', 'pk'),
        }
        for name, queryset in lists.items():
            context[name] = queryset[:limit]
            if name not in ('conformity_list', 'action_list'):
                context[f'{name}_total'] = queryset.count()

        return context


#
# Audit
#
class AuditIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Audit
    table_class = AuditTable
    filterset_class = AuditFilter
    template_name = "conformity/audit_list.html"

    def get_queryset(self):
        return Audit.objects.annotate(
            findings_count=Count("finding", distinct=True),
        ).order_by("-report_date", "-start_date", "pk")


class AuditDetailView(LoginRequiredMixin, DetailView):
    model = Audit

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        groups = {severity: [] for severity in Finding.Severity.values}
        for finding in self.object.get_findings():
            if finding.severity in groups:
                groups[finding.severity].append(finding)
        context['critical_findings'] = groups[Finding.Severity.CRITICAL]
        context['major_findings'] = groups[Finding.Severity.MAJOR]
        context['minor_findings'] = groups[Finding.Severity.MINOR]
        context['observation_findings'] = groups[Finding.Severity.OBSERVATION]
        context['other_findings'] = groups[Finding.Severity.OTHER]
        context['positive_findings'] = groups[Finding.Severity.POSITIVE]
        return context


class AttachmentUploadViewMixin:
    """Persist validated uploads and surface shared form errors."""

    def save_attachments(self, form):
        for uploaded_file in form.cleaned_data.get('attachments', ()):
            attachment, _created = Attachment.get_or_create_for_upload(uploaded_file)
            self.object.attachment.add(attachment)

    def form_valid(self, form):
        response = super().form_valid(form)
        self.save_attachments(form)
        return response

    def form_invalid(self, form):
        for error in form.errors.get('attachments', ()):
            messages.error(
                self.request,
                f"Attachment upload failed: {error}",
                fail_silently=True,
            )
        return super().form_invalid(form)


class AuditUpdateView(AttachmentUploadViewMixin, LoginRequiredMixin, SaveStayMixin, UpdateView):
    stay_url_name = "conformity:audit_form"
    model = Audit
    form_class = AuditForm


class AuditCreateView(AttachmentUploadViewMixin, LoginRequiredMixin, SaveStayMixin, CreateView):
    stay_url_name = "conformity:audit_form"
    model = Audit
    form_class = AuditForm



class AuditExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = AuditResource
    filterset_class = AuditFilter
    filename = "audits"

    def get_export_queryset(self, request):
        return Audit.objects.prefetch_related('finding_set')



#
# Findings
#
class FindingIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Finding
    table_class = FindingTable
    filterset_class = FindingFilter
    template_name = "conformity/finding_list.html"


    def get_queryset(self, **kwargs):
        queryset = (
            Finding.objects
            .select_related("audit")
            .annotate(actions_count=Count("actions", distinct=True))
        )
        if not (self.request.GET.get("audit") or self.request.GET.get("action") or self.request.GET.get("conformity_context")):
            queryset = queryset.filter(
                severity__in=["CRT", "MAJ", "MIN", "OBS"],
                archived=False,
            )
        return queryset.order_by("severity", "pk")


class FindingCVSSAssessmentView(LoginRequiredMixin, View):
    """Calculate an unsaved vector locally, using the same engine as Finding.save."""
    def post(self, request, *args, **kwargs):
        from .services.finding_assessment import assess_vector, severity_from_score

        vector = request.POST.get("vector", "")
        if not vector or len(vector) > Finding._meta.get_field("cvss_descriptor").max_length:
            return JsonResponse({"error": "Enter a valid CVSS vector."}, status=400)
        try:
            version, score = assess_vector(vector)
        except ValidationError as exc:
            return JsonResponse({"error": " ".join(exc.messages)}, status=400)
        return JsonResponse({
            "version": version,
            "score": format(score, ".1f"),
            "severity": severity_from_score(score),
        })


class FindingCreateView(LoginRequiredMixin, SaveStayMixin, CreateView):
    stay_url_name = "conformity:finding_form"
    model = Finding
    form_class = FindingForm

    def get_initial(self):
        initial = super().get_initial()
        audit_id = self.request.GET.get('audit')
        if audit_id:
            try:
                audit_id = int(audit_id)
            except ValueError as exc:
                raise Http404('Invalid audit identifier.') from exc
            audit = get_object_or_404(Audit, pk=audit_id)
            initial['audit'] = audit
            initial['organization'] = audit.organization
        return initial


class FindingDetailView(LoginRequiredMixin, DetailView):
    model = Finding


class FindingUpdateView(LoginRequiredMixin, SaveStayMixin, UpdateView):
    stay_url_name = "conformity:finding_form"
    model = Finding
    form_class = FindingForm

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        self.object = get_object_or_404(Finding.objects.select_for_update(), pk=kwargs['pk'])
        if self.object.archived:
            form = self.form_class(instance=self.object)
            return self.render_to_response(self.get_context_data(
                form=form, readonly_conflict="This finding is archived and cannot be updated. Your changes were not saved.",
            ), status=403)
        return super().post(request, *args, **kwargs)


class FindingExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = FindingResource
    filterset_class = FindingFilter
    filename = "findings"

    def get_export_queryset(self, request):
        return Finding.objects.select_related('audit').prefetch_related('actions')

    def get_selection_queryset(self, request):
        queryset = self.get_export_queryset(request)
        if request.GET.get("audit") or request.GET.get("action") or request.GET.get("conformity_context"):
            return queryset
        return queryset.filter(
            severity__in=["CRT", "MAJ", "MIN", "OBS"],
            archived=False,
        )



#
# Organizations
#


class OrganizationIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Organization
    table_class = OrganizationTable
    filterset_class = OrganizationFilter
    template_name = "conformity/organization_list.html"

    def get_queryset(self):
        return Organization.objects.prefetch_related(
            "applicable_frameworks",
            Prefetch("conformities", queryset=Conformity.objects.roots().select_related("requirement"),
                     to_attr="prefetched_conformity_roots"),
        ).order_by("name", "pk")


class OrganizationDetailView(LoginRequiredMixin, DetailView):
    model = Organization


class OrganizationFrameworkFormMixin(AttachmentUploadViewMixin):
    """Save organization fields and reconcile frameworks through the service."""

    def form_valid(self, form):
        from .services.conformities import set_frameworks

        with transaction.atomic():
            self.object = form.save(commit=False)
            self.object.save()
            set_frameworks(self.object, form.cleaned_data['applicable_frameworks'])
            self.save_attachments(form)
        return HttpResponseRedirect(self.get_success_url())


class OrganizationUpdateView(LoginRequiredMixin, SaveStayMixin, OrganizationFrameworkFormMixin, UpdateView):
    stay_url_name = "conformity:organization_form"
    model = Organization
    form_class = OrganizationForm


class OrganizationCreateView(LoginRequiredMixin, SaveStayMixin, OrganizationFrameworkFormMixin, CreateView):
    stay_url_name = "conformity:organization_form"
    model = Organization
    form_class = OrganizationForm

#
# Framework
#


class FrameworkIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Framework
    table_class = FrameworkTable
    filterset_class = FrameworkFilter
    template_name = 'conformity/framework_list.html'

    def get_queryset(self):
        # The framework model has no summary field. Only use its root
        # requirement description; never present an arbitrary control as a
        # description of the whole standard.
        root_summary = (
            Requirement.objects.filter(framework_id=OuterRef("pk"), parent__isnull=True)
            .exclude(description="")
            .order_by("order", "pk")
            .values("description")[:1]
        )
        return Framework.objects.annotate(
            terminal_count=Count('requirements', filter=Q(requirements__rght=F('requirements__lft') + 1)),
            card_summary=Subquery(root_summary),
        ).prefetch_related("tags").order_by("name", "pk")


class FrameworkDetailView(LoginRequiredMixin, DetailView):
    model = Framework

    # Not used yet, to be fixed (issue with recursetree)
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        qs = Requirement.objects.for_framework(self.object).with_tree_relations().in_tree_order()
        context['requirement_list'] = cache_tree_children(qs)
        return context


#
# Conformity
#
class ConformityIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Conformity
    table_class = ConformityTable
    template_name = 'conformity/conformity_list.html'
    filterset_class = ConformityFilter

    def get_queryset(self, **kwargs):
        return Conformity.objects.with_related().roots().order_by(
            "organization",
            "requirement__framework",
            "requirement__tree_id",
            "requirement__lft",
            "pk",
        )


    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        table = context['table']
        rows = table.page.object_list if getattr(table, 'page', None) is not None else table.rows
        populate_index_counts(row.record for row in rows)
        return context


class ConformityDetailIndexView(LoginRequiredMixin, ListView):
    model = Conformity
    template_name = 'conformity/conformity_detail_list.html'

    def get_queryset(self, **kwargs):
        form = ConformityReviewParametersForm({
            'org': self.kwargs['org'],
            'pol': self.kwargs['pol'],
            'root_id': self.request.GET.get('root_id'),
        })
        if not form.is_valid():
            raise Http404("Invalid conformity review parameters.")

        params = form.cleaned_data
        root = Conformity.objects.filter(
            organization_id=params['org'],
            requirement__framework_id=params['pol'],
        )

        if params['root_id'] is not None:
            root = root.filter(pk=params['root_id'])
        else:
            root = root.filter(requirement__level=0)

        if not root.exists():
            raise Http404("No conformity review exists for this organization and framework.")

        return root


def terminal_requirement_count(requirement):
    """Count terminal requirements consistently in detail and assessment views."""
    if requirement.is_leaf_node():
        return 1
    return requirement.get_descendants().filter(
        framework_id=requirement.framework_id,
        rght=F('lft') + 1,
    ).count()


class ConformityDetailView(LoginRequiredMixin, DetailView):
    """Consult a single assessment without changing the existing evaluation workflow."""
    model = Conformity
    context_object_name = 'conformity'
    template_name = 'conformity/conformity_detail.html'

    def get_queryset(self):
        return Conformity.objects.with_related().select_related('responsible').filter(
            organization__isnull=False,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        conformity = self.object
        is_leaf = conformity.requirement.is_leaf_node()
        scope = self.request.GET.get('association_scope', 'node')
        subtree = not is_leaf and scope == 'subtree'
        scope = 'subtree' if subtree else 'node'
        context.update(self.get_hierarchy_context())
        tree_rows, tree_levels = build_conformity_tree(conformity, include_associations=True)
        # Keep the visibility toolbar stable across all branches of the framework.
        max_tree_depth = max(tree_levels, default=0)
        framework_depth = 0
        if tree_rows:
            framework_depth = Requirement.objects.filter(
                framework_id=conformity.requirement.framework_id,
            ).aggregate(max_depth=Max('level'))['max_depth'] or 0
        visibility_levels = range(1, max(framework_depth, max_tree_depth) + 1)
        # Root-level rows already aggregate every available descendant leaf once.
        completion_total = sum(row['total'] for row in tree_rows if row['parent_id'] is None)
        completion_evaluated = sum(row['evaluated'] for row in tree_rows if row['parent_id'] is None)
        content_type = ContentType.objects.get_for_model(Conformity)
        last_status_entry = None
        if conformity.status_last_update:
            # Match the recorded status timestamp, not unrelated subsequent edits.
            entries = LogEntry.objects.filter(
                content_type=content_type, object_pk=str(conformity.pk),
                action__in=(LogEntry.Action.CREATE, LogEntry.Action.UPDATE),
                timestamp__gte=conformity.status_last_update - timedelta(seconds=5),
                timestamp__lte=conformity.status_last_update + timedelta(seconds=5),
            ).select_related('actor').order_by('-timestamp')
            for entry in entries:
                change = entry.changes_dict.get('status_last_update')
                if isinstance(change, (list, tuple)) and len(change) == 2:
                    try:
                        recorded = parse_datetime(str(change[1]))
                        if recorded and timezone.is_naive(recorded):
                            recorded = timezone.make_aware(recorded, datetime_timezone.utc)
                        if recorded and abs((recorded - conformity.status_last_update).total_seconds()) < 1:
                            last_status_entry = entry
                            break
                    except (ValueError, TypeError):
                        continue
        context.update(
            last_status_entry=last_status_entry,
            tree_rows=tree_rows,
            tree_levels=tree_levels,
            visibility_levels=visibility_levels,
            max_tree_depth=max_tree_depth,
            completion_total=completion_total,
            completion_evaluated=completion_evaluated,
            association_scope=scope,
            is_leaf=is_leaf,
            requirement_count=terminal_requirement_count(conformity.requirement),
            conformity_content_type_id=content_type.pk,
        )
        params = urlencode({'conformity_context': conformity.pk, 'association_scope': scope})
        for key, category, route, name_field, queryset in (
            ('associated_controls', 'controls', 'control_index', 'title', Control.objects.order_by('title', 'pk')),
            ('associated_indicators', 'indicators', 'indicator_index', 'name', Indicator.objects.order_by('name', 'pk')),
            ('related_findings', 'findings', 'finding_index', 'short_description', Finding.objects.order_by('archived', 'severity', 'short_description', 'pk')),
            ('associated_actions', 'actions', 'action_index', 'title', Action.objects.order_by('-active', 'status', '-update_date', 'pk')),
        ):
            matches = associated_queryset(queryset, conformity, subtree)
            context[key] = list(matches[:5])
            # Replace the count query with a lightweight distinct ID/name query.
            names = [name for _, name in matches.order_by(name_field, 'pk').values_list('pk', name_field)]
            context[key + '_count'] = len(names)
            context[key + '_tooltip'] = association_tooltip(category, names)
            context[key + '_url'] = f"{reverse('conformity:' + route)}?{params}"
        return context

    def get_hierarchy_context(self):
        """Resolve tree navigation within the current organization and framework."""
        requirement = self.object.requirement
        scope = Conformity.objects.filter(
            organization_id=self.object.organization_id,
            requirement__framework_id=requirement.framework_id,
        ).select_related('requirement')
        ancestors = list(requirement.get_ancestors().filter(framework_id=requirement.framework_id))
        children = list(requirement.get_children().filter(framework_id=requirement.framework_id))
        related = {
            item.requirement_id: item
            for item in scope.filter(requirement_id__in=[node.pk for node in ancestors + children])
        }
        hierarchy = [
            {'requirement': node, 'conformity': related.get(node.pk)}
            for node in ancestors
        ]
        child_nodes = [
            {'requirement': node, 'conformity': related.get(node.pk)}
            for node in children
        ]

        siblings = scope.filter(requirement__parent_id=requirement.parent_id)
        position = 'requirement__tree_id' if requirement.parent_id is None else 'requirement__lft'
        current = requirement.tree_id if requirement.parent_id is None else requirement.lft
        previous = siblings.filter(**{f'{position}__lt': current}).order_by(f'-{position}').first()
        following = siblings.filter(**{f'{position}__gt': current}).order_by(position).first()

        navigation = [
            {'label': 'Previous', 'icon': 'bi-arrow-left', 'target': previous},
            {'label': 'Parent', 'icon': 'bi-arrow-up', 'target': related.get(requirement.parent_id)},
            {'label': 'Child', 'icon': 'bi-arrow-down', 'target': next(
                (entry['conformity'] for entry in child_nodes if entry['conformity']), None,
            )},
            {'label': 'Next', 'icon': 'bi-arrow-right', 'target': following},
        ]
        return {'hierarchy': hierarchy, 'child_nodes': child_nodes, 'tree_navigation': navigation}


class ConformityUpdateView(LoginRequiredMixin, UpdateView):
    model = Conformity
    form_class = ConformityForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        requirement = self.object.requirement
        context['hierarchy'] = [
            {'requirement': ancestor}
            for ancestor in requirement.get_ancestors().filter(framework_id=requirement.framework_id)
        ]
        from .services.conformities import applicability_relations
        descendants, ancestors = applicability_relations(self.object)
        context['has_descendant_assessments'] = descendants.exists()
        context['confirm_exclusion'] = descendants.filter(applicable=True).exists()
        context['confirm_activation'] = (descendants.filter(applicable=False).exists()
                                         or ancestors.filter(applicable=False).exists())
        return context

    @transaction.atomic
    def form_valid(self, form):
        from .services.conformities import propagate_applicable_and_comment, propagate_comment
        self.object = form.save()

        copy_comment = form.cleaned_data['propagate_to_children']
        if 'applicable' in form.changed_data:
            propagate_applicable_and_comment(
                self.object, self.object.applicable, self.object.comment if copy_comment else None,
            )
        elif copy_comment:
            propagate_comment(self.object, self.object.comment)
        if "responsible" in form.changed_data:
            self.object.update_responsible()
        if "status" in form.changed_data and "applicable" not in form.changed_data:
            self.object.update_status()

        # Manage Save&Next and Save&Stay submitting to allow easy filling of the conformity
        if self.request.POST.get("action") == "save_next":
            nxt_req = self.object.requirement.get_next_sibling()
            if nxt_req:
                try:
                    nxt = Conformity.objects.get(
                        organization=self.object.organization,
                        requirement=nxt_req,
                    )
                    return redirect("conformity:conformity_form", nxt.pk)
                except Conformity.DoesNotExist:
                    pass

        elif self.request.POST.get("action") == "save_stay":
            return redirect("conformity:conformity_form", self.object.pk)

        return HttpResponseRedirect(self.get_success_url())


class ConformityExportView(LoginRequiredMixin, View):
    def get(self, request, org: int, pol: int, *args, **kwargs):
        framework = get_object_or_404(Framework, pk=pol)
        organization = get_object_or_404(Organization, pk=org)

        qs = (
            Conformity.objects.filter(requirement__framework=framework, organization=organization)
            .select_related("requirement__framework", "organization", "responsible")
            .prefetch_related("actions", "controls")
        )
        dataset = ConformityResource().export(qs)

        if request.GET.get("format") == "csv":
            export_format = base_formats.CSV()
        else:
            export_format = base_formats.XLSX()

        data = export_format.export_data(dataset)
        content_type = export_format.get_content_type()
        filename = f"conformity.{export_format.get_extension()}"

        response = HttpResponse(data, content_type=content_type)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class ConformityNodeExportView(LoginRequiredMixin, View):
    """Export a whole framework or the current node including its descendants."""

    def get(self, request, pk):
        node = get_object_or_404(
            Conformity.objects.with_related().filter(organization__isnull=False), pk=pk,
        )
        scope = request.GET.get('scope', 'framework')
        file_format = request.GET.get('format', 'xlsx')
        if scope not in ('framework', 'subtree') or file_format not in ('csv', 'xlsx'):
            raise Http404("Invalid conformity export parameters.")
        requirement = node.requirement
        if scope == 'framework':
            try:
                requirement = Requirement.objects.roots().get(framework_id=requirement.framework_id)
            except (Requirement.DoesNotExist, Requirement.MultipleObjectsReturned) as exc:
                raise Http404("Framework must have exactly one root requirement.") from exc
            get_object_or_404(Conformity, organization_id=node.organization_id, requirement=requirement)
        qs = Conformity.objects.filter(
            organization_id=node.organization_id,
            requirement__framework_id=requirement.framework_id,
            requirement__tree_id=requirement.tree_id,
            requirement__lft__gte=requirement.lft,
            requirement__rght__lte=requirement.rght,
        ).with_related().select_related('responsible').prefetch_related(
            Prefetch('actions', queryset=Action.objects.filter(organization_id=node.organization_id)),
            Prefetch('controls', queryset=Control.objects.filter(organization_id=node.organization_id)),
        ).order_by('requirement__tree_id', 'requirement__lft', 'pk')
        dataset = ConformityResource().export(qs)
        export_format = base_formats.CSV() if file_format == 'csv' else base_formats.XLSX()
        response = HttpResponse(export_format.export_data(dataset), content_type=export_format.get_content_type())
        response['Content-Disposition'] = f'attachment; filename="conformity-{node.pk}-{scope}.{export_format.get_extension()}"'
        return response


#
# Action
#


class ActionCreateView(LoginRequiredMixin, SaveStayMixin, CreateView):
    stay_url_name = "conformity:action_form"
    model = Action
    form_class = ActionForm

    def get_initial(self):
        initial = super().get_initial()
        finding_id = self.request.GET.get('finding')
        if finding_id:
            try:
                finding_id = int(finding_id)
            except ValueError as exc:
                raise Http404('Invalid finding identifier.') from exc
            finding = get_object_or_404(Finding, pk=finding_id)
            initial['associated_findings'] = [finding]
            initial['organization'] = finding.audit.organization_id

        conformity_id = self.request.GET.get('conformity')
        if conformity_id:
            try:
                conformity_id = int(conformity_id)
            except ValueError as exc:
                raise Http404('Invalid conformity identifier.') from exc
            conformity = get_object_or_404(Conformity, pk=conformity_id)
            initial['associated_conformity'] = [conformity]
            initial['organization'] = conformity.organization_id
        return initial


class ActionIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Action
    table_class = ActionTable
    filterset_class = ActionFilter
    template_name = "conformity/action_list.html"

    def get_queryset(self):
        queryset = (
            Action.objects
            .select_related("owner")
            .annotate(
                conformities_count=Count("associated_conformity", distinct=True),
                findings_count=Count("associated_findings", distinct=True),
                controlpoints_count=Count("associated_controlPoints", distinct=True),
            )
        )
        if not (self.request.GET.get('status') or self.request.GET.get('conformity_context')):
            queryset = queryset.exclude(
                status__in=[Action.Status.ENDED, Action.Status.CANCELED]
            )
        return queryset.order_by(
            F('priority').asc(nulls_last=True),
            'status',
            '-update_date',
            'pk',
        )


class ActionUpdateView(LoginRequiredMixin, SaveStayMixin, UpdateView):
    stay_url_name = "conformity:action_form"
    model = Action
    form_class = ActionForm


class ActionExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = ActionResource
    filterset_class = ActionFilter
    filename = "actions"

    def get_export_queryset(self, request):
        return Action.objects.select_related('organization', 'owner')

    def get_selection_queryset(self, request):
        queryset = self.get_export_queryset(request)
        if not (request.GET.get("status") or request.GET.get("conformity_context")):
            queryset = queryset.exclude(
                status__in=[Action.Status.ENDED, Action.Status.CANCELED]
            )
        return queryset



#
# Control
#


class ControlCreateView(LoginRequiredMixin, SaveStayMixin, CreateView):
    stay_url_name = "conformity:control_form"
    model = Control
    form_class = ControlForm

    def get_initial(self):
        initial = super().get_initial()
        conformity_id = self.request.GET.get('conformity')
        if conformity_id:
            try:
                conformity_id = int(conformity_id)
            except ValueError as exc:
                raise Http404('Invalid conformity identifier.') from exc
            conformity = get_object_or_404(Conformity, pk=conformity_id)
            initial['conformity'] = [conformity]
            initial['organization'] = conformity.organization_id
        return initial


class ControlIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Control
    table_class = ControlTable
    filterset_class = ControlFilter
    template_name = 'conformity/control_list.html'

    def get_queryset(self):
        today = timezone.localdate()
        current_points = ControlPoint.objects.filter(
            period_start_date__lte=today,
            period_end_date__gte=today,
        ).order_by("period_start_date", "pk")
        return (
            Control.objects
            .select_related("organization")
            .prefetch_related(
                Prefetch("conformity", queryset=Conformity.objects.select_related("requirement")),
                Prefetch(
                    "controlpoint_set",
                    queryset=current_points,
                    to_attr="current_controlpoints",
                ),
            )
            .order_by("level", "frequency", "title", "pk")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        table = context.get('table')
        if table is not None:
            rows = table.page.object_list if getattr(table, 'page', None) is not None else table.rows
            populate_control_paths(row.record for row in rows)
        if self.request.GET.get('conformity_context'):
            return context  # The scoped list does not display global dashboard counters.
        controls = Control.objects.all()
        points = ControlPoint.objects.all()
        context['controlpoint_list'] = points
        context.update(controls.aggregate(
            c1st=Count('pk', filter=Q(level=Control.Level.FIRST)),
            c2nd=Count('pk', filter=Q(level=Control.Level.SECOND)),
        ))
        pending = Q(status=ControlPoint.Status.TOBEEVALUATED)
        context.update(points.aggregate(
            controlpoint_total=Count('pk'),
            cp0x=Count('pk', filter=pending),
            **{f'cp{frequency.value}x': Count('pk', filter=pending & Q(control__frequency=frequency))
               for frequency in Control.Frequency},
        ))
        return context


class ControlUpdateView(LoginRequiredMixin, SaveStayMixin, UpdateView):
    stay_url_name = "conformity:control_form"
    model = Control
    form_class = ControlForm


class ControlDetailView(LoginRequiredMixin, DetailView):
    model = Control
    template_name = 'conformity/control_detail_list.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['control_points'] = self.object.get_controlpoint().prefetch_related('attachment')
        return context


class ControlPointIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = ControlPoint
    table_class = ControlPointTable
    filterset_class = ControlPointFilter
    template_name = 'conformity/controlpoint_list.html'

    def get_queryset(self):
        return ControlPoint.objects.select_related(
            "control", "control_user"
        ).order_by("period_end_date", "pk")


class ControlPointUpdateView(AttachmentUploadViewMixin, LoginRequiredMixin, SaveStayMixin, UpdateView):
    stay_url_name = "conformity:controlpoint_form"
    model = ControlPoint
    form_class = ControlPointForm

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        self.object = get_object_or_404(ControlPoint.objects.select_for_update(), pk=kwargs['pk'])
        if self.object.status != ControlPoint.Status.TOBEEVALUATED:
            # The evidence panel remains editable, but stale evaluation fields must not be silently ignored.
            if any(field in request.POST for field in ('status', 'comment', 'control_date', 'control_user')):
                form = self.form_class(instance=self.object, user=request.user)
                return self.render_to_response(self.get_context_data(
                    form=form, readonly_conflict="This control result is read-only and cannot be updated. Your changes were not saved.",
                ), status=403)
            form = self.get_form()
            if form.is_valid():
                self.save_attachments(form)
                if request.POST.get("action") == "save_stay":
                    return redirect(self.stay_url_name, self.object.pk)
                return redirect(self.object.get_absolute_url())
            return self.form_invalid(form)
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs



class ControlExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = ControlResource
    filterset_class = ControlFilter
    filename = "controls"

    def get_export_queryset(self, request):
        return Control.objects.select_related('organization').prefetch_related('conformity__requirement')



#
# Indicator
#


class IndicatorCreateView(LoginRequiredMixin, SaveStayMixin, CreateView):
    stay_url_name = "conformity:indicator_form"
    model = Indicator
    form_class = IndicatorForm

    def get_initial(self):
        initial = super().get_initial()
        conformity_id = self.request.GET.get('conformity')
        if conformity_id:
            try:
                conformity_id = int(conformity_id)
            except ValueError as exc:
                raise Http404('Invalid conformity identifier.') from exc
            conformity = get_object_or_404(
                Conformity, pk=conformity_id, organization__isnull=False,
                requirement__isnull=False,
            )
            initial['conformity'] = [conformity]
            initial['organization'] = conformity.organization_id
        return initial


class IndicatorDetailView(LoginRequiredMixin, DetailView):
    model = Indicator
    context_object_name = 'indicator'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        points = list(IndicatorPoint.objects.filter(
            indicator=self.object,
        ).select_related('control_user').prefetch_related('attachment').order_by('period_start_date'))
        today = timezone.localdate()
        context['indicator_point_list'] = points
        context['current_point'] = min(
            (point for point in points if point.period_start_date <= today <= point.period_end_date),
            key=lambda point: point.pk, default=None,
        )
        return context


class IndicatorIndexView(LoginRequiredMixin, FilterView):
    model = Indicator
    filterset_class = IndicatorFilter
    template_name = 'conformity/indicator_list.html'

    def get_queryset(self):
        today = timezone.localdate()
        points = IndicatorPoint.objects.select_related('control_user')
        queryset = super().get_queryset().prefetch_related(Prefetch(
            'indicatorpoint_set',
            queryset=points.filter(period_start_date__lte=today, period_end_date__gte=today).order_by('pk'),
            to_attr='current_measurements',
        ))
        status = self.request.GET.get('measurement_status')
        if status in IndicatorPoint.Status.values:
            queryset = queryset.prefetch_related(Prefetch(
                'indicatorpoint_set',
                queryset=points.filter(status=status).order_by('period_end_date', 'pk'),
                to_attr='filtered_measurements',
            ))
        return queryset


class IndicatorUpdateView(LoginRequiredMixin, SaveStayMixin, UpdateView):
    stay_url_name = "conformity:indicator_form"
    model = Indicator
    form_class = IndicatorForm


class IndicatorPointUpdateView(AttachmentUploadViewMixin, LoginRequiredMixin, SaveStayMixin, UpdateView):
    stay_url_name = "conformity:indicatorpoint_form"
    model = IndicatorPoint
    form_class = IndicatorPointForm

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        point = get_object_or_404(IndicatorPoint.objects.select_for_update(), pk=kwargs['pk'])
        if not point.can_evaluate:
            self.object = point
            form = self.form_class(instance=point)
            message = (
                "This measurement has already been recorded and cannot be updated. "
                "Your changes were not saved." if point.value is not None else
                "This measurement is read-only. Your changes were not saved."
            )
            return self.render_to_response(
                self.get_context_data(form=form, readonly_conflict=message), status=403,
            )
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        form.instance.control_date = timezone.now()
        form.instance.control_user = self.request.user
        return super().form_valid(form)



class IndicatorExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = IndicatorResource
    filterset_class = IndicatorFilter
    filename = "indicators"

    def get_export_queryset(self, request):
        return Indicator.objects.select_related('organization', 'responsible').prefetch_related('conformity__requirement')



#
# Attachment
#


class AttachmentIndexView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = Attachment
    table_class = AttachmentTable
    filterset_class = AttachmentFilter
    template_name = "conformity/attachment_list.html"

    def get_queryset(self):
        return Attachment.objects.prefetch_related(
            "organizations",
            "frameworks",
            Prefetch(
                "audits",
                queryset=Audit.objects.select_related("organization"),
            ),
            Prefetch(
                "ControlPoint",
                queryset=ControlPoint.objects.select_related("control__organization"),
            ),
            Prefetch(
                "IndicatorPoint",
                queryset=IndicatorPoint.objects.select_related("indicator"),
            ),
        ).order_by("-create_date", "file", "pk")


class AttachmentDownloadView(LoginRequiredMixin, View):
    def get(self, request, pk):
        attachment = get_object_or_404(Attachment, id=pk)
        try:
            file = attachment.file.open('rb')
        except FileNotFoundError as error:
            raise Http404("Attachment file not found") from error
        return FileResponse(file, as_attachment=True, filename=os.path.basename(attachment.file.name))


class AttachmentChecksumView(LoginRequiredMixin, View):
    def post(self, request, pk):
        attachment = get_object_or_404(Attachment, id=pk)
        attachment.calculate_checksum_and_merge()
        return redirect('conformity:attachment_index')


class AttachmentUnlinkView(LoginRequiredMixin, View):
    """Remove an attachment from one allowed owner and clean up orphans."""

    owner_models = {
        "framework": (Framework, "conformity:framework_detail"),
        "organization": (Organization, "conformity:organization_form"),
        "audit": (Audit, "conformity:audit_form"),
        "controlpoint": (ControlPoint, "conformity:controlpoint_form"),
        "indicatorpoint": (IndicatorPoint, "conformity:indicatorpoint_form"),
    }

    @transaction.atomic
    def post(self, request, owner_type, owner_pk, attachment_pk):
        owner_config = self.owner_models.get(owner_type)
        if owner_config is None:
            raise Http404("Unsupported attachment owner.")

        owner_model, return_route = owner_config
        owner = get_object_or_404(owner_model.objects.select_for_update(), pk=owner_pk)
        if owner_type == 'indicatorpoint' and not owner.can_evaluate:
            raise PermissionDenied("This measurement is read-only.")
        attachment = get_object_or_404(
            getattr(owner, "attachment").all(),
            pk=attachment_pk,
        )
        orphan_deleted = unlink_attachment(owner, attachment)

        if orphan_deleted:
            messages.success(request, "Attachment removed and orphaned document deleted.")
        else:
            messages.success(request, "Attachment removed from this object.")

        return redirect(return_route, owner.pk)




#
# AuditLog
#


class AuditLogDetailView(LoginRequiredMixin, RichTableMixin, FilterView):
    model = LogEntry
    table_class = AuditLogTable
    template_name = 'auditlog/logentry_list.html'
    filterset_class = AuditLogFilter

    def get_queryset(self, **kwargs):
        return LogEntry.objects.select_related('actor', 'content_type').order_by('-timestamp', '-pk')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        table = context.get("table")
        rows = table.page.object_list if table is not None and getattr(table, "page", None) else ()
        for row in rows:
            logentry = row.record
            changes = logentry.changes_dict
            m2m_fields = {
                field_name: values
                for field_name, values in changes.items()
                if isinstance(values, dict) and values.get('type') == 'm2m'
            }
            logentry.m2m_changes = [
                {
                    'field': field_name,
                    'operation': values['operation'],
                    'objects': values['objects'],
                }
                for field_name, values in m2m_fields.items()
            ]
            standard_changes = {
                field_name: values
                for field_name, values in changes.items()
                if field_name not in m2m_fields
            }
            if standard_changes == changes:
                logentry.standard_changes = logentry.changes_display_dict
            else:
                logentry.standard_changes = standard_changes
        return context



class FrameworkExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = FrameworkResource
    filterset_class = FrameworkFilter
    filename = "frameworks"

    def get_export_queryset(self, request):
        return Framework.objects.all()


class OrganizationExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = OrganizationResource
    filterset_class = OrganizationFilter
    filename = "organizations"

    def get_export_queryset(self, request):
        return Organization.objects.all()


class ConformityIndexExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = ConformityResource
    filterset_class = ConformityFilter
    filename = "conformities"

    def get_export_queryset(self, request):
        return Conformity.objects.with_related().select_related('responsible').prefetch_related('actions', 'controls')

    def get_selection_queryset(self, request):
        return self.get_export_queryset(request).roots()


class ControlPointExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = ControlPointResource
    filterset_class = ControlPointFilter
    filename = "controlpoints"

    def get_export_queryset(self, request):
        return ControlPoint.objects.select_related('control__organization', 'control_user')


class AttachmentExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = AttachmentResource
    filterset_class = AttachmentFilter
    filename = "attachments"

    def get_export_queryset(self, request):
        return Attachment.objects.all()


class AuditLogExportView(LoginRequiredMixin, FilteredExportMixin, View):
    resource_class = AuditLogResource
    filterset_class = AuditLogFilter
    filename = "audit-log"

    def get_export_queryset(self, request):
        return LogEntry.objects.select_related("actor", "content_type").order_by("-timestamp")
