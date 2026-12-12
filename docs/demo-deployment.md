# Demo environment deployment

Refs #158 and the eight accepted ADRs. Demo is a disposable instance, not a persistent test or production environment. Each published release and the nightly maintenance operation recreate its application storage. No automatic rollback is performed.

## Architecture and prerequisites

The release workflow scans and publishes the image, captures the registry digest from the exact version push, then calls the reusable demo workflow with that digest, released commit and publication timestamp. A dedicated SSH identity invokes one installed host script. SQLite and uploaded media reside in two explicitly owned Compose volumes. Host Nginx terminates HTTPS and serves a dedicated static bind mount. The application is started only after successful migration and initialization.

Use a dedicated host or otherwise isolated Docker daemon with Docker Engine, Compose v2 (JSON config and wait support), Bash, Python 3, util-linux flock, curl, systemd and host Nginx. Reserve loopback TCP port 8001. Docker access is effectively root-equivalent: do not share these credentials with other installations. Restrict SSH access to the intended deployment account and independently review host security. Configure Nginx TLS and HTTP redirection using the existing host process.

## Bootstrap (authorized maintainer only)

Install the versioned operations files from this repository into /opt/oxomium-demo; do not activate the timer or run a rebuild until the maintainer authorizes deployment. Use a dedicated account named oxomium-demo for SSH and the systemd service. Grant only the access necessary for this dedicated Docker daemon and deployment directory; Docker socket access is privileged. Do not grant the demo web user any server access.

- Copy deploy/demo/compose.yaml as compose.yaml, deploy/demo/rebuild-demo.sh as rebuild-demo.sh (executable), and deploy/demo/env.example as .env (mode 0600). Keep the directory, scripts and configuration controlled by trusted operators and writable only as needed for state/lock files.
- Create .demo-instance containing exactly oxomium-demo. Do not use this marker in any other installation.
- Set a unique Django SECRET_KEY, real ALLOWED_HOSTS, DEMO_USERNAME and DEMO_PASSWORD in .env. Keep OXOMIUM_DEMO_INSTANCE=true, DEBUG=False and secure-cookie/TLS settings. The example digest is a placeholder for config validation; the script supplies the real digest. Demo credentials are separate from all infrastructure credentials.
- Create staticfiles/ exclusively for the demo. Ensure the image's non-root application UID/GID can write the directory and Nginx can read/traverse it. Verify the UID/GID with the actual image; do not assume numeric values. Do not symlink or reuse another installation's directory.
- Write the exact public URL (for example https://demo.example.org/demo-health/) to health-url. Ensure HTTPS resolves from both the server and GitHub Actions runner.
- Integrate deploy/demo/nginx.conf.example into the existing HTTPS virtual host. Set X-Forwarded-Proto from the actual trusted proxy connection. Test Nginx configuration before reload.
- Install the service and timer in /etc/systemd/system. Confirm the host timezone with timedatectl. The timer runs at 03:00 server local time; Persistent=true catches up a missed occurrence after downtime. Enable it only after the first successful authorized deployment.
- Keep host operations files in sync with this repository through a separate authorized administrative update under the same lock, before publishing a release that requires changed operations files. The CD workflow invokes the already provisioned script rather than silently overwriting host configuration.

If migrating an existing demo using bind-mounted SQLite storage, stop the old stack and review its paths separately. Do not delete the old bind mounts with this script. Only migrate to the new dedicated project after explicit authorization. Never transfer production data into demo.

## GitHub Environment

Create the Environment named demo. Limit permitted deployments to trusted release refs and configure any required approvals. Set:

| Name | Type | Meaning |
| --- | --- | --- |
| DEMO_SSH_PRIVATE_KEY | Secret | Dedicated deployment key |
| DEMO_SSH_KNOWN_HOSTS | Secret | Independently verified host key (include port when nonstandard) |
| DEMO_HOST | Variable | Server hostname or IPv4 |
| DEMO_SSH_USER | Variable | Dedicated deployment account |
| DEMO_SSH_PORT | Variable | Default 22 |
| DEMO_DEPLOY_PATH | Variable | /opt/oxomium-demo (fixed, optional) |
| DEMO_HEALTHCHECK_URL | Variable | Same HTTPS /demo-health/ URL as host health-url |

The SSH key, server credentials and Django secrets must never be logged. The server requires no GitHub write permissions. The called deployment job has contents: read; release publication permissions remain separate.

## Rebuild behavior

The host script validates the target marker, actual Compose configuration, storage volume labels/ownership, attached containers, TLS health URL and exact image identity. A server-side flock serializes deployment, nightly rebuild and manual recovery. It pulls and checks the candidate image before stopping the running service; then removes only the explicitly validated dedicated data/media volumes, never arbitrary host paths. It regenerates static assets in the dedicated bind mount.

Django's initialize_demo command is non-destructive, requires demo mode and an empty migrated application database, and runs in a transaction. It invokes loadframeworks and the released demo-data.yaml fixture; it does not duplicate the fixture definition. A standard non-staff, non-superuser account is created from server configuration. Password-change/reset routes are disabled only in demo mode to prevent shared-account lockout. Login and application pages display a data-loss/privacy notice.

After initialization, Compose starts Gunicorn; the script verifies the local running image identity and requires HTTPS 200 with the expected digest from /demo-health/ (no redirects and TLS verification enabled). GitHub Actions independently verifies the same endpoint after release deployments. On success, deployed-release records the digest, commit and timestamp. Nightly resets use that exact identity; superseded release events are rejected. Logs record stages and failures, not secret values.

## Manual recovery and verification

Authorized operator commands (these destroy demo application data; never run against another environment):

    /opt/oxomium-demo/rebuild-demo.sh nightly
    /opt/oxomium-demo/rebuild-demo.sh recover IMAGE_REF RELEASE_SHA PUBLISHED_AT

Use a verified compatible image digest and its original commit/timestamp. The recover mode intentionally permits an older explicitly selected release. A failed destructive rebuild leaves rebuild-pending; nightly maintenance refuses to run until explicit recovery or a successful new release. No automatic rollback. Failures before stopping the service should preserve the current instance; failures after startup cause the script to stop the new web service. Inspect the journal, confirm the cause and retry under the same lock.

Read-only diagnostics:

    systemctl list-timers oxomium-demo-reset.timer
    journalctl -u oxomium-demo-reset.service
    docker ps --filter label=com.docker.compose.project=oxomium-demo
    cat /opt/oxomium-demo/deployed-release

Check TLS without insecure overrides; the /demo-health/ response should be the expected digest. Confirm the demo login, intended user features and lack of administrative access, reference and fictional data, attachments and sessions reset, timer timezone and concurrency on an isolated candidate host. Exercise invalid marker, foreign volume, failed publication, failed migrations/fixtures and failed HTTPS without touching live data. Record AC-01–25 evidence and manual scenarios MT-01–05 in #158. Passing CI does not authorize deployment or acceptance.

Known limitations: the canonical fixtures include fixed dates, so their long-term relevance is a separate dataset-maintenance concern. The demo account is shared and not tenant-isolated. Do not enter sensitive data. Systemd missed-run catch-up may cause a rebuild shortly after boot. Host paths, ownership, real TLS, timer operation, privilege isolation and end-to-end behavior must be verified before acceptance.
