#!/usr/bin/env bash
# End-to-end test only on a disposable GitHub-hosted CI runner.
# No production registry, deployment environment, SSH key or server is used.
set -Eeuo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || {
    echo 'Refusing to run outside an ephemeral GitHub-hosted runner' >&2
    exit 1
}
[[ $# == 1 && "$1" =~ ^oxomium:ci(-demo)?$ ]] || exit 1
candidate="$1"
source_root="$(cd "$(dirname "$0")/../../.." && pwd)"
workspace="$(sudo mktemp -d /opt/oxomium-demo-ci.XXXXXXXX)"
sudo chown root:"$(id -gn)" "$workspace"
sudo chmod 1775 "$workspace"
project="oxomium-e2e-$(basename "$workspace" | cut -d. -f2 | tr '[:upper:]' '[:lower:]')"
root="$workspace/install"
registry="$project-registry"
proxy="$project-proxy"
witness="${project}_data"
other_witness="${project}_media"
other_container="$project-web-1"
shared_witness="$project-unrelated-volume"
shared_container="$project-unrelated-container"
registry_repo=127.0.0.1:5000/oxomium
rootless_repo=10.0.2.2:5000/oxomium
runtime_user=docker-rootless
trigger_user=oxomium-demo
runtime_uid=''
socket=''
mounted=false
sshd_pid=''
image=''
second_container=''
password='synthetic-ci-demo-password'
url=https://127.0.0.1
main_docker() { docker --host unix:///var/run/docker.sock "$@"; }
as_demo() {
    sudo -H -u "$runtime_user" env -i HOME="/home/$runtime_user" USER="$runtime_user" LOGNAME="$runtime_user" \
        PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
        XDG_CONFIG_HOME="/home/$runtime_user/.config" XDG_DATA_HOME="/home/$runtime_user/.local/share" \
        XDG_RUNTIME_DIR="/run/user/$runtime_uid" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$runtime_uid/bus" "$@"
}
rootless_docker() { as_demo docker --host "unix://$socket" "$@"; }
cleanup() {
    local rc=$?
    trap - EXIT ERR
    set +e
    if (( rc != 0 )); then
        echo "Integration test failed (exit $rc); collecting diagnostics" >&2
        if [[ -f "$workspace/sshd.log" ]]; then sudo tail -n 80 "$workspace/sshd.log" >&2; fi
        main_docker logs --tail 40 "$registry" >&2 || true
        main_docker logs --tail 40 "$proxy" >&2 || true
    fi
    if [[ -n "$sshd_pid" ]]; then sudo kill "$sshd_pid" 2>/dev/null || true; fi
    sudo systemctl stop oxomium-demo-deploy.socket oxomium-demo-reset.timer 2>/dev/null || true
    if [[ -n "$image" && -f "$root/compose.yaml" ]]; then
        if (( rc != 0 )); then
            as_demo env OXOMIUM_IMAGE_REF="$image" docker --host "unix://$socket" compose --project-name "$project" \
                --project-directory "$root" --env-file "$root/.env" -f "$root/compose.yaml" logs --tail 80 >&2 || true
        fi
        as_demo env OXOMIUM_IMAGE_REF="$image" docker --host "unix://$socket" compose --project-name "$project" \
            --project-directory "$root" --env-file "$root/.env" -f "$root/compose.yaml" down --volumes || true
    fi
    if [[ -n "$second_container" ]]; then main_docker rm -f "$second_container" >/dev/null 2>&1 || true; fi
    main_docker rm -f "$proxy" "$registry" >/dev/null 2>&1 || true
    main_docker rm -f "$other_container" >/dev/null 2>&1 || true
    main_docker volume rm "$witness" "$other_witness" >/dev/null 2>&1 || true
    if [[ -n "$runtime_uid" ]]; then
        if (( rc != 0 )); then
            sudo journalctl -u "user@$runtime_uid.service" --no-pager -n 60 >&2 || true
            sudo journalctl -u "oxomium-demo-deploy@*.service" -u oxomium-demo-reset.service --no-pager -n 80 >&2 || true
            as_demo journalctl --user -u docker.service --no-pager -n 60 >&2 || true
        fi
        rootless_docker rm -f "$shared_container" >/dev/null 2>&1 || true
        rootless_docker volume rm "$shared_witness" >/dev/null 2>&1 || true
        as_demo systemctl --user stop docker.service || true
        sudo loginctl disable-linger "$runtime_user" || true
    fi
    if [[ "$mounted" == true ]]; then sudo umount "$root/storage" || return "$rc"; fi
    sudo rm -rf -- "$workspace"
    exit "$rc"
}
trap cleanup EXIT
# Do not print BASH_COMMAND: it can contain synthetic credentials.
trap 'rc=$?; printf "::error::Demo integration failed at line %s (exit %s)\\n" "$LINENO" "$rc" >&2' ERR
trap 'exit 130' INT
trap 'exit 143' TERM
# Keep the root-owned sticky workspace writable for the trusted CI runner.
# Provision a second daemon ONLY on this ephemeral runner. Never stop the main daemon.
# The preceding CI step installs the host-matched engine and rootless extras.
[[ "$(main_docker version --format '{{.Server.Version}}')" == 29.10.2 ]]
command -v dockerd-rootless-setuptool.sh
command -v rootlesskit
# Ubuntu runner AppArmor policy can prevent user namespaces. This CI-only
# adjustment is not an installation recommendation for Debian.
if [[ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]]; then
    sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
fi
if id "$runtime_user" >/dev/null 2>&1; then
    echo 'Unexpected existing test identity' >&2; exit 1
fi
sudo useradd --create-home --shell /bin/bash "$runtime_user"
sudo useradd --create-home --shell /bin/sh "$trigger_user"
runtime_uid="$(id -u "$runtime_user")"
socket="/run/user/$runtime_uid/docker.sock"
sudo install -d -o root -g root -m 755 "$root"
truncate -s 4G "$workspace/demo-filesystem.img"
mkfs.ext4 -q -F "$workspace/demo-filesystem.img"
sudo install -d -o root -g root -m 000 "$root/storage"
sudo mount -o loop,nodev,nosuid,noexec "$workspace/demo-filesystem.img" "$root/storage"
mounted=true
sudo chmod 755 "$root/storage"
printf '%s\n' "$project" | sudo tee "$root/storage/.demo-storage" >/dev/null
sudo chmod 644 "$root/storage/.demo-storage"
sudo install -d -o "$runtime_user" -g "$runtime_user" -m 700 "$root/state" "$root/docker-data" "$root/docker-data/engine"
sudo install -d -o "$runtime_user" -g "$runtime_user" -m 755 "$root/storage/"{data,media,staticfiles,run}
# Hosted images may publish the runner's desktop/session variables through
# PAM and environment.d. Remove only session-specific assignments on this
# disposable VM, before starting the new user's manager. Never print values.
for environment_file in /etc/environment /etc/environment.d/*.conf; do
    if [[ -f "$environment_file" ]]; then
        sudo sed -i -E '/^[[:space:]]*(export[[:space:]]+)?(HOME|XDG_RUNTIME_DIR|XDG_CONFIG_HOME|XDG_DATA_HOME|DBUS_SESSION_BUS_ADDRESS|DOCKER_CONFIG|DOCKER_HOST|DOCKER_CONTEXT)=/d' "$environment_file"
    fi
done
sudo systemctl unset-environment HOME XDG_RUNTIME_DIR XDG_CONFIG_HOME XDG_DATA_HOME DBUS_SESSION_BUS_ADDRESS DOCKER_CONFIG DOCKER_HOST DOCKER_CONTEXT
sudo install -d -m 755 "/etc/systemd/system/user-$runtime_uid.slice.d" "/etc/systemd/system/user@$runtime_uid.service.d"
sudo install -m 644 "$source_root/deploy/demo/user-slice.conf.example" "/etc/systemd/system/user-$runtime_uid.slice.d/oxomium.conf"
printf '[Service]\nDelegate=cpu cpuset io memory pids\nEnvironment=HOME=/home/%s\nEnvironment=XDG_RUNTIME_DIR=/run/user/%s\nEnvironment=XDG_CONFIG_HOME=/home/%s/.config\nEnvironment=XDG_DATA_HOME=/home/%s/.local/share\nUnsetEnvironment=DBUS_SESSION_BUS_ADDRESS\n' "$runtime_user" "$runtime_uid" "$runtime_user" "$runtime_user" | sudo tee "/etc/systemd/system/user@$runtime_uid.service.d/oxomium-ci.conf" >/dev/null
# The runner's GnuPG SSH agent is unrelated to Docker; its socket's
# ExecStartPost invokes systemctl during user-manager startup and can deadlock
# when the hosted runner exports another user's session bus.
# Mask only for this disposable test account, before starting its manager.
sudo install -d -o "$runtime_user" -g "$runtime_user" -m 755 "/home/$runtime_user/.config/systemd/user"
sudo ln -s /dev/null "/home/$runtime_user/.config/systemd/user/gpg-agent-ssh.socket"
sudo systemctl daemon-reload
sudo loginctl enable-linger "$runtime_user"
sudo systemctl start "user@$runtime_uid.service"
as_demo mkdir -p "/home/$runtime_user/.config/docker" "/home/$runtime_user/.config/systemd/user/docker.service.d"
# The local registry is on the other daemon; allow host loopback ONLY in
# this test daemon to reach its synthetic registry through slirp's gateway.
printf '{"data-root":"%s","features":{"containerd-snapshotter":true},"insecure-registries":["10.0.2.2:5000","127.0.0.1:5000"]}\n' "$root/docker-data/engine" \
    | as_demo tee "/home/$runtime_user/.config/docker/daemon.json" >/dev/null
sudo install -o "$runtime_user" -g "$runtime_user" -m 644 "$source_root/deploy/demo/rootless-docker.service.d/override.conf" "/home/$runtime_user/.config/systemd/user/docker.service.d/override.conf"
as_demo sed -i 's/DISABLE_HOST_LOOPBACK=true/DISABLE_HOST_LOOPBACK=false/' "/home/$runtime_user/.config/systemd/user/docker.service.d/override.conf"
echo "Installing rootless daemon with isolated user environment"
as_demo systemctl --user unset-environment DOCKER_CONFIG DOCKER_HOST DOCKER_CONTEXT
as_demo systemctl --user set-environment HOME="/home/$runtime_user" XDG_RUNTIME_DIR="/run/user/$runtime_uid" XDG_CONFIG_HOME="/home/$runtime_user/.config" XDG_DATA_HOME="/home/$runtime_user/.local/share" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$runtime_uid/bus"
as_demo dockerd-rootless-setuptool.sh install --force
as_demo systemctl --user is-active docker.service
if as_demo docker --host unix:///var/run/docker.sock info >/dev/null 2>&1 || as_demo sudo -n true 2>/dev/null; then
    echo 'Unexpected access to main daemon or sudo' >&2; exit 1
fi
rootless_docker info --format '{{json .SecurityOptions}}' | grep -q 'name=rootless'
# Since Engine 29.5 the daemon can use the host network namespace for pulls.
daemon_pid="$(pgrep -u "$runtime_user" -x dockerd)"
if [[ "$(sudo readlink "/proc/$daemon_pid/ns/net")" == "$(sudo readlink /proc/1/ns/net)" ]]; then
    rootless_repo="$registry_repo"
fi
echo "CI registry endpoint: $rootless_repo"
echo "Verifying rootless daemon identity and cgroup delegation"
[[ "$(rootless_docker info --format '{{.DockerRootDir}}')" == "$root/docker-data/engine" ]]
[[ "$(main_docker info --format '{{.DockerRootDir}}')" != "$root/docker-data/engine" ]]
# Docker may adjust its own root directory's mode; keep it private.
as_demo chmod 700 "$root/docker-data"
sudo systemctl show "user-$runtime_uid.slice" -p MemoryMax -p TasksMax -p CPUQuotaPerSecUSec
[[ "$(sudo systemctl show "user-$runtime_uid.slice" -p MemoryMax --value)" == 3221225472 ]]
[[ "$(sudo systemctl show "user-$runtime_uid.slice" -p TasksMax --value)" == 512 ]]

echo "Preparing isolated Compose installation"
sudo install -o root -g root -m 644 "$source_root/deploy/demo/compose.yaml" "$root/compose.yaml"
sudo sed -i -e "s@/var/opt/oxomium-demo/storage@$root/storage@g" -e "s/^name: oxomium-demo$/name: $project/" "$root/compose.yaml"
printf '%s\n' "$project" | sudo tee "$root/.demo-instance" >/dev/null
printf '%s/demo-health/\n' "$url" | sudo tee "$root/health-url" >/dev/null
sudo install -o root -g "$runtime_user" -m 640 "$source_root/deploy/demo/env.example" "$root/.env"
secret="$(openssl rand -hex 48)"
sudo sed -i \
    -e "s/replace-with-a-unique-secret/$secret/" \
    -e "s/replace-with-a-demo-password/$password/" \
    -e 's/^ALLOWED_HOSTS=.*/ALLOWED_HOSTS=127.0.0.1,localhost/' \
    "$root/.env"
# Only substitute test-specific constants in a disposable copy. The real guards,
# locking, pull, volume deletion, initialization, start and health logic run.
python3 "$source_root/deploy/demo/tests/render_rebuild.py" \
    "$source_root/deploy/demo/rebuild-demo.sh" "$root" "$project" > "$workspace/rebuild-demo.sh"
sudo install -o root -g root -m 755 "$workspace/rebuild-demo.sh" "$root/rebuild-demo.sh"
uid="$(main_docker run --rm --entrypoint id "$candidate" -u)"
gid="$(main_docker run --rm --entrypoint id "$candidate" -g)"
# Bind the registry exclusively to loopback; Docker permits the local registry.
echo "Starting synthetic registry"
main_docker run -d --name "$registry" -p 127.0.0.1:5000:5000 registry:3 >/dev/null
for attempt in {1..20}; do
    if curl -q --fail --silent http://127.0.0.1:5000/v2/ >/dev/null; then break; fi
    sleep 1
done
curl -q --fail --silent --show-error http://127.0.0.1:5000/v2/ >/dev/null
publish_local() {
    local tag="$1" digest
    main_docker push "$tag" > "$workspace/push.log"
    digest="$(sed -nE 's/.*digest: (sha256:[0-9a-f]{64}).*/\1/p' "$workspace/push.log" | tail -n 1)"
    [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
    printf '%s@%s' "$rootless_repo" "$digest"
}
main_docker tag "$candidate" "$registry_repo:first"
first="$(publish_local "$registry_repo:first")"
# Distinct image configuration, same application filesystem, to exercise digest handoff.
second_container="$(main_docker create "$candidate")"
main_docker commit --change 'LABEL org.oxomium.ci.revision=second' "$second_container" "$registry_repo:second" >/dev/null
main_docker rm "$second_container" >/dev/null
second_container=''
second="$(publish_local "$registry_repo:second")"
[[ "$first" != "$second" ]]
# A distinct application on the same rootless daemon must also survive resets.
echo "Pulling first published digest into rootless daemon"
rootless_docker pull "$first"
rootless_docker volume create "$shared_witness" >/dev/null
rootless_docker run --rm --network none --user 0 -v "$shared_witness:/witness" \
    --entrypoint sh "$first" -ec 'printf untouched >/witness/sentinel'
shared_id="$(rootless_docker run -d --name "$shared_container" --network none \
    -v "$shared_witness:/witness:ro" --entrypoint sleep "$first" 1800)"
# Set the static directory owner in the actual user namespace, not to the
# unmapped numeric container UID on the host.
rootless_docker pull "$first"
for name in data media staticfiles run; do
    rootless_docker run --rm --network none --user 0 -v "$root/storage/$name:/target" \
        --entrypoint chown "$first" "$uid:$gid" /target
    [[ "$(stat -c %u "$root/storage/$name")" != "$uid" ]]
done
# Use a synthetic certificate with an IP SAN, not insecure curl options.
openssl req -x509 -nodes -newkey rsa:2048 -days 1 -subj '/CN=127.0.0.1' \
    -addext 'subjectAltName=IP:127.0.0.1' \
    -keyout "$workspace/key.pem" -out "$workspace/cert.pem" 2>/dev/null
chmod 644 "$workspace/cert.pem"
{
    printf '%s\n' 'events {}' 'http {'
    printf '%s\n' 'limit_req_zone $binary_remote_addr zone=oxomium_demo_rate:10m rate=10r/s;' \
        'limit_conn_zone $binary_remote_addr zone=oxomium_demo_conn:10m;'
    printf '%s\n' 'server {' 'listen 127.0.0.1:443 ssl;' 'server_name 127.0.0.1;' \
        'ssl_certificate /test/cert.pem;' 'ssl_certificate_key /test/key.pem;' \
        'add_header Strict-Transport-Security "max-age=31536000" always;'
    sed "s@/var/opt/oxomium-demo/storage/@$root/storage/@g" "$source_root/deploy/demo/nginx.conf.example"
    printf '%s\n' '}' '}'
} > "$workspace/nginx.conf"
main_docker run -d --name "$proxy" --network host \
    -v "$workspace/nginx.conf:/etc/nginx/nginx.conf:ro" \
    -v "$workspace/cert.pem:/test/cert.pem:ro" -v "$workspace/key.pem:/test/key.pem:ro" \
    -v "$root/storage/staticfiles:$root/storage/staticfiles:ro" \
    -v "$root/storage/run:$root/storage/run:ro" nginx:alpine >/dev/null
# Same project and volume names on the main daemon must survive every rebuild.
for name in "$witness" "$other_witness"; do
    role="${name##*_}"
    main_docker volume create --label "com.docker.compose.project=$project" \
        --label "com.docker.compose.volume=$role" --label oxomium.demo.disposable=true "$name" >/dev/null
    main_docker run --rm --network none --user 0 -v "$name:/witness" \
        --entrypoint sh "$candidate" -ec 'printf untouched >/witness/sentinel'
done
witness_id="$(main_docker run -d --name "$other_container" --network none \
    --label "com.docker.compose.project=$project" --label com.docker.compose.service=web \
    -v "$witness:/witness:ro" --entrypoint sleep "$candidate" 1800)"
compose() {
    as_demo env OXOMIUM_IMAGE_REF="$image" docker --host "unix://$socket" compose --project-name "$project" \
        --project-directory "$root" --env-file "$root/.env" -f "$root/compose.yaml" "$@"
}
rebuild() {
    as_demo systemd-run --user --wait --pipe --collect --quiet \
        --setenv="CURL_CA_BUNDLE=$workspace/cert.pem" bash "$root/rebuild-demo.sh" "$@"
}
https() {
    curl -q --proto '=https' --cacert "$workspace/cert.pem" --silent --show-error --max-time 20 "$@"
}
login() {
    local jar="$1" status token
    rm -f "$jar"
    https --fail -c "$jar" "$url/accounts/login/" > "$workspace/login.html"
    token="$(python3 -c 'import re,sys; print(re.search(r"name=\"csrfmiddlewaretoken\" value=\"([A-Za-z0-9]+)\"",sys.stdin.read()).group(1))' < "$workspace/login.html")"
    status="$(https -b "$jar" -c "$jar" --referer "$url/accounts/login/" \
        --data-urlencode "csrfmiddlewaretoken=$token" --data-urlencode username=demo \
        --data-urlencode "password=$password" -o /dev/null -w '%{http_code}' "$url/accounts/login/")"
    [[ "$status" == 302 ]]
    [[ "$(https -b "$jar" -o /dev/null -w '%{http_code}' "$url/")" == 200 ]]
}
baseline() {
    # Query real data in the running candidate; compare stable counts and fixture identity.
    compose exec -T web python manage.py shell -c \
        'import json; from django.contrib.auth import get_user_model; from conformity.models import Framework, Organization, Requirement, Audit, Finding, Action, Control, ControlPoint; assert Framework.objects.filter(name="Oxomium Demonstration Security Framework").exists(); assert Framework.objects.count()>1; assert Organization.objects.count()==3; assert Audit.objects.count()==2; assert Finding.objects.count()==3; assert Action.objects.count()==2; assert Control.objects.count()==2; assert ControlPoint.objects.count()==3; u=get_user_model().objects.get(username="demo"); assert u.is_active and not u.is_staff and not u.is_superuser; print(json.dumps([Framework.objects.count(),Requirement.objects.count(),list(Organization.objects.order_by("name").values_list("name",flat=True))]))' | tail -n 1
}
mutate() {
    compose exec -T web python manage.py shell -c \
        'from conformity.models import Organization, Attachment; from django.core.files.base import ContentFile; org=Organization.objects.create(name="CI temporary organization"); assert Organization.objects.exclude(pk=org.pk).update(description="CI altered record") == 3; attachment=Attachment.objects.create(file=ContentFile(b"synthetic upload for reset verification\n",name="ci-temporary.txt")); org.attachment.add(attachment); assert attachment.file.storage.exists(attachment.file.name); assert Attachment.objects.count()==1'
}
verify_witness() {
    if [[ "${1:-all}" == all ]]; then
        [[ "$(rootless_docker inspect --format '{{.Id}}:{{.State.Running}}' "$shared_container")" == "$shared_id:true" ]]
        [[ "$(rootless_docker run --rm --network none -v "$shared_witness:/witness:ro" --entrypoint cat "$first" /witness/sentinel)" == untouched ]]
    fi
    [[ "$(main_docker inspect --format '{{.Id}}:{{.State.Running}}' "$other_container")" == "$witness_id:true" ]]
    for name in "$witness" "$other_witness"; do
        [[ "$(main_docker run --rm --network none -v "$name:/witness:ro" --entrypoint cat "$candidate" /witness/sentinel)" == untouched ]]
    done
}
verify_clean() {
    [[ "$(baseline)" == "$expected" ]]
    compose exec -T web python manage.py shell -c \
        'from conformity.models import Organization, Attachment; from django.core.files.storage import default_storage; assert not Organization.objects.filter(name="CI temporary organization").exists(); assert not Organization.objects.filter(description="CI altered record").exists(); assert not Attachment.objects.exists(); assert not default_storage.exists("attachments/ci-temporary.txt")'
    [[ "$(https -b "$workspace/old.cookies" -o /dev/null -w '%{http_code}' "$url/")" == 302 ]]
    [[ "$(https --fail "$url/demo-health/")" == "$image" ]]
    https --fail "$url/static/admin/css/base.css" >/dev/null
    verify_witness
}
bash -n "$root/rebuild-demo.sh"
# Real forced-command SSH over loopback, with disposable keys and local test CA.
echo "Preparing isolated SSH server and socket activation"
if [[ ! -x /usr/sbin/sshd ]]; then
    sudo apt-get update -qq
    sudo apt-get install -y --no-install-recommends openssh-server
fi
ssh-keygen -q -t ed25519 -N '' -f "$workspace/client-key"
ssh-keygen -q -t ed25519 -N '' -f "$workspace/host-key"
{
    printf 'restrict,command="%s" ' "$root/ci-ssh-gate.sh"
    cat "$workspace/client-key.pub"
} > "$workspace/authorized_keys"
sudo install -d -o root -g root -m 755 /etc/ssh/authorized_keys
sudo install -o root -g root -m 644 "$workspace/authorized_keys" "/etc/ssh/authorized_keys/$trigger_user"
# Exercise the real socket service with distinct SSH and runtime identities.
# Adapt only test paths, registry namespace, UID and synthetic trust anchor.
sudo sed -e "s@/usr/local/libexec/oxomium-demo/trigger_socket.py@$root/trigger_socket.py@" \
    "$source_root/deploy/demo/demo-ssh-gate.sh" | sudo tee "$root/ci-ssh-gate.sh" >/dev/null
sudo chmod 755 "$root/ci-ssh-gate.sh"
python3 - "$source_root/deploy/demo/trigger_socket.py" "$root" <<'PY' > "$workspace/trigger.py"
from pathlib import Path
import sys
source = Path(sys.argv[1]).read_text()
assert source.count("/opt/docker/rootless/oxomium-demo/scripts/rebuild-demo.sh") == 1
assert source.count(r"docker\.io/pepun/oxomium@sha256:") == 1
source = source.replace(r"docker\.io/pepun/oxomium@sha256:", r"(?:10\.0\.2\.2|127\.0\.0\.1):5000/oxomium@sha256:")
source = source.replace("/opt/docker/rootless/oxomium-demo/scripts/rebuild-demo.sh", sys.argv[2] + "/rebuild-demo.sh")
print(source, end="")
PY
sudo install -m 644 "$workspace/trigger.py" "$root/trigger_socket.py"
sudo install -m 644 "$source_root/deploy/demo/oxomium-demo-deploy.socket" /etc/systemd/system/
sed -e "s@/opt/docker/rootless/oxomium-demo@$root@g" \
    -e "s@/var/opt/oxomium-demo/storage@$root/storage@g" \
    -e "s@/var/opt/oxomium-demo/state@$root/state@g" \
    -e "s@/usr/local/libexec/oxomium-demo/trigger_socket.py@$root/trigger_socket.py@g" \
    -e "s/1002/$runtime_uid/g" \
    -e "/^Environment=HOME=/a Environment=CURL_CA_BUNDLE=$workspace/cert.pem" \
    "$source_root/deploy/demo/oxomium-demo-deploy@.service" \
    | sudo tee /etc/systemd/system/oxomium-demo-deploy@.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl start oxomium-demo-deploy.socket
if sudo -u "$trigger_user" docker --host "unix://$socket" info >/dev/null 2>&1 ||
   sudo -u "$trigger_user" test -w "$root/state"; then
    echo 'Unexpected direct trigger access' >&2; exit 1
fi
sudo install -d -m 755 /run/sshd
{
    printf '%s\n' 'Port 2222' 'ListenAddress 127.0.0.1' 'UsePAM yes' \
        'PermitRootLogin no' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no' \
        'PermitUserEnvironment no' 'AuthenticationMethods publickey' \
        'DisableForwarding yes' 'PermitTTY no' 'PermitUserRC no' 'AllowUsers oxomium-demo'
    printf 'HostKey %s\nPidFile %s\nAuthorizedKeysFile %s\nForceCommand %s\n' \
        "$workspace/host-key" "$workspace/sshd.pid" "/etc/ssh/authorized_keys/$trigger_user" "$root/ci-ssh-gate.sh"
} > "$workspace/sshd.conf"
sudo /usr/sbin/sshd -t -f "$workspace/sshd.conf"
sudo /usr/sbin/sshd -f "$workspace/sshd.conf" -E "$workspace/sshd.log"
sshd_pid="$(sudo cat "$workspace/sshd.pid")"
printf '[127.0.0.1]:2222 %s\n' "$(cut -d' ' -f1,2 "$workspace/host-key.pub")" > "$workspace/known_hosts"
ssh_demo() {
    ssh -F /dev/null -T -p 2222 -i "$workspace/client-key" -o BatchMode=yes \
        -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null \
        -o UserKnownHostsFile="$workspace/known_hosts" -o ConnectTimeout=10 \
        "$trigger_user@127.0.0.1" "$@"
}
echo "Testing SSH authentication and forced-command rejection"
for request in '' id sftp 'trigger invalid'; do
    status=0
    output="$(ssh_demo "$request" 2>&1)" || status=$?
    if [[ "$status" != 1 || "$output" != 'Demo trigger unavailable or rejected' ]]; then
        printf 'Unexpected SSH response (status %s): %s\n' "$status" "$output" >&2
        exit 1
    fi
done
if ssh -F /dev/null -p 2222 -i "$workspace/client-key" -o BatchMode=yes \
        -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null \
        -o UserKnownHostsFile="$workspace/known_hosts" -W 127.0.0.1:5000 "$trigger_user@127.0.0.1"; then
    echo 'Unexpected SSH forwarding accepted' >&2; exit 1
fi
echo 'Initial reconstruction using candidate digest through restricted SSH'
image="$first"
ssh_demo "trigger $image $GITHUB_SHA 2026-01-01T00:00:00Z"
if curl -q --proto '=https' --silent --max-time 10 "$url/demo-health/" >/dev/null; then
    echo 'Unexpectedly trusted synthetic TLS certificate' >&2
    exit 1
fi
verify_witness
# A wrong mount marker must abort before stopping the healthy instance.
printf 'wrong-project\n' | sudo tee "$root/storage/.demo-storage" >/dev/null
if rebuild nightly; then
    echo 'Unexpected rebuild on wrong storage identity' >&2; exit 1
fi
printf '%s\n' "$project" | sudo tee "$root/storage/.demo-storage" >/dev/null
[[ "$(https --fail "$url/demo-health/")" == "$image" ]]
as_demo test ! -e "$root/state/rebuild-pending"
# Verify the actual read-only rootfs and bounded tmpfs in the running candidate.
compose exec -T web python -c '
import os
assert os.statvfs("/app").f_flag & os.ST_RDONLY
import stat
assert stat.S_ISSOCK(os.stat("/app/run/gunicorn.sock").st_mode)
tmp = os.statvfs("/tmp")
assert 0 < tmp.f_blocks * tmp.f_frsize <= 64 * 1024**2
assert not (tmp.f_flag & os.ST_RDONLY)
'
# No TCP port or IP network is available to the isolated application.
web_id="$(compose ps -q web)"
[[ "$(rootless_docker inspect --format '{{.HostConfig.NetworkMode}}' "$web_id")" == none ]]
[[ -z "$(rootless_docker port "$web_id")" ]]
# The application cannot access the other daemon's registry.
compose exec -T web python -c '
import socket
try:
    connection = socket.create_connection(("10.0.2.2", 5000), timeout=2)
except OSError:
    pass
else:
    connection.close()
    raise SystemExit("Unexpected access to host service")
'
expected="$(baseline)"
[[ -n "$expected" ]]
login "$workspace/old.cookies"
mutate
# A foreign container on the shared daemon must also block deletion.
foreign="$(rootless_docker create --label com.docker.compose.project=foreign \
    --mount "type=bind,src=$root/storage/data,dst=/witness,readonly" --entrypoint true "$first")"
if rebuild nightly; then
    echo 'Unexpected rebuild with foreign bind consumer' >&2; exit 1
fi
rootless_docker rm "$foreign" >/dev/null
[[ "$(https --fail "$url/demo-health/")" == "$image" ]]
echo 'Nightly reconstruction using the recorded digest through system systemd'
systemd-analyze calendar '*-*-* 03:00:00 UTC'
sed -e "s@/opt/docker/rootless/oxomium-demo/scripts/rebuild-demo.sh@$root/rebuild-demo.sh@g" \
    -e "s@/opt/docker/rootless/oxomium-demo@$root@g" \
    -e "s@/var/opt/oxomium-demo/storage@$root/storage@g" \
    -e "s@/var/opt/oxomium-demo/state@$root/state@g" \
    -e "s/1002/$runtime_uid/g" \
    -e "/^Environment=HOME=/a Environment=CURL_CA_BUNDLE=$workspace/cert.pem" \
    "$source_root/deploy/demo/oxomium-demo-reset.service" \
    | sudo tee /etc/systemd/system/oxomium-demo-reset.service >/dev/null
printf '[Unit]\nDescription=Disposable demo timer test\n[Timer]\nOnActiveSec=1s\nAccuracySec=1s\nUnit=oxomium-demo-reset.service\n' \
    | sudo tee /etc/systemd/system/oxomium-demo-reset.timer >/dev/null
sudo systemctl daemon-reload
sudo systemctl start oxomium-demo-reset.timer
completed=false
for attempt in {1..120}; do
    timestamp="$(sudo systemctl show oxomium-demo-reset.service -p ExecMainExitTimestampMonotonic --value)"
    if [[ "$timestamp" != 0 && -n "$timestamp" ]]; then
        [[ "$(sudo systemctl show oxomium-demo-reset.service -p Result --value)" == success ]]
        completed=true; break
    fi
    sleep 2
done
[[ "$completed" == true ]]
sudo systemctl stop oxomium-demo-reset.timer
verify_clean
login "$workspace/old.cookies"
mutate
echo 'Reconstruction using a second release digest'
image="$second"
ssh_demo "trigger $image $GITHUB_SHA 2026-01-02T00:00:00Z"
verify_clean
login "$workspace/new.cookies"
[[ "$(as_demo cat "$root/state/deployed-release")" == "$second $GITHUB_SHA 2026-01-02T00:00:00Z" ]]
as_demo test ! -e "$root/state/rebuild-pending"
# A rootful socket or unavailable rootless daemon must never trigger deletion.
sed 's@readonly SOCKET="/run/user/\$EUID/docker.sock"@readonly SOCKET="/var/run/docker.sock"@' \
    "$root/rebuild-demo.sh" > "$workspace/wrong-daemon.sh"
if as_demo systemd-run --user --wait --pipe --collect --quiet bash "$workspace/wrong-daemon.sh" nightly; then
    echo 'Unexpected rootful daemon access' >&2; exit 1
fi
as_demo systemctl --user stop docker.service
if rebuild nightly; then
    echo 'Unexpected rebuild with daemon stopped' >&2; exit 1
fi
as_demo test ! -e "$root/state/rebuild-pending"
verify_witness rootful
echo 'End-to-end rootless reconstruction passed: real socket activation, separate identities, bounded bind reset, HTTPS and rootful witnesses.'
