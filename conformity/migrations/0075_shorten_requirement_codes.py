import hashlib
import re

from django.db import migrations, models
from django.utils.translation import gettext_lazy as _


_STOP_WORDS = {
    'a', 'an', 'and', 'by', 'for', 'from', 'in', 'of', 'on', 'the', 'to', 'with',
}


def _short_code(code, title, framework_name, parent_name, used_codes):
    normalized = re.sub(r'[^A-Za-z0-9]', '', code).upper()
    if normalized and len(normalized) <= 10 and normalized not in used_codes:
        return normalized

    tokens = re.findall(r'[A-Za-z0-9]+', title or '')
    mnemonic = []
    for token in tokens:
        if token.lower() in _STOP_WORDS:
            continue
        if token.isupper() and len(token) <= 4:
            mnemonic.append(token)
        elif any(character.isdigit() for character in token):
            mnemonic.append(token.upper()[:2])
        else:
            mnemonic.append(token[0].upper())
    prefix = ''.join(mnemonic)[:4]
    if not prefix:
        code_tokens = re.findall(r'[A-Za-z0-9]+', code)
        prefix = ''.join(
            token[0].upper()
            for token in code_tokens
            if token.lower() not in {'ciso', 'and', 'the', 'with'}
        )[:4]
    prefix = prefix or 'REQ'

    if prefix not in used_codes:
        return prefix

    seed = '\x1f'.join((framework_name, parent_name or '', code, title or ''))
    digest = hashlib.sha256(seed.encode('utf-8')).hexdigest().upper()
    for digest_length in range(2, 11 - len(prefix) + 1):
        candidate = prefix + digest[:digest_length]
        if candidate not in used_codes:
            return candidate
    raise RuntimeError(f'Unable to shorten requirement code {code!r} without a sibling collision.')


def shorten_requirement_codes(apps, schema_editor):
    alias = schema_editor.connection.alias
    Framework = apps.get_model('conformity', 'Framework')
    Requirement = apps.get_model('conformity', 'Requirement')
    framework_names = dict(
        Framework.objects.using(alias).values_list('pk', 'name')
    )
    rows = list(
        Requirement.objects.using(alias)
        .order_by('tree_id', 'lft', 'pk')
        .values('pk', 'code', 'name', 'framework_id', 'parent_id', 'title')
    )
    rows_by_pk = {row['pk']: row for row in rows}

    siblings = {}
    for row in rows:
        group = (row['framework_id'], row['parent_id'])
        siblings.setdefault(group, []).append(row)

    root_codes = {
        str(row['code'] or '')
        for row in rows
        if row['parent_id'] is None and len(str(row['code'] or '')) <= 10
    }
    root_codes.update(
        row['name']
        for row in rows
        if row['parent_id'] is None and len(row['name']) <= 10
    )
    code_updates = {}
    ordered_groups = sorted(
        siblings.items(),
        key=lambda item: (
            framework_names[item[0][0]],
            rows_by_pk[item[0][1]]['name'] if item[0][1] else '',
        ),
    )
    for (framework_id, parent_id), group_rows in ordered_groups:
        group_rows.sort(key=lambda row: (str(row['code'] or ''), row['title'] or ''))
        used_codes = root_codes if parent_id is None else {
            str(row['code'] or '')
            for row in group_rows
            if len(str(row['code'] or '')) <= 10
        }
        parent_name = rows_by_pk[parent_id]['name'] if parent_id else None
        framework_name = framework_names[framework_id]
        for row in group_rows:
            code = str(row['code'] or '')
            if len(code) <= 10:
                continue
            shortened = _short_code(
                code,
                row['title'],
                framework_name,
                parent_name,
                used_codes,
            )
            if len(shortened) > 10 or shortened in used_codes:
                raise RuntimeError(f'Invalid shortened requirement code {shortened!r}.')
            code_updates[row['pk']] = shortened
            used_codes.add(shortened)

    new_names = {}
    for row in rows:
        pk = row['pk']
        parent = rows_by_pk.get(row['parent_id'])
        parent_name = new_names[parent['pk']] if parent else None
        parent_name_changed = parent and parent_name != parent['name']
        code = code_updates.get(pk, str(row['code'] or ''))
        if pk in code_updates or parent_name_changed:
            name = f'{parent_name}-{code}' if parent else code
        else:
            name = row['name']
        if len(name) > 255:
            raise RuntimeError(f'Shortened requirement name exceeds 255 characters: {name!r}.')
        new_names[pk] = name

    seen_names = {}
    for pk, name in new_names.items():
        if name in seen_names and seen_names[name] != pk:
            raise RuntimeError(f'Shortened requirement names are not unique: {name!r}.')
        seen_names[name] = pk

    changed_names = {
        row['pk']: new_names[row['pk']]
        for row in rows
        if row['name'] != new_names[row['pk']]
    }
    if not code_updates and not changed_names:
        return

    reserved_names = set(
        Requirement.objects.using(alias).values_list('name', flat=True)
    )
    temporary_names = {}
    for pk in changed_names:
        temporary_name = f'__requirement_code_migration_0075_{pk}__'
        while temporary_name in reserved_names:
            temporary_name += '_'
        reserved_names.add(temporary_name)
        temporary_names[pk] = temporary_name

    for pk, temporary_name in temporary_names.items():
        Requirement.objects.using(alias).filter(pk=pk).update(name=temporary_name)
    for pk, code in code_updates.items():
        Requirement.objects.using(alias).filter(pk=pk).update(code=code)
    for pk, name in changed_names.items():
        Requirement.objects.using(alias).filter(pk=pk).update(name=name)


class Migration(migrations.Migration):

    dependencies = [
        ('conformity', '0074_alter_requirement_code_and_name_max_length'),
        ('conformity', '0073_evidence'),
    ]

    operations = [
        migrations.RunPython(shorten_requirement_codes, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='requirement',
            name='code',
            field=models.CharField(blank=True, max_length=10),
        ),
        migrations.AlterField(
            model_name='framework',
            name='type',
            field=models.CharField(
                choices=[
                    ('INT', _('International Standard')),
                    ('LAW', _('Law')),
                    ('NAT', _('National Standard')),
                    ('TECH', _('Technical Standard')),
                    ('RECO', _('Technical Recommendation')),
                    ('POL', _('Internal Policy')),
                    ('OTHER', _('Other')),
                ],
                default='OTHER',
                max_length=5,
            ),
        ),
    ]
