"""Render an isolated CI copy of the demo rebuild script.

Only the five known environment-specific lines may change; fail if the
production script no longer matches the expected contract.
"""
import argparse
from pathlib import Path
import re
import shlex


def render_rebuild(source, root, project):
    """Adapt only the root, project checks and local registry namespace."""
    if not re.fullmatch(r'oxomium-e2e-[a-z0-9]+', project):
        raise ValueError('Invalid isolated test project')
    root = Path(root)
    if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError('Test installation root must be an existing canonical directory')
    changes = {
        'readonly ROOT=/opt/docker/rootless/oxomium-demo PROJECT=oxomium-demo':
            f'readonly ROOT={shlex.quote(str(root))} PROJECT={project}',
        r"readonly IMAGE_PATTERN='^docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}$'":
            r"readonly IMAGE_PATTERN='^(10\.0\.2\.2|127\.0\.0\.1):5000/oxomium@sha256:[0-9a-f]{64},
        'require(c.get("name") == "oxomium-demo")':
            f'require(c.get("name") == "{project}")',
        'readonly STORAGE=/var/opt/oxomium-demo/storage STATE=/var/opt/oxomium-demo/state':
            f'readonly STORAGE={shlex.quote(str(root / "storage"))} STATE={shlex.quote(str(root / "state"))}',
        'readonly DATA_ROOT=/var/lib/docker-rootless':
            f'readonly DATA_ROOT={shlex.quote(str(root / "docker-data" / "engine"))}',
    }
    lines = source.splitlines(keepends=True)
    for original in changes:
        if sum(line.removesuffix('\n') == original for line in lines) != 1:
            raise ValueError(f'Unexpected production script contract: {original}')
    # One pass over original lines; never rewrite a value inserted earlier.
    return ''.join(
        changes.get(line.removesuffix('\n'), line.removesuffix('\n'))
        + ('\n' if line.endswith('\n') else '')
        for line in lines
    )


def main():
    """Write the adapted script to stdout without executing it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('root', type=Path)
    parser.add_argument('project')
    args = parser.parse_args()
    print(render_rebuild(args.source.read_text(encoding='utf-8'), args.root, args.project),
          end='')


if __name__ == '__main__':
    main()
",
        'require(c.get("name") == "oxomium-demo")':
            f'require(c.get("name") == "{project}")',
        'readonly STORAGE=/var/opt/oxomium-demo/storage STATE=/var/opt/oxomium-demo/state':
            f'readonly STORAGE={shlex.quote(str(root / "storage"))} STATE={shlex.quote(str(root / "state"))}',
        'readonly DATA_ROOT=/var/lib/docker-rootless':
            f'readonly DATA_ROOT={shlex.quote(str(root / "docker-data" / "engine"))}',
    }
    lines = source.splitlines(keepends=True)
    for original in changes:
        if sum(line.removesuffix('\n') == original for line in lines) != 1:
            raise ValueError(f'Unexpected production script contract: {original}')
    # One pass over original lines; never rewrite a value inserted earlier.
    return ''.join(
        changes.get(line.removesuffix('\n'), line.removesuffix('\n'))
        + ('\n' if line.endswith('\n') else '')
        for line in lines
    )


def main():
    """Write the adapted script to stdout without executing it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('root', type=Path)
    parser.add_argument('project')
    args = parser.parse_args()
    print(render_rebuild(args.source.read_text(encoding='utf-8'), args.root, args.project),
          end='')


if __name__ == '__main__':
    main()
