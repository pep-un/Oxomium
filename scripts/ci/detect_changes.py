"""Determine independent Docker and OCI validation scopes."""
import html
import json
import os
import re
import subprocess

DOCKER = re.compile(
    r"^(Dockerfile$|\.dockerignore$|compose\.ya?ml$|\.env\.example$|docker/|deploy/|"
    r"conformity/demo\.py$|conformity/management/commands/"
    r"(initialize_demo|smoke_demo|loadframeworks|tagframeworks|describeframeworks)\.py$|"
    r"conformity/fixtures/|oxomium/(settings|urls)\.py$|"
    r"\.github/workflows/(ci-main|ci-pull-request|validate-pr|validate-develop|deploy-demo|release)\.yml$|"
    r"\.github/requirements-ci[^/]*\.txt$|\.github/actions/|scripts/ci/|tests/ci/|scripts/validate_release_tag\.sh$)"
)
OCI = re.compile(
    r"^(Dockerfile|\.dockerignore|requirements\.txt|docker/|"
    r"\.github/workflows/(release|docker-publish|publish-dev-image|ci-pull-request|validate-pr|validate-develop)\.yml$|"
    r"\.github/requirements-ci[^/]*\.txt$|\.github/actions/|scripts/ci/|tests/ci/|scripts/validate_release_tag\.sh$)"
)


def decisions(paths):
    """Return matched filenames for each independent scope."""
    return {"docker": [p for p in paths if DOCKER.search(p)],
            "oci": [p for p in paths if OCI.search(p)]}


def main():
    """Compare the exact PR base and head, including deleted/renamed paths."""
    base, head = (os.environ[key] for key in ("BASE_SHA", "HEAD_SHA"))
    for sha in (base, head):
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("Invalid PR revision")
    changed = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, head, "--"]
    )
    paths = [os.fsdecode(p) for p in changed.split(b"\0") if p]
    matches = decisions(paths)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for scope, files in matches.items():
            output.write(f"{scope}={'true' if files else 'false'}\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write("### Change detection\n")
        for scope, files in matches.items():
            summary.write(f"**{scope.upper()}**: {'Required' if files else 'Skipped — no matching paths'}\n\n")
            if files:
                summary.write("<pre>" + html.escape(json.dumps(files, ensure_ascii=True, indent=2)) + "</pre>\n")


if __name__ == "__main__":
    main()
