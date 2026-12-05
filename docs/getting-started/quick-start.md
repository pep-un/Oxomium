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

Load the ISO/IEC 27001:2022 clauses:

```shell
python manage.py loaddata conformity/fixtures/iso-27001.yaml
```

Annex A controls are in a separate fixture. Both fixtures create or reuse the same ISO 27001 framework and can be loaded in either order:

```shell
python manage.py loaddata conformity/fixtures/iso-27001-annex-a.yaml
```

To load the NIST Cybersecurity Framework fixture:

```shell
python manage.py loaddata conformity/fixtures/nist-csf.yaml
```

To load the ANSSI Guide for a Healthy Information System:

```shell
python manage.py loaddata conformity/fixtures/anssi-ghis.yaml
```

### Generate local fixtures from CISO Assistant libraries

The repository does not bundle CISO Assistant library content. If you have a local CISO Assistant library checkout and are entitled to use its contents, generate one Oxomium fixture per matching source file:

```shell
python manage.py ciso_library_fixtures \
  --source-dir /path/to/ciso-assistant-community/backend/library/libraries \
  --output-dir /tmp/oxomium-ciso-fixtures \
  --family iso \
  --family nis2 \
  --family gdpr \
  --family cra \
  --family ai-act \
  --family cer \
  --family nist \
  --family soc2 \
  --family pci-dss \
  --family itil \
  --family recyf
```

The `nis2` selection includes the 2024/2690 annex library. Mapping files, presets, and non-framework libraries are excluded. If a source file refers to a parent node that it does not contain, the converter attaches that requirement to the framework root and records the unresolved URN in the generated file. Each generated YAML can be loaded independently, or all generated fixtures can be loaded together:

```shell
python manage.py loaddata /tmp/oxomium-ciso-fixtures/*.yaml
```

Generated files retain the source copyright notice. Review each source library's terms before redistributing generated fixtures; keep generated content outside this repository unless its terms permit bundling it. The framework version field uses the CISO Assistant library version, while the source framework name retains its edition.

Use `--force` to replace generated files when rerunning the conversion.

For Docker deployments, run both ISO fixture commands inside the application container:

```shell
docker compose exec web python manage.py loaddata conformity/fixtures/iso-27001.yaml
docker compose exec web python manage.py loaddata conformity/fixtures/iso-27001-annex-a.yaml
```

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
