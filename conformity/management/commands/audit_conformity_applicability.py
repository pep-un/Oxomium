"""Report or explicitly repair legacy applicable descendants below N/A nodes."""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Exists, OuterRef

from conformity.models import Conformity
from conformity.services.conformities import lock_applicability_scope, recompute_parent_chain, subtree_queryset


def inconsistent_conformities():
    """Correlate by organization (including NULL), framework and MPTT bounds."""
    candidates = Conformity.objects.filter(applicable=False,
        requirement__framework_id=OuterRef('requirement__framework_id'),
        requirement__tree_id=OuterRef('requirement__tree_id'),
        requirement__lft__lt=OuterRef('requirement__lft'),
        requirement__rght__gt=OuterRef('requirement__rght'),
    )
    owned = Conformity.objects.filter(applicable=True, organization__isnull=False).filter(
        Exists(candidates.filter(organization_id=OuterRef('organization_id'))),
    )
    unowned = Conformity.objects.filter(applicable=True, organization__isnull=True).filter(
        Exists(candidates.filter(organization__isnull=True)),
    )
    return (owned | unowned).order_by('organization_id', 'requirement__level', 'pk')


class Command(BaseCommand):
    help = 'Report inconsistent applicability; --apply repairs N/A descendants with audit entries.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Persist the proposed exclusions.')

    def handle(self, *args, **options):
        with transaction.atomic():
            ids = list(inconsistent_conformities().values_list('pk', flat=True))
            self.stdout.write(f'Inconsistent conformities: {len(ids)}')
            if ids:
                self.stdout.write('IDs: ' + ', '.join(map(str, ids)))
            if not options['apply']:
                self.stdout.write('Dry run. No data changed.')
                return
            repaired = 0
            for pk in ids:
                node = Conformity.objects.filter(pk=pk).first()
                if node is None:
                    continue
                lock_applicability_scope(node, 'default')
                node.refresh_from_db()
                if not node.applicable:
                    continue
                if not subtree_queryset(node, 'default', ancestors=True).filter(applicable=False).exists():
                    continue
                node.applicable = False
                node.save(update_fields=['applicable'])
                # A legacy N/A ancestor can have a stale aggregate above it.
                for ancestor in subtree_queryset(node, 'default', ancestors=True).filter(
                        applicable=False).select_related('requirement').order_by('requirement__level')[:1]:
                    recompute_parent_chain(ancestor, applicability_changed=True)
                repaired += 1
            self.stdout.write(f'Repaired subtree roots: {repaired}')
