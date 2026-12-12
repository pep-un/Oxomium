# Demo environment deployment — Debian 13 shared host (revised ADR-09)

Refs #158 and #184. The demo is disposable: each successfully published release and each nightly reconstruction restores reference frameworks, fictional fixtures and the non-admin demo account. Do not enter real or sensitive data. This guide describes authorized provisioning, not permission to deploy.

## Architecture and trust boundary

The release job scans/publishes the exact image and passes its registry digest to the reusable CD workflow. SSH account `oxomium-demo` can only submit `trigger IMAGE_REF RELEASE_SHA PUBLISHED_AT` through a root-owned forced command. The command connects to `/run/oxomium-demo/deploy.sock`, a root-controlled systemd Unix socket. The activated service authenticates the peer UID, independently validates the fixed request grammar, executes the common reconstruction as `docker-rootless` and returns the actual exit status. It never evaluates request text as shell code. Logs go to the journal. Both release and nightly executions share the same lock.

The existing shared rootless Docker daemon is the only permitted engine. The SSH identity has no Docker socket, sudo, deployment configuration or writable home access. The runtime identity, by contrast, necessarily has authority over all workloads on its shared daemon. Rootless is not a VM; other workloads and the kernel are shared. Do not deploy until the residual shared-daemon risk, network isolation and disk budget have been reviewed.

### Target host contract

| Resource | Value |
| --- | --- |
| Host | Debian 13 dysprosium |
| SSH account | oxomium-demo (UID/GID 1003) |
| Runtime | docker-rootless (UID/GID 1002), linger enabled |
| Docker socket | /run/user/1002/docker.sock |
| Docker data root | /var/lib/docker-rootless (existing containerd overlayfs) |
| Config root | /opt/docker/rootless/oxomium-demo |
| State | /var/opt/oxomium-demo/state |
| Bounded storage | /var/opt/oxomium-demo/storage, ext4 loop filesystem, 4 GiB |
| Public endpoint | https://demo.oxomium.org |
| Backend | /var/opt/oxomium-demo/storage/run/gunicorn.sock (Unix socket; no TCP port) |
| Schedule / application timezone | 03:00 UTC / UTC |
| Locale | en-us |
| Container resource limits | 2 CPUs, 1 GiB RAM, 128 tasks, 64 MiB /tmp, read-only rootfs |
| Container logs | json-file, 10m × 3 per container |
| Shared Docker image store | No per-project hard quota; minimum 2 GiB free before pull and before deletion |

The deployment must not modify the rootful daemon, existing rootless daemon configuration, unrelated containers, images, networks, or volumes. Do not install a second production daemon or apply a whole-user-slice resource cap to the shared runtime. The example daemon configuration documents the existing data-root only, not a file to overwrite.

## Administrator provisioning

Verify Debian packages, Docker/Compose versions, rootless prerequisites, systemd linger, cgroup v2 with CPU/memory/PIDs delegation, socket/data root, free space and socket path permissions. The daemon must be rootless with verified owner and canonical socket; never fall back to another context. Inspect:

    runuser -u docker-rootless -- docker --host unix:///run/user/1002/docker.sock info
    findmnt -T /var/lib/docker-rootless
    ss -lntp
    timedatectl

Ensure the SSH-only account is unprivileged with a valid local shell for the forced command, root-owned home (0750, group oxomium-demo), no sudo or docker group, no unrelated keys. Verify neither Docker socket nor configuration/state is accessible to this account. The already installed runtime account and its subordinate UID/GID mappings are retained.

### Bounded storage

On Dysprosium the 4 GiB ext4 filesystem is already provisioned and mounted by systemd; do not recreate or format it. For a new, empty installation only, an administrator can allocate a 4 GiB file, create ext4 and mount it with loop,nosuid,nodev,noexec. Reserve the actual space before deployment. An unmounted storage directory must be root-owned mode 000. Example fstab entry:

    /var/opt/oxomium-demo/storage.img /var/opt/oxomium-demo/storage ext4 loop,nosuid,nodev,noexec,nofail 0 0

Mount via the system manager, not in an isolated SSH mount namespace:

    systemctl daemon-reload
    systemctl start "$(systemd-escape --path --suffix=mount /var/opt/oxomium-demo/storage)"

The root-owned mount root is 0755, and has a root-owned 0644 .demo-storage file containing exactly oxomium-demo. Create data/, media/, staticfiles/ and run/ **inside the mounted filesystem**, owned by the actual mapped application UID/GID. On the observed image the internal UID/GID are 100:101 and host mapping is 296707:296708. Verify again for the candidate release; do not chown unrelated data. Use 0750 for data/media and 0755 for staticfiles. Use 0700 for run/ and grant Nginx traversal only with an ACL (`setfacl -m u:www-data:--x /var/opt/oxomium-demo/storage/run`). The Gunicorn socket is created by the mapped application identity with mode 0777; access is bounded by the containing directory. Verify Nginx can connect and other unprivileged identities cannot traverse. Confirm Nginx traversal/read and application write access. State/ and storage.img are outside disposable storage; image layers, rootless daemon metadata and host logs are outside the 4 GiB cap.

The user manager must attempt to mount before starting the shared daemon; install the following root-owned drop-in at /etc/systemd/system/user@1002.service.d/oxomium-storage.conf, using the escaped unit name generated by systemd-escape:

    [Unit]
    Wants=var-opt-oxomium\x2ddemo-storage.mount
    After=var-opt-oxomium\x2ddemo-storage.mount

Wants rather than Requires keeps unrelated rootless workloads independent of a failed demo mount. Check both PID 1 and the dockerd mount namespace using findmnt -N PID -T /var/opt/oxomium-demo/storage. If a mount is missing in the daemon namespace, stop and arrange authorized maintenance; do not weaken permissions or modify propagation globally. A controlled daemon restart may be needed after the mount becomes visible to systemd. Test ordering on a later authorized reboot. Both demo services independently require the mount; the rebuild also checks identity, separate device, capacity, absence of nested mounts and visibility in the actual container. Never execute it with the underlying unmounted directory.

### Install protected deployment files

Install only the reviewed revision; do not overwrite unrelated applications. The root-owned /opt/docker/rootless directory may be group-writable by docker-rootless if sticky (1770); protect all ancestors against unauthorized renames. The root-owned demo directory is root:docker-rootless 0750.

| Path | Owner / mode |
| --- | --- |
| /opt/docker/rootless/oxomium-demo/compose.yaml, .demo-instance, health-url | root:docker-rootless 0640 |
| /opt/docker/rootless/oxomium-demo/.env | root:docker-rootless 0640 |
| /opt/docker/rootless/oxomium-demo/scripts/ | root:docker-rootless 0750 |
| /opt/docker/rootless/oxomium-demo/scripts/rebuild-demo.sh | root:docker-rootless 0750 |
| /var/opt/oxomium-demo/state/ | docker-rootless:docker-rootless 0700 |
| /var/opt/oxomium-demo/storage/.demo-storage | root:root 0644 |
| /usr/local/libexec/oxomium-demo-ssh | root:root 0755 |
| /usr/local/libexec/oxomium-demo/trigger_socket.py | root:root 0644 |

Set .demo-instance and .demo-storage to exactly oxomium-demo. Set health-url to https://demo.oxomium.org/demo-health/. The deployment script creates state files with mode 0600; never fabricate a successful deployment record.

Use env.example with a unique secret, configured public demo account, correct ALLOWED_HOSTS, DEBUG=False and secure-cookie/TLS settings. The public demo account must be non-admin and shared-account password management must be disabled. Never log the secret key or SSH key. The image reference in .env is only a placeholder/initial configuration; the script exports the exact successful release digest and nightly reuses recorded state.

## SSH, systemd and GitHub Environment

Install demo-ssh-gate.sh at /usr/local/libexec/oxomium-demo-ssh and trigger_socket.py as listed above. Install oxomium-demo-deploy.socket, oxomium-demo-deploy@.service, oxomium-demo-reset.service and oxomium-demo-reset.timer in /etc/systemd/system, root:root 0644. These are **system** units with User=docker-rootless, not user units or root execution of the rebuild. Review the UID-specific paths for any other host. The units restrict filesystem writes to state; the separate existing Docker daemon mounts the bounded application storage. Validate:

    systemd-analyze verify /etc/systemd/system/oxomium-demo-{deploy.socket,deploy@.service,reset.service,reset.timer}
    systemctl daemon-reload

Install the actual CI public key in /etc/ssh/authorized_keys/oxomium-demo using authorized_keys.example and sshd_config.example. Parent directories and key file must be root-controlled (file readable by sshd for the account). Set global PermitUserEnvironment no. Verify sshd -t and sshd -T -C user=oxomium-demo,host=localhost,addr=127.0.0.1 before an authorized reload. Disable forwarding, PTY, password/keyboard-interactive authentication and user rc. Audit and remove obsolete demo-only sudo grants if any exist. Test a malformed trigger, shell, SCP/SFTP, forwarding and direct socket/config access rejection. A forced command does not protect against a separately compromised local runtime account.

Enable the deployment socket only when explicitly authorizing installation and real deployment:

    systemctl enable --now oxomium-demo-deploy.socket

The socket admits a bounded number of concurrent connections; the rebuild lock serializes release, nightly and manual operations. A malformed request cannot choose the command, file paths or Docker context. A compromised deployment key can still cause repeated legitimate resets; revoke it promptly and monitor request rates.

Create GitHub Environment demo and protect trusted release tags and approvals, especially for the initial deployment.

| Name | Type | Meaning |
| --- | --- | --- |
| DEMO_SSH_PRIVATE_KEY | Secret | Dedicated deployment key |
| DEMO_SSH_KNOWN_HOSTS | Secret | Independently verified SSH host key |
| DEMO_HOST | Variable | dysprosium.diacquenod.fr or approved reachable address |
| DEMO_SSH_USER | Variable | oxomium-demo |
| DEMO_SSH_PORT | Variable | Default 22 |
| DEMO_DEPLOY_PATH | Variable | /opt/docker/rootless/oxomium-demo (fixed, optional; update old value) |
| DEMO_HEALTHCHECK_URL | Variable | https://demo.oxomium.org/demo-health/ |

CD calls the restricted trigger only after release image publication succeeds and verifies HTTPS independently. No server GitHub write access.

## Host proxy and reconstruction

Retain existing Nginx TLS configuration. Use nginx.conf.example with the new storage/staticfiles alias, disable_symlinks, fixed forwarded protocol, rate and connection limits, HSTS and the local Unix socket backend. The application uses `network_mode: none` and publishes no TCP port. Docker internal-only networks do not reliably support published ports; a filesystem socket avoids opening application egress to the host or other containers. Verify certificate renewal, nginx -t **with the intended virtual host included**, then authorize reload only when ready for the first reconstruction. A pre-existing demo must be retired only after confirming the old service and new project cannot conflict. Nginx may return 502 during initial deployment; the script's HTTPS check requires the intended proxy enabled. Verify actual TLS, Unix socket permissions, static file reads, absence of published ports and no IP access to unrelated services. Do not open general egress to fix a failed proxy connection.

The rebuild verifies trusted files, state, storage identity and bounds, daemon socket/security options/data-root, exact digest, safe rendered Compose configuration and absence of unrelated consumers of demo bind mounts. It locks state and preflights the candidate with no real secrets or mounts, then probes actual bind mount device and write access. It stops the demo project, verifies no project containers remain, and clears only contents of the four fixed bind mounts using the unprivileged application identity. Symlinks are unlinked; unexpected nested devices fail. No Docker volume deletion, global prune or arbitrary host rm. The runtime is trusted; the check does not defend against an administrator or another Docker-authorized process racing the reset.

Migrations, existing loadframeworks, demo-data.yaml, account initialization, static regeneration and authenticated smoke test precede startup. Then verify actual running image, cgroup limits and HTTPS 200 with expected digest (no redirect downgrade or insecure certificate bypass).

Enable the system timer only after a successful initial deployment:

    systemctl enable --now oxomium-demo-reset.timer
    systemctl list-timers oxomium-demo-reset.timer
    journalctl -u oxomium-demo-reset.service

OnCalendar=03:00 UTC and Persistent=true catches up missed runs. Monitor HTTPS, last successful reset, pending marker, disk and inode usage, container logs, Nginx/journal retention, certificates and shared daemon pressure. Free-space checks do not reserve or cap shared image layers; no global image cleanup is allowed.

Manual recovery is authorized maintenance only; it destroys demo data. For nightly, start the system service. To recover a known compatible digest explicitly, use the same protected script with the runtime identity and fixed runtime environment:

    systemctl start oxomium-demo-reset.service
    runuser -u docker-rootless -- env HOME=/home/docker-rootless XDG_RUNTIME_DIR=/run/user/1002 /opt/docker/rootless/oxomium-demo/scripts/rebuild-demo.sh recover IMAGE_REF RELEASE_SHA PUBLISHED_AT

Nightly uses state/deployed-release. A failed destructive rebuild leaves state/rebuild-pending, blocking unattended nightly rollback. Preserve last successful identity and review the logs before explicit retry. No automatic rollback or global cleanup. Stop only demo socket/timer/services and disable its own virtual host if needed; do not stop the shared daemon for recovery. Never import production data.

## CI evidence and acceptance

The ordinary PR pipeline separates Docker Lint (Hadolint and Compose validation), Docker Build (candidate image and Django system checks), and Demo Unit Tests (shell syntax, simulated failures, real Compose and foreign bind-consumer guard tests). Main CI keeps the existing Docker Validation check for image build, vulnerability scanning and application smoke testing, with separate lint and demo tests. Existing SonarCloud thresholds remain unchanged.

The independent Demo Integration workflow is opt-in: run it manually once the workflow is on the default branch, or apply the `demo-integration` label to a pull request. Remove that label to stop automatically scheduling integration on subsequent commits. This workflow does not use deployment secrets or contact Dysprosium. It installs host-matched Docker CE 29.10.2 and Compose 5.8.1 on an ephemeral Ubuntu 24.04 runner and exercises the existing local registry, two daemon identities, SSH/systemd, bounded storage, HTTPS and initial/nightly/second-digest rebuild harness. An integration failure is not a lint failure. The harness is retained, and its result is not waived by a successful ordinary PR pipeline.

Before authorizing the first public deployment, perform a controlled acceptance test on the prepared demo installation using an approved compatible image pinned by digest. Confirm the target and disposable-data scope, the SSH restriction, Nginx/TLS, initial reconstruction, effective resource limits and isolation, account/fixture readiness, a nightly reset and data/media/session removal, and the survival of unrelated containers. Keep the nightly timer disabled until a successful initial deployment is recorded. Do not mark the acceptance criteria complete solely because lint, build and unit tests pass.

All #158 acceptance criteria remain unchecked until evidence is reviewed. CI does not prove live host isolation, certificate renewal, SSH configuration, actual release deployment, hard per-project image-layer quota or reboot mount ordering. Explicit maintainer acceptance and independent security/QA review remain required. No merge or deployment is implied.
