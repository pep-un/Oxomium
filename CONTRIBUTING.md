# Contributing to Oxomium

Supported Python versions are 3.11–3.14. CI uses 3.14 as the current version.

Contributions are welcome. Please keep changes focused, tested, and easy to review.

## Before starting

- Check existing issues and pull requests to avoid duplicate work.
- Open or reference an issue for significant changes so the scope is clear.
- Base your work on the latest `develop` branch.
- Keep unrelated refactoring or formatting out of a functional change.

## Development setup

Create a virtual environment and install the project dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install --require-hashes --only-binary=:all: -r requirements.lock -r requirements-ci.lock
```

Set a local `SECRET_KEY` before running Django (for example, in an untracked `.env` file). Generate a unique value with `python scripts/generate_django_secret_key.py`. The application has no default secret key.

On Windows, activate the virtual environment with the appropriate command for your shell.

## Making changes

- Add or update tests for changed behaviour.
- Include Django migrations when model changes require them.
- Keep commits and pull requests scoped to one coherent change.
- Follow the existing project structure and coding conventions. Tool configuration that belongs in `pyproject.toml` should be kept there.
- Do not commit local configuration, credentials, virtual environments, caches, or generated files unless they are intentionally part of the project.

## Checks before opening a pull request

Run the test suite:

```bash
python manage.py test
```

Verify that model changes do not leave uncommitted migrations:

```bash
python manage.py makemigrations --check --dry-run
```

When modifying Python code, run Pylint with the project settings:

```bash
pylint -E --load-plugins pylint_django --django-settings-module=oxomium --ignore-paths='.*/migrations/' --ignore=__init__.py,manage.py $(git ls-files '*.py')
```

For Docker-impacting changes, also validate the Compose configuration and container build:

~~~bash
cp .env.example .env
docker compose config --quiet
docker compose --project-directory . -f deploy/docker/system-nginx.yaml config --quiet
docker compose --project-directory . -f deploy/docker/integrated-nginx.yaml config --quiet
docker compose build web
~~~

See [docs/development/ci.md](docs/development/ci.md) for the complete CI/CD trigger model, required checks, Docker-validation policy and maintainer guidance.

## Pull requests

- Target `develop` for normal changes; use squash merging for temporary branches.
- Release PRs target `main` from `develop` and use a merge commit. Keep both permanent branches; merge `main` back into `develop` after publication.
- Set `VERSION` to a new version before a release PR. Both stable and prerelease versions are published from `main` after successful integration CI. An unchanged version does not publish again.
- Use a clear title and explain the purpose and scope of the change.
- Link the relevant issue when one exists.
- Describe how the change was tested.
- Call out migrations, dependency changes, or compatibility considerations when relevant.
- Address review feedback with focused follow-up commits or an updated branch.

## Contribution workflow and responsibilities

This process applies to human and AI contributors. AI-specific role instructions are in [AGENTS.md](AGENTS.md); detailed guides are under [docs/ai/](docs/ai/).

We use a lightweight Kanban-inspired flow: **Backlog → Ready → In Progress → In Review → Ready for Acceptance → Done**. These are working states, not mandatory ceremonies. Keep work in progress small and make blockers visible. Start with one active implementation per contributor and prioritize finishing reviews over starting new work. The maintainer orders the backlog and approves Ready, acceptance and closure; contributors record progress and blockers in the issue. Revisit the workflow when delays recur; no mandatory sprint or ceremony.

**Definition of Ready (working agreement):** objective and business value clear; scope and testable acceptance criteria recorded; material blockers resolved; dependencies identified. It is not a formal Scrum requirement.

**Definition of Done (Oxomium policy):** relevant tests and checks completed with evidence, code reviewed, documentation and migrations addressed, acceptance criteria evaluated, business acceptance explicitly recorded by the responsible human, and PR merged. Passing CI alone does not imply business acceptance.

For public repositories, report suspected exploitable vulnerabilities privately to the maintainer using GitHub private vulnerability reporting if enabled; do not publish sensitive evidence in issues.

Use the GitHub feature/bug templates to capture expected behavior, edge cases and acceptance tests. Link the issue in the PR, map acceptance criteria to verification evidence and clearly disclose checks that could not run. Changes with material security impact require security review; cross-cutting design changes warrant architect/tech-lead review. Do not merge, deploy or close issues without appropriate authorization.

### Reference practices

- [Agile Manifesto principles](https://agilemanifesto.org/principles.html): feedback, simplicity and adaptation.
- [Scrum Guide](https://scrumguides.org/scrum-guide.html): transparent backlog and Definition of Done.
- [Kanban Guide](https://kanbanguides.org/): visible workflow and explicit policies.
- [DORA](https://dora.dev/): small changes, continuous integration and delivery performance.
- [OWASP ASVS](https://owasp.org/www-project-application-security-verification-standard/): risk-based application security checks.
