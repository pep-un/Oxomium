import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml
from django.core.management.base import BaseCommand, CommandError

from conformity.models import Framework
from conformity.services.requirements import requirement_natural_name


FAMILY_MATCHERS = {
    'iso': lambda stem: stem.startswith('iso'),
    'nis2': lambda stem: 'nis2' in stem,
    'gdpr': lambda stem: stem.startswith('gdpr'),
    'cra': lambda stem: 'cra' in stem,
    'ai-act': lambda stem: 'ai-act' in stem,
    'cer': lambda stem: 'cer-directive' in stem,
    'nist': lambda stem: stem.startswith('nist-'),
    'soc2': lambda stem: stem.startswith(('soc2-', 'soc2_')),
    'pci-dss': lambda stem: stem.startswith(('pcidss-', 'pci-dss')),
    'itil': lambda stem: stem.startswith('itil'),
    'recyf': lambda stem: stem.startswith('recyf'),
}
EXCLUDED_PREFIXES = (
    'map-',
    'map_',
    'mapping-',
    'mapping_',
    'preset-',
    'preset_',
)
EXCLUDED_STEMS = {
    'critical_risk_matrix_3x3',
    'critical_risk_matrix_5x5',
    'dynamic-questionnaire',
    'risk_matrix_cyber_maroc-v1',
}
MAX_FIELD_LENGTH = 255


@dataclass
class SourceRequirement:
    urn: str
    ref_id: str
    title: str
    description: str
    parent_urn: str | None
    order: int


class Command(BaseCommand):
    help = 'Convert selected CISO Assistant library files into local Django fixtures.'

    def add_arguments(self, parser):
        parser.add_argument('--source-dir', required=True)
        parser.add_argument('--output-dir', required=True)
        parser.add_argument(
            '--family',
            action='append',
            choices=FAMILY_MATCHERS,
            required=True,
            dest='families',
        )
        parser.add_argument('--force', action='store_true')

    def handle(self, *args, **options):
        source_dir = Path(options['source_dir']).expanduser().resolve()
        output_dir = Path(options['output_dir']).expanduser().resolve()
        families = set(options['families'])

        if not source_dir.is_dir():
            raise CommandError(f'CISO library source directory does not exist: {source_dir}')
        if output_dir == source_dir or source_dir in output_dir.parents:
            raise CommandError('Choose an output directory outside the CISO source directory.')

        source_paths = sorted(
            path for path in source_dir.iterdir()
            if path.is_file()
            and path.suffix.lower() in {'.yaml', '.yml'}
            and self._matches_families(path, families)
        )
        missing_families = [
            family for family in sorted(families)
            if not any(self._matches_families(path, {family}) for path in source_paths)
        ]
        if missing_families:
            raise CommandError(
                'No matching library files found for: ' + ', '.join(missing_families)
            )
        if not source_paths:
            raise CommandError('No matching CISO Assistant framework files were found.')

        output_paths = [output_dir / f'{path.stem}.yaml' for path in source_paths]
        if len(set(output_paths)) != len(output_paths):
            raise CommandError('Multiple source files would produce the same output filename.')
        existing_paths = [path for path in output_paths if path.exists()]
        if existing_paths and not options['force']:
            names = ', '.join(path.name for path in existing_paths)
            raise CommandError(
                f'Output files already exist ({names}); use --force to replace them.'
            )

        fixtures = []
        framework_sources = {}
        for source_path, output_path in zip(source_paths, output_paths):
            fixture, framework_name, requirement_count, unresolved_parents = (
                self._convert_library(source_path)
            )
            previous_source = framework_sources.get(framework_name)
            if previous_source:
                raise CommandError(
                    f'{source_path.name} and {previous_source} use the same framework name '
                    f'{framework_name!r}; imported frameworks must have unique names.'
                )
            framework_sources[framework_name] = source_path.name
            fixtures.append(
                (output_path, fixture, framework_name, requirement_count, unresolved_parents)
            )

        output_dir.mkdir(parents=True, exist_ok=True)
        for output_path, fixture, framework_name, requirement_count, unresolved_parents in fixtures:
            output_path.write_text(fixture, encoding='utf-8')
            self.stdout.write(
                f'Wrote {output_path} ({framework_name}: {requirement_count} requirements)'
            )
            if unresolved_parents:
                self.stderr.write(self.style.WARNING(
                    f'{output_path.name}: {len(unresolved_parents)} unresolved source parent '
                    'references were attached to the framework root.'
                ))

    @staticmethod
    def _matches_families(path, families):
        stem = path.stem.lower()
        if (
            stem.startswith(EXCLUDED_PREFIXES)
            or 'preset' in stem
            or stem in EXCLUDED_STEMS
        ):
            return False
        return any(FAMILY_MATCHERS[family](stem) for family in families)

    def _convert_library(self, source_path):
        try:
            library = yaml.safe_load(source_path.read_text(encoding='utf-8'))
        except (OSError, yaml.YAMLError) as exc:
            raise CommandError(f'Could not read {source_path}: {exc}') from exc

        if not isinstance(library, dict):
            raise CommandError(f'{source_path.name} must contain a CISO library mapping.')
        objects = library.get('objects')
        if not isinstance(objects, (dict, list)):
            raise CommandError(f'{source_path.name} has no supported objects collection.')

        framework_name = self._required_text(library, 'name', source_path)
        provider = str(library.get('provider') or library.get('packager') or '').strip()
        if not provider:
            raise CommandError(f'{source_path.name} has no provider or packager.')
        framework_version = self._version(library.get('version'), source_path)
        language = str(library.get('locale') or '').split('-', 1)[0].lower()
        supported_languages = dict(Framework.Language.choices())
        if language not in supported_languages:
            raise CommandError(
                f'{source_path.name} has unsupported locale {library.get("locale")!r}.'
            )
        if len(framework_name) > 256 or len(provider) > 256:
            raise CommandError(f'{source_path.name} has framework metadata exceeding field limits.')

        root_code = self._root_code(source_path, library)
        root_urn = str(library.get('urn') or '')
        framework_ref = str(library.get('ref_id') or '')
        root_objects = []
        records = []

        def walk(value, inferred_parent=None):
            if isinstance(value, list):
                for child in value:
                    walk(child, inferred_parent)
                return
            if not isinstance(value, dict):
                return

            is_node = 'ref_id' in value or ('urn' in value and 'name' in value)
            if not is_node:
                for child in value.values():
                    walk(child, inferred_parent)
                return

            node_urn = str(
                value.get('urn') or f'{source_path.stem}#requirement-{len(records) + 1}'
            )
            children = value.get('requirement_nodes') or []
            is_root = (
                node_urn == root_urn
                or (
                    not inferred_parent
                    and str(value.get('ref_id') or '') == framework_ref
                    and 'requirement_nodes' in value
                )
            )
            if is_root:
                root_objects.append(value)
                for child in self._collection_values(children):
                    walk(child, node_urn)
                return

            record = SourceRequirement(
                urn=node_urn,
                ref_id=str(value.get('ref_id') or '').strip(),
                title=str(value.get('name') or value.get('ref_id') or '').strip(),
                description=str(value.get('description') or ''),
                parent_urn=str(value.get('parent_urn') or inferred_parent or '') or None,
                order=len(records) + 1,
            )
            if len(record.title) > 256:
                raise CommandError(
                    f'{source_path.name} has a requirement title exceeding field limits.'
                )
            records.append(record)
            for child in self._collection_values(children):
                walk(child, node_urn)

        walk(objects)
        if len(root_objects) > 1:
            raise CommandError(f'{source_path.name} contains multiple framework root objects.')

        root_object = root_objects[0] if root_objects else {}
        root_title = str(root_object.get('name') or framework_name).strip()
        root_description = str(root_object.get('description') or library.get('description') or '')
        if len(root_title) > MAX_FIELD_LENGTH:
            raise CommandError(f'{source_path.name} has a root title exceeding field limits.')

        records_by_urn = {}
        for record in records:
            if record.urn in records_by_urn:
                raise CommandError(
                    f'{source_path.name} contains duplicate object URN {record.urn!r}.'
                )
            records_by_urn[record.urn] = record

        root_urns = {root_urn} if root_urn else set()
        root_urns.update(str(item.get('urn')) for item in root_objects if item.get('urn'))
        children_by_parent = defaultdict(list)
        unresolved_parents = set()
        for record in records:
            parent_urn = record.parent_urn
            if not parent_urn or parent_urn in root_urns:
                parent_key = None
            elif parent_urn in records_by_urn:
                parent_key = parent_urn
            else:
                unresolved_parents.add(parent_urn)
                parent_key = None
            children_by_parent[parent_key].append(record)

        for parent_key, siblings in children_by_parent.items():
            seen_codes = set()
            for order, record in enumerate(siblings, start=1):
                code = record.ref_id or record.urn.rsplit(':', 1)[-1]
                if not code or code in seen_codes:
                    raise CommandError(
                        f'{source_path.name} has a missing or duplicate requirement code '
                        f'{code!r} below {parent_key or framework_name!r}.'
                    )
                if len(code) > MAX_FIELD_LENGTH:
                    raise CommandError(
                        f'{source_path.name} has requirement code {code!r} exceeding '
                        f'the {MAX_FIELD_LENGTH}-character field limit.'
                    )
                record.ref_id = code
                record.order = order
                seen_codes.add(code)

        framework_fields = {
            'name': framework_name,
            'version': framework_version,
            'publish_by': provider,
            'type': Framework.Type.OTHER.value,
            'language': language,
        }
        fixture_objects = [
            {'model': 'conformity.framework', 'fields': framework_fields},
        ]

        left = 1
        visited = set()

        def add_requirement(code, title, description, parent_name, level, order, children):
            nonlocal left
            requirement_name = requirement_natural_name(parent_name, code)
            if len(requirement_name) > MAX_FIELD_LENGTH:
                raise CommandError(
                    f'{source_path.name} produces a requirement natural key longer than '
                    f'{MAX_FIELD_LENGTH} characters.'
                )
            current_left = left
            left += 1
            fields = {
                'code': code,
                'name': requirement_name,
                'order': order,
                'framework': [framework_name],
                'parent': [parent_name] if parent_name else None,
                'title': title,
                'description': description,
                'level': level,
                'lft': current_left,
                'rght': None,
                'tree_id': 1,
            }
            fixture_objects.append({'model': 'conformity.requirement', 'fields': fields})
            for child in children:
                if child.urn in visited:
                    raise CommandError(
                        f'{source_path.name} contains a cyclic requirement reference at '
                        f'{child.urn!r}.'
                    )
                visited.add(child.urn)
                add_requirement(
                    child.ref_id,
                    child.title,
                    child.description,
                    requirement_name,
                    level + 1,
                    child.order,
                    children_by_parent.get(child.urn, []),
                )
            fields['rght'] = left
            left += 1

        add_requirement(
            root_code,
            root_title,
            root_description,
            None,
            0,
            1,
            children_by_parent.get(None, []),
        )
        if len(visited) != len(records):
            raise CommandError(
                f'{source_path.name} contains cyclic or unreachable requirement references.'
            )

        copyright_notice = library.get('copyright')
        header_lines = [
            f'# Generated from CISO Assistant library file: {source_path.name}',
            f'# Library URN: {library.get("urn") or "not provided"}',
        ]
        if copyright_notice:
            for line in str(copyright_notice).splitlines():
                header_lines.append(f'# Source copyright: {line}')
        for parent_urn in sorted(unresolved_parents):
            header_lines.append(
                f'# Unresolved source parent attached to framework root: {parent_urn}'
            )
        fixture_text = '\n'.join(header_lines) + '\n' + yaml.safe_dump(
            fixture_objects,
            allow_unicode=True,
            sort_keys=False,
        )
        return fixture_text, framework_name, len(records) + 1, unresolved_parents

    @staticmethod
    def _required_text(library, field, source_path):
        value = library.get(field)
        if not isinstance(value, str) or not value.strip():
            raise CommandError(f'{source_path.name} has no valid {field}.')
        return value.strip()

    @staticmethod
    def _collection_values(value):
        if isinstance(value, dict):
            return value.values()
        if isinstance(value, list):
            return value
        return ()

    @staticmethod
    def _version(value, source_path):
        if isinstance(value, bool) or value is None:
            raise CommandError(f'{source_path.name} has no numeric library version.')
        if isinstance(value, float):
            if value.is_integer():
                return int(value)
            raise CommandError(
                f'{source_path.name} has unsupported library version {value!r}.'
            )
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            match = re.match(r'\s*(\d+)', str(value))
            if not match:
                raise CommandError(
                    f'{source_path.name} has unsupported library version {value!r}.'
                ) from exc
            return int(match.group(1))

    @staticmethod
    def _root_code(source_path, library):
        slug = re.sub(r'[^A-Za-z0-9]+', '-', source_path.stem).strip('-').lower()
        identity = f'{source_path.name}:{library.get("urn") or library.get("ref_id")}'
        suffix = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:8]
        return f'CISO-{slug[:180]}-{suffix}'
