# Demo environment deployment — Debian 13 shared host (ADR-09)

Refs #158 and ADR-01–09. The demo is disposable: each successfully published release and each nightly rebuild restores the release's bundled reference and fictional data. This guide describes authorized provisioning, not permission to deploy. Retain the existing host Nginx and Docker services.

## Architecture and prerequisites

The release job scans and publishes the image, captures its registry digest, then invokes the reusable demo CD workflow. A dedicated SSH identity can request only `trigger IMAGE_REF RELEASE_SHA PUBLISHED_AT`. The trigger executes the shared reconstruction locally as the non-root Linux account `oxomium-demo`, synchronously returning its exit code. The same account runs a dedicated rootless daemon and user systemd timer. No routine sudo grant, main Docker socket access, SSH forwarding, interactive session or file transfer is permitted.

Rootless is not a virtual machine: the kernel, host network and resources remain shared. Before exposing this instance, review other workloads and the residual shared-host risk. Do not proceed if isolation cannot be verified; do not fall back to rootful Docker.

Inspect without making changes:

    cat /etc/os-release
    docker --version
    docker compose version
    stat -fc %T /sys/fs/cgroup
    command -v newuidmap newgidmap dockerd-rootless-setuptool.sh slirp4netns
    sudo ss -lntp
    sudo docker info --format '{{.DockerRootDir}}'
    df -h
    lsblk
    timedatectl

Use the installed distribution's compatible rootless extras (Docker CE: docker-ce-rootless-extras, uidmap, slirp4netns, dbus-user-session; confirm package availability before installing). Avoid replacing/upgrading existing Docker packages or disabling the main Docker daemon without a separate approved maintenance plan. Docker Compose v2 must support JSON config and wait. Require systemd, cgroup v2 with CPU/memory/pids delegation, non-overlapping subordinate UID and GID allocations of at least 65536, local storage supported by rootless overlay2, Bash, Python 3, util-linux flock/findmnt and curl.

## Provisioning (authorized administrator only)

1. Create a dedicated Linux account `oxomium-demo` with a valid local shell for OpenSSH forced commands, a dedicated group and home directory. Disable password authentication; no docker group, sudo grants, admin SSH keys or production credentials. Review account lock/account expiration rules to ensure public-key forced-command access is possible. Assign unique subordinate UID/GID ranges and inspect `/etc/subuid` and `/etc/subgid`.
2. Provision an exclusive local filesystem mounted at `/opt/oxomium-demo` with a capacity of at most 20 GiB (proposed initial operating budget; confirm actual space and persistent mount). The script requires the mountpoint and a device distinct from the host root filesystem, and all demo data/state/static directories must be on that device. Never mount or reuse the main Docker filesystem. Size and reserve the underlying disk so it cannot starve the other workloads. Prefer a dedicated logical volume; no automatic disk repartitioning is included.
3. Make the installation directory root-owned mode 0755, with root-owned operational files not writable by the runtime user. Under it create state/ and docker-data/ owned by oxomium-demo with mode 0700, and docker-data/engine/ owned by that identity. The private parent protects the daemon's engine data even if Docker adjusts the inner directory mode. Use the provided rootless-daemon.json.example as the user's ~/.config/docker/daemon.json, with the exact data root and classic image store to keep layers inside that budget. Account home, Docker config and journald must also have bounded usage; configure and verify host log retention, home quota and free-space alerts without changing unrelated services automatically.
4. Install user-slice.conf.example in /etc/systemd/system/user-UID.slice.d/oxomium-demo.conf, substituting the dedicated account's numeric UID. The initial limits are CPUQuota=300%, MemoryMax=3G, TasksMax=512. Configure delegation for that user's user@UID.service only (Delegate=cpu cpuset io memory pids), and validate the existing distribution configuration. Run systemctl daemon-reload, enable linger for the dedicated user and start its user manager. Ensure PAM/systemd places SSH sessions in the dedicated user slice. Do not change global delegation or security policies merely to make demo work.
5. Under the dedicated user's systemd manager, install the rootless daemon with the distribution-provided dockerd-rootless-setuptool.sh install --force; --force is necessary when retaining the existing rootful daemon. Install the rootless-docker.service.d/override.conf as a user service drop-in before starting/restarting the dedicated daemon, retaining host-loopback blocking. The administrator should control the approved provisioning configuration. Use the dedicated user's runtime environment (XDG_RUNTIME_DIR=/run/user/UID, DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/UID/bus). Do not use the setup tool as root and do not disable the system docker.service or docker.socket.
6. Verify the dedicated socket at /run/user/UID/docker.sock, owner UID and canonical path. Query only that endpoint with docker --host unix:///run/user/UID/docker.sock info. Confirm SecurityOptions contains name=rootless, DockerRootDir is /opt/oxomium-demo/docker-data/engine, CgroupDriver=systemd and CgroupVersion=2, with memory, CPU quota and PID support. Confirm the main daemon and unrelated containers remain unchanged. The rebuild checks these conditions before deleting anything. Never create a symlink to the main socket or use a caller-provided Docker context.

Official references: https://docs.docker.com/engine/security/rootless/ , https://docs.docker.com/engine/security/rootless/tips/ , https://docs.docker.com/engine/security/rootless/uid-gid-mapping/ .

## Install Oxomium operations files

Install the versioned files from deploy/demo, from the approved revision. Do not start a rebuild until authorized.

| Path under /opt/oxomium-demo | Owner / mode |
| --- | --- |
| compose.yaml, .demo-instance, health-url | root:root 0644 |
| rebuild-demo.sh | root:root 0755 |
| .env | root:oxomium-demo 0640 |
| state/ | oxomium-demo:oxomium-demo 0700 |
| docker-data/ | oxomium-demo:oxomium-demo 0700 |
| staticfiles/ | actual mapped app UID/GID, readable/traversable by Nginx |

Set .demo-instance to exactly oxomium-demo, and health-url to the exact public HTTPS endpoint (e.g. https://demo.example.org/demo-health/). Use env.example with a unique secret, configured demo password, real ALLOWED_HOSTS, DEBUG=False and secure-cookie/TLS settings. The example digest is a placeholder for Compose validation. Do not log or copy credentials into the repository. State files are created by the script inside state/ with mode 0600; never fabricate a successful deployment record.

Static files are intentionally outside disposable volumes and regenerated. Obtain the actual application UID/GID from the verified release image, and set the static directory ownership through the rootless user namespace (for example a separately authorized one-shot container running as namespace root, mounting only the dedicated static directory and using chown to the actual in-image app IDs). Do not chown to the unmapped numeric container UID or use recursive permissions across other paths. Verify Nginx can read files, cannot follow symlinks, and cannot access .env or state. The proxy uses a dedicated static alias with disable_symlinks on.

Compose uses only a dedicated internal network, loopback TCP port 8001 and two named volumes within the rootless daemon. Confirm port availability first; change every guarded reference consistently if a different port is required. The application does not need general egress. Verify the internal network can serve HTTPS through the host proxy while denying access to unrelated host/internal services. If the chosen rootless engine cannot publish this internal network safely, stop and review the architecture rather than opening general egress. Host firewall/egress policy for the dedicated daemon/account must be independently assessed: permit necessary registry/DNS/HTTPS and deny unrelated internal services. Never expose the Docker API over TCP.

## Restricted SSH and GitHub Environment

Install demo-ssh-gate.sh as /usr/local/libexec/oxomium-demo-ssh, root:root 0755, with root-controlled parent directories. The account runs it unprivileged; it validates exactly the trigger grammar and invokes the common script without sudo. The old privileged dispatcher and sudoers example are no longer used. Audit any previously installed grants and remove obsolete demo-only grants through a separately authorized administrative change.

Install the actual CI public key in /etc/ssh/authorized_keys/oxomium-demo, root-controlled, using authorized_keys.example and sshd_config.example. Ensure the global PermitUserEnvironment setting is no. Validate sshd -t and effective Match User settings with sshd -T -C user=oxomium-demo,host=localhost,addr=127.0.0.1 before a separately authorized reload. Test rejected shell, forwarding, file transfer, malformed requests and access to the main socket/sudo. A forced command restricts SSH, not all actions of a compromised local account.

Create the GitHub Environment demo and protect trusted release tags (creation/update/deletion limited to maintainers). Configure deployment approval according to maintainer policy, especially for the first deployment.

| Name | Type | Meaning |
| --- | --- | --- |
| DEMO_SSH_PRIVATE_KEY | Secret | Dedicated deployment key |
| DEMO_SSH_KNOWN_HOSTS | Secret | Independently verified SSH host key (include port when nonstandard) |
| DEMO_HOST | Variable | Server hostname or IPv4 |
| DEMO_SSH_USER | Variable | oxomium-demo |
| DEMO_SSH_PORT | Variable | Default 22 |
| DEMO_DEPLOY_PATH | Variable | /opt/oxomium-demo (fixed, optional) |
| DEMO_HEALTHCHECK_URL | Variable | Same HTTPS /demo-health/ URL as host health-url |

CD calls trigger IMAGE_REF RELEASE_SHA PUBLISHED_AT and waits for completion. The release tag validation and exact digest publication handoff are unchanged. No server GitHub write access. Protect registry publication credentials separately.

## Host proxy, systemd and supervision

Retain existing Nginx; integrate nginx.conf.example in the dedicated HTTPS virtual host. Configure documented rate/connection zones, HSTS, verified certificate and renewal, proxy X-Forwarded-Proto overwrite, and the static alias. Test nginx -t before an authorized reload. Verify real TLS, Django check --deploy, loopback exposure and access isolation. Do not change other virtual hosts.

Install the root-controlled oxomium-demo-reset.service and .timer into /etc/systemd/user (available only when enabled for the dedicated user). The service depends on that user's docker.service, not the system daemon. Enable lingering and verify the user timer at 03:00 server local time; Persistent=true catches up missed runs. Enable the timer only after a successful authorized initial deployment. The runtime rebuild checks the dedicated user slice and effective container CPU, memory and PID limits. Verify the cgroup of SSH and timer processes, quota/free space and image/log growth in the actual deployment.

Monitor HTTPS availability, expected digest, user slice resource pressure, disk usage, certificate expiry, last successful reset and pending failures. Verify journald and Nginx log retention. The demo account is shared; visitors can see each other's changes/uploads. Do not enter real or sensitive data.

## Rebuild and recovery

The shared script validates account, root-controlled configuration, storage paths, dedicated bounded mount and user cgroup, rootless daemon socket/security options/data root, exact image digest, Compose configuration, internal network, volumes and attached containers. It locks state before stopping or deleting anything. Preflight runs without live mounts, network or real credentials. Only the dedicated data and media volumes are removed. Migrations, existing loadframeworks, demo-data.yaml, account initialization, static regeneration and authenticated smoke test precede startup. After startup, actual container image and cgroup limits and HTTPS 200 with the expected digest are verified. No TLS downgrade or insecure certificate bypass.

Manual recovery is only for an authorized operator, executed as the dedicated account inside its user slice (e.g. using its user systemd manager). Commands destroy demo data:

    /opt/oxomium-demo/rebuild-demo.sh nightly
    /opt/oxomium-demo/rebuild-demo.sh recover IMAGE_REF RELEASE_SHA PUBLISHED_AT

Nightly uses state/deployed-release. A failed destructive rebuild leaves state/rebuild-pending and blocks unattended nightly rollback. Recover explicitly using a verified compatible image and its original release identity. No automatic rollback or global Docker cleanup. If installation fails, disable only the new demo user timer/daemon and restore only the demo-specific Nginx configuration. Do not run broad prune or delete another daemon's data. An old bind-mounted demo migration is a separately authorized operation; never import production data.

## CI evidence and acceptance

The Docker job builds a candidate image, uses a disposable GitHub-hosted runner with a dedicated rootless daemon and a separate main daemon, local synthetic registry/TLS and bounded test filesystem. The test adapts only installation/project/registry constants in a temporary copy. It exercises real restricted SSH using synthetic loopback keys and a disposable sshd instance, an accelerated user systemd timer using the actual service, initial/nightly/second-digest rebuilds, actual migrations, fixtures, account login, data/media/session reset, static files and cgroup limits. Matching-name volumes and a running container on the main daemon must remain unchanged, and foreign volume consumers, wrong/missing daemon and blocked network access must be checked. The SSH test adapts the registry/root and test CA only. It rejects arbitrary commands and forwarding. Mocked tests cover additional failures and SSH grammar/exit status. The actual production 03:00 execution remains to be verified. The CI daemon permits host loopback only for its synthetic registry; the production configuration blocks it. CI runner setup is not a production security policy.

All 26 criteria and MT-01–05 in #158 require evidence. Rootless CI does not establish real host package compatibility, live SSH restrictions, timer behavior, host network policy, effective disk isolation or actual release deployment. Review these on the authorized Debian 13 target, including bounded filesystem capacity and shared-host risk, before acceptance. No merge, installation, deployment or destructive server operation is authorized by this document.
