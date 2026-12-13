# Quick start

This guide describes a practical first workflow after installing Oxomium.

## 1. Sign in

Open the Oxomium instance and sign in with an account allowed to manage the application.

For administrative operations, the Django administration interface is available under:

```text
/django-backend/
```

## 2. Create an organization

From the Oxomium interface:

1. open **Organizations**;
2. create a new organization;
3. complete the organization information and save it.

An organization is the main scope used to evaluate conformity and to manage audits, controls, findings, actions, and indicators.

## 3. Add a framework

There are two common ways to start with a framework.

### Load a framework shipped with Oxomium

The framework fixtures use natural keys, so they can be loaded without relying on database-specific primary keys.

After database migrations, load all bundled reference frameworks, their editorial descriptions and curated tags at once, without the sample/demo data:

```shell
python manage.py loadframeworks
```

Load the ISO/IEC 27001:2022 clauses:

```shell
python manage.py loaddata conformity/fixtures/fixture-ISO-27001-2022-clauses.yaml
```

Annex A controls are in a separate fixture. Both fixtures create or reuse the same ISO 27001 framework and can be loaded in either order:

```shell
python manage.py loaddata conformity/fixtures/fixture-ISO-27001-2022-annex-a.yaml
```

To load the NIST Cybersecurity Framework fixture:

```shell
python manage.py loaddata conformity/fixtures/fixture-NIST-cybersecurity-framework.yaml
```

To load the ANSSI Guide for a Healthy Information System:

```shell
python manage.py loaddata conformity/fixtures/fixture-ANSSI-ghis.yaml
```

`conformity/fixtures/frameworks.yaml` lists the reference fixtures; `loadframeworks` imports them without duplicating their contents. Framework filenames follow `fixture-<editor>-<name>.yaml` (for example, `fixture-EU-ai-act.yaml` and `fixture-ISO-9001-2015.yaml`). The manifest excludes `demo-data.yaml` and `test-policy.yaml`. To load all frameworks in Docker:

```shell
docker compose exec web python manage.py loadframeworks
```

For a database that already contains reference frameworks, or after loading individual fixtures, run `python manage.py tagframeworks` (or `docker compose exec web python manage.py tagframeworks`). This adds curated tags to matching framework names, preserves custom tags and does not reload requirements. The catalog is in `conformity/fixtures/framework-tags.yaml`.

For existing reference frameworks or individual fixture imports, `python manage.py describeframeworks` fills missing descriptions without replacing custom descriptions or reloading requirements. Use the same command through `docker compose exec web` for Docker deployments.

### Load fictional demonstration data independently

The demo fixture is self-contained and can be loaded independently of the reference framework fixtures. It includes a small demonstration framework, three fictional organizations, conformity assessments, audits, findings, actions, controls, and control points.

Natural keys identify fixture objects and their relationships by stable model values rather than database-specific primary keys.

```shell
python manage.py loaddata conformity/fixtures/demo-data.yaml
```

To export Oxomium data with natural foreign and primary keys:

```shell
python manage.py dumpdata conformity --natural-foreign --natural-primary > conformity-export.json
```

For Docker deployments:

```shell
docker compose exec web python manage.py loaddata conformity/fixtures/demo-data.yaml
```

Loading a fixture changes application data. Review the fixture and back up an existing production database before loading data into an established instance.

### Create or import a framework

Frameworks and requirements can also be managed through the Django administration interface.

1. Open **Frameworks** and create the framework.
2. Open **Requirements**.
3. Use the import/export actions provided by the Django import/export integration to obtain or populate a dataset.
4. Import the completed requirements into Oxomium.

The exact columns available during import/export follow the current Oxomium data model.

## 4. Apply the framework to the organization

Edit the organization and associate the relevant framework.

Oxomium then creates the conformity data needed to evaluate the framework requirements for that organization.

## 5. Start the assessment

Once the organization and framework are available, the main functional areas can be used together:

- **Conformity** to evaluate framework requirements;
- **Audits** and **Findings** to record assessment activity and observations;
- **Controls** and **Control points** to track verification activities;
- **Actions** to manage remediation work;
- **Indicators** to track measurable values over time.

A useful starting sequence is to establish the conformity baseline first, then record controls, audits, findings, actions, and indicators as needed.

## Next steps

- [Installation documentation](../installation/main.md)
- [Upgrade and maintenance](../operations/upgrade.md)
- [Security architecture](../security/architecture.md)
