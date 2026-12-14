"""Validate and resolve curated metadata for versioned frameworks."""
from django.core.management.base import CommandError


def catalog_entries(mapping):
    """Expand versioned mappings; accept unambiguous legacy name-only entries."""
    if not isinstance(mapping, dict):
        raise ValueError('Expected a mapping')
    entries = []
    for name, value in mapping.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError('Invalid framework name')
        if isinstance(value, dict):
            if not value:
                raise ValueError('Missing framework versions')
            for version, payload in value.items():
                if not isinstance(version, str) or not version.strip():
                    raise ValueError('Versions must be non-empty strings')
                entries.append((name, version, payload))
        else:
            entries.append((name, None, value))
    return entries


def matching_frameworks(queryset, name, version):
    matches = queryset.filter(name=name)
    if version is not None:
        return matches.filter(version=version)
    if matches.count() > 1:
        raise CommandError(f'Ambiguous framework name: {name}; specify a version.')
    return matches
