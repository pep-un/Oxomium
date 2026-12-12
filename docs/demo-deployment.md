# Demo environment deployment

Refs #158 and the eight accepted ADRs. Demo is a disposable instance, not a persistent test or production environment. Each published release and the nightly maintenance operation recreate its application storage. No automatic rollback is performed.

## Architecture and prerequisites

The release workflow scans and publishes the image, captures the registry digest from the exact version push, then calls the reusable demo workflow with that digest, released commit and publication timestamp. A dedicated SSH identity invokes one installed host script. SQLite and uploaded media reside in two explicitly owned Compose volumes. Host Nginx terminates HTTPS and serves a dedicated static bind mount. The application is started only after successful migration and initialization.

Use a dedicated VM or physical host exclusively for demo (mandatory; no production workloads or credentials). Use Docker Engine, Compose v2 (JSON config and wait support), Bash, Python 3, util-linux flock, curl, systemd and host Nginx. Reserve loopback TCP port 8001. Docker access is effectively root-equivalent: do not share these credentials with other installations. Restrict SSH access to the single forced command below and independently review host security. Configure a dedicated bounded filesystem or disk quota for Docker data and static/log storage before enabling public access; do not allow exhaustion of other workloads or the host root filesystem. Configure Nginx TLS and HTTP redirection using the existing host process.

## Bootstrap (authorized maintainer only)

Install the versioned operations files from this repository into /opt/oxomium-demo; do not activate the timer or run a rebuild until the maintainer authorizes deployment. Use a dedicated unprivileged SSH account named oxomium-demo. It MUST NOT have Docker socket/group membership, broad sudo grants or write access to the installation. The root-owned systemd service runs the fixed reconstruction script. Do not grant the demo web user any server access.

- Copy deploy/demo/compose.yaml as compose.yaml, deploy/demo/rebuild-demo.sh as rebuild-demo.sh (executable), and deploy/demo/env.example as .env (mode 0600). Keep /opt/oxomium-demo and operational files owned by root, not writable by group/others; .env mode 0600. The staticfiles subdirectory alone must be writable by the application UID and readable by Nginx.
- Install demo-ssh-gate.sh as /usr/local/libexec/oxomium-demo-ssh and demo-dispatch.sh as /usr/local/libexec/oxomium-demo-dispatch, both root:root mode 0755, with root-controlled parent directories. Install the sudoers example as root:root mode 0440 after validating with visudo. The forced command forwards the request to the fixed root dispatcher; the dispatcher accepts only a validated release identity. Use the authorized_keys example with the actual public key and enforce the restriction also via the sshd_config.example Match User fragment (set PermitUserEnvironment no in the global sshd configuration). Validate with sshd -t before an authorized reload. Keep authorized_keys root-controlled and test that arbitrary commands, forwarding, additional sudo commands and Docker access are denied. Do not activate SSH deployment until authorized.
- Create .demo-instance containing exactly oxomium-demo. Do not use this marker in any other installation.
- Set a unique Django SECRET_KEY, real ALLOWED_HOSTS, DEMO_USERNAME and DEMO_PASSWORD in .env. Keep OXOMIUM_DEMO_INSTANCE=true, DEBUG=False and secure-cookie/TLS settings. The example digest is a placeholder for config validation; the script supplies the real digest. Demo credentials are separate from all infrastructure credentials.
- Create staticfiles/ exclusively for the demo. Ensure the image's non-root application UID/GID can write the directory and Nginx can read/traverse it. Verify the UID/GID with the actual image; do not assume numeric values. Do not symlink or reuse another installation's directory.
- Write the exact public URL (for example https://demo.example.org/demo-health/) to health-url. Ensure HTTPS resolves from both the server and GitHub Actions runner.
- Integrate deploy/demo/nginx.conf.example into the existing HTTPS virtual host. Set X-Forwarded-Proto from the actual trusted proxy connection. Add the documented http-context limit_req_zone and limit_conn_zone directives; tune the per-IP limits after load testing. Test Nginx configuration before reload. Use HSTS on the HTTPS vhost (one year; no preload or subdomain scope by default). Run Django check --deploy with target settings and review warnings before launch.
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

Protect release tags (creation/update/deletion limited to authorized maintainers) and restrict the demo Environment to trusted release refs. Release tags must use vMAJOR.MINOR.PATCH with optional SemVer prerelease, or the existing two-component vMAJOR.MINOR convention; build metadata is not accepted because Docker tags cannot contain '+'. The SSH key, server credentials and Django secrets must never be logged. The server requires no GitHub write permissions. The called deployment job has contents: read; release publication permissions remain separate.

## Rebuild behavior

The host script validates the target marker, actual Compose configuration, storage volume labels/ownership, attached containers, TLS health URL and exact image identity. A server-side flock serializes deployment, nightly rebuild and manual recovery. It pulls and checks the candidate image in a network-disabled, read-only container without mounting the live data and with dummy credentials before stopping the running service; then removes only the explicitly validated dedicated data/media volumes, never arbitrary host paths. It regenerates static assets in the dedicated bind mount.

Django's initialize_demo command is non-destructive, requires demo mode and an empty migrated application database, and runs in a transaction. It invokes loadframeworks and the released demo-data.yaml fixture; it does not duplicate the fixture definition. A standard non-staff, non-superuser account is created from server configuration. Password-change/reset routes are disabled only in demo mode to prevent shared-account lockout. Login and application pages explicitly warn that other visitors can see changes and uploads. The account is shared, not tenant-isolated. Do not enter real data; enforce this operational policy. The public readiness endpoint checks an initialization marker (a permissionless, empty Django group) written in the same transaction as the fixtures and account. A local authenticated Django smoke test exercises login, CSRF, readiness and the main page before the service starts.

After initialization, Compose starts Gunicorn; the script verifies the local running image identity and requires HTTPS 200 with the expected digest from /demo-health/ (no redirects and TLS verification enabled). GitHub Actions independently verifies the same endpoint after release deployments. On success, deployed-release records the digest, commit and timestamp. Nightly resets use that exact identity; superseded release events are rejected. Logs record stages and failures, not secret values.

## Isolated CI reconstruction

The Docker PR check builds the candidate image; main reuses its already built image. The test at deploy/demo/tests/e2e-rebuild.sh runs only on a GitHub-hosted ephemeral runner. It uses a temporary Compose project, loopback registry and local Nginx HTTPS proxy with a synthetic trusted certificate. It changes only the installation root/project and accepted local registry namespace in a temporary copy of the real rebuild script; production guards are unchanged. It performs real migrations, reference/demo fixture loads, account login, data/media/session mutation, nightly reset and a second digest deployment, verifying the baseline and a foreign witness volume. It uses no deployment secrets, remote server, external image publication or release event. The actual published image, SSH, systemd scheduling and live TLS still require acceptance on an authorized target.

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

Known limitations: the canonical fixtures include fixed dates, so their long-term relevance is a separate dataset-maintenance concern. The demo account is shared and not tenant-isolated; other visitors can read uploaded files and changes. Container CPU (2), memory (1 GiB), PID (128) and log rotation limits are conservative starting values. The dedicated host disk quota, Nginx rate limits, secure TLS configuration and actual SSH restrictions are operational prerequisites, not established by CI. Do not enter sensitive data. Systemd missed-run catch-up may cause a rebuild shortly after boot. Host paths, ownership, real TLS, timer operation, privilege isolation and end-to-end behavior must be verified before acceptance.
