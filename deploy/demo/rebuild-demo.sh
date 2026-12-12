#!/usr/bin/env bash
# Only the explicitly provisioned demo installation may use this script.
set -Eeuo pipefail
umask 077
readonly ROOT=/opt/docker/rootless/oxomium-demo PROJECT=oxomium-demo
readonly STORAGE=/var/opt/oxomium-demo/storage STATE=/var/opt/oxomium-demo/state
readonly DATA_ROOT=/var/lib/docker-rootless
readonly TRUSTED_UID=0 RUNTIME_USER=docker-rootless
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
readonly IMAGE_PATTERN='^docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}$'
readonly SHA_PATTERN='^[0-9a-f]{40}$'
readonly TIME_PATTERN='^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'
fail() { printf 'Demo rebuild failed: %s\n' "$*" >&2; exit 1; }
log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

# Never accept a caller-controlled Compose project, directory or Docker context.
[[ "$EUID" != 0 && "$(id -un)" == "$RUNTIME_USER" ]] || fail 'Expected unprivileged demo account'
readonly SOCKET="/run/user/$EUID/docker.sock"
[[ -d "$ROOT" && "$(realpath -e "$ROOT")" == "$ROOT" ]] || fail 'Unexpected installation directory'
trusted_file() {
    local path="$1" owner mode
    owner="$(stat -c '%u' "$path")"
    mode="$(stat -c '%a' "$path")"
    [[ "$owner" == "$TRUSTED_UID" && "$mode" =~ ^[0-7]{3,4}$ ]] || fail "Untrusted ownership or mode: $path"
    [[ "$mode" =~ [0145][0145]$ ]] || fail "Writable trusted file: $path"
}
trusted_file "$ROOT"
cd "$ROOT"
for file in .demo-instance .env compose.yaml health-url; do
    [[ -f "$file" && ! -L "$file" ]] || fail "Missing or unsafe $file"
    trusted_file "$file"
done
[[ "$(stat -c '%a:%g' .env)" == "640:$(id -g)" ]] || fail 'Expected root-owned configuration mode 0640 and dedicated group'
[[ "$(cat .demo-instance)" == "$PROJECT" ]] || fail 'Demo marker does not match'
for directory in "$STATE"; do
    [[ -d "$directory" && ! -L "$directory" && "$(realpath -e "$directory")" == "$directory" ]] || fail 'Unexpected runtime directory'
    [[ "$(stat -c '%u:%a' "$directory")" == "$EUID:700" ]] || fail 'Unsafe runtime directory owner/mode'
done
[[ -d "$DATA_ROOT" && ! -L "$DATA_ROOT" && "$(realpath -e "$DATA_ROOT")" == "$DATA_ROOT" && "$(stat -c '%u' "$DATA_ROOT")" == "$EUID" ]] || fail 'Unexpected engine storage'
# Protect the installation path against renames by the runtime group.
[[ "$(stat -c '%u' "$(dirname "$ROOT")")" == "$TRUSTED_UID" ]] || fail 'Untrusted installation parent'
if [[ -w "$(dirname "$ROOT")" && ! -k "$(dirname "$ROOT")" ]]; then fail 'Writable installation parent without sticky bit'; fi
cd "$STATE"
for file in .rebuild.lock deployed-release rebuild-pending; do
    [[ ! -L "$file" ]] || fail "Unsafe $file"
    if [[ -e "$file" ]]; then
        [[ -f "$file" && "$(stat -c '%u:%a' "$file")" == "$EUID:600" ]] || fail "Unsafe state file: $file"
    fi
done
exec 9>.rebuild.lock
flock -w 120 9 || fail 'Another rebuild holds the lock'

unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_CONFIG
unset COMPOSE_PATH_SEPARATOR COMPOSE_DISABLE_ENV_FILE COMPOSE_PARALLEL_LIMIT
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_ENV_FILES
docker_local() { docker --host "unix://$SOCKET" "$@"; }
check_daemon() {
    [[ -S "$SOCKET" && ! -L "$SOCKET" && "$(realpath -e "$SOCKET")" == "$SOCKET" ]] || fail 'Shared rootless socket unavailable'
    [[ "$(stat -c '%u' "$SOCKET")" == "$EUID" ]] || fail 'Unexpected socket owner'
    docker_local info --format '{{json .}}' | python3 -c '
import json, sys
info = json.load(sys.stdin)
if not (any(option.split(",")[0] == "name=rootless" for option in info.get("SecurityOptions", []))
        and info.get("DockerRootDir") == sys.argv[1]
        and info.get("CgroupDriver") == "systemd" and str(info.get("CgroupVersion")) == "2"
        and all(info.get(key) is True for key in ("MemoryLimit", "CpuCfsQuota", "PidsLimit"))):
    raise SystemExit("Unexpected daemon identity or unavailable cgroup limits")
' "$DATA_ROOT" || fail 'Rootless daemon verification failed'
}
compose() {
    docker_local compose --project-name "$PROJECT" --project-directory "$ROOT" \
        --env-file "$ROOT/.env" -f "$ROOT/compose.yaml" "$@"
}
read_state() {
    [[ -f deployed-release && ! -L deployed-release ]] || fail 'No successful release is recorded'
    read -r old_image old_sha old_time extra < deployed-release
    [[ "$old_image" =~ $IMAGE_PATTERN && "$old_sha" =~ $SHA_PATTERN && "$old_time" =~ $TIME_PATTERN && -z "$extra" ]] \
        || fail 'Invalid recorded release'
}
mode="${1:-}"
case "$mode" in
    nightly)
        [[ $# == 1 ]] || fail 'Unexpected nightly arguments'
        [[ ! -e rebuild-pending ]] || fail 'Previous rebuild failed; explicit recovery required'
        read_state
        image="$old_image"; revision="$old_sha"; published="$old_time"
        ;;
    release|recover)
        [[ $# == 4 ]] || fail 'Expected image digest, commit and publication time'
        image="$2"; revision="$3"; published="$4"
        [[ "$image" =~ $IMAGE_PATTERN && "$revision" =~ $SHA_PATTERN && "$published" =~ $TIME_PATTERN ]] \
            || fail 'Invalid release identity'
        if [[ "$mode" == release && -f deployed-release ]]; then
            read_state
            [[ "$published" > "$old_time" || "$published" == "$old_time" ]] || fail 'Refusing superseded release'
            if [[ "$published" == "$old_time" && ( "$image" != "$old_image" || "$revision" != "$old_sha" ) ]]; then
                fail 'Release identity conflicts with recorded publication'
            fi
        fi
        ;;
    *) fail 'Usage: rebuild-demo.sh nightly | release IMAGE SHA PUBLISHED_AT | recover IMAGE SHA PUBLISHED_AT' ;;
esac
export OXOMIUM_IMAGE_REF="$image"
health_url="$(cat "$ROOT/health-url")"
[[ "$health_url" =~ ^https://[A-Za-z0-9.-]+(:[0-9]+)?/demo-health/$ ]] || fail 'Invalid HTTPS health endpoint'

check_host_bounds() {
    # Never use the underlying directory when the bounded mount is absent.
    [[ -d "$STORAGE" && ! -L "$STORAGE" && "$(realpath -e "$STORAGE")" == "$STORAGE" ]] || fail 'Unsafe storage path'
    [[ "$(findmnt --mountpoint "$STORAGE" -n -o TARGET,FSTYPE)" == "$STORAGE ext4" ]] || fail 'Bounded ext4 mount unavailable'
    [[ "$(stat -c '%u' "$STORAGE")" == "$TRUSTED_UID" && ! -w "$STORAGE" ]] || fail 'Untrusted storage mount root'
    [[ -f "$STORAGE/.demo-storage" && ! -L "$STORAGE/.demo-storage" ]] || fail 'Missing storage identity marker'
    trusted_file "$STORAGE/.demo-storage"
    [[ "$(cat "$STORAGE/.demo-storage")" == "$PROJECT" ]] || fail 'Wrong storage identity'
    local device
    device="$(stat -c '%d' "$STORAGE")"
    [[ "$device" != "$(stat -c '%d' "$(dirname "$STORAGE")")" ]] || fail 'Storage is not a separate filesystem'
    for name in data media staticfiles; do
        [[ -d "$STORAGE/$name" && ! -L "$STORAGE/$name" && "$(realpath -e "$STORAGE/$name")" == "$STORAGE/$name" ]] || fail 'Unsafe application directory'
        [[ "$(stat -c '%d' "$STORAGE/$name")" == "$device" ]] || fail 'Unexpected application filesystem'
    done
    [[ "$(findmnt -R -n -o TARGET "$STORAGE" | wc -l)" == 1 ]] || fail 'Nested storage mount'
    python3 - "$STORAGE" "$DATA_ROOT" <<'PY'
import os
import sys
fs = os.statvfs(sys.argv[1])
if not 0 < fs.f_blocks * fs.f_frsize <= 4 * 1024**3:
    raise SystemExit("Demo filesystem exceeds the 4 GiB budget")
shared = os.statvfs(sys.argv[2])
if shared.f_bavail * shared.f_frsize < 2 * 1024**3:
    raise SystemExit("Shared Docker storage below 2 GiB free")
PY
}
check_host_bounds || fail 'Host resource boundary verification failed'
check_daemon
# Validate the rendered Compose configuration without writing its secrets to logs.
# Fixed names and mount destinations are checked before any data is destroyed.
compose config --format json | python3 -c '
import json, sys
c = json.load(sys.stdin)
def require(ok):
    if not ok:
        raise SystemExit("Unsafe demo Compose configuration")
require(c.get("name") == "oxomium-demo")
require(set(c.get("services", {})) == {"web"})
w = c["services"]["web"]
require(w.get("image") == sys.argv[2] and not w.get("build"))
require(not w.get("privileged") and not w.get("network_mode") and not w.get("devices")
        and not w.get("cap_add") and not w.get("volumes_from") and not w.get("pid")
        and not w.get("ipc") and not w.get("userns_mode") and not w.get("entrypoint")
        and not w.get("command") and not w.get("user"))
require(w.get("read_only") is True)
require(w.get("tmpfs") == ["/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777"])
require(w.get("logging", {}).get("driver") == "json-file"
        and w["logging"].get("options") == {"max-size": "10m", "max-file": "3"})
require("ALL" in w.get("cap_drop", []) and "no-new-privileges:true" in w.get("security_opt", []))
require(0 < float(w.get("cpus", 0)) <= 2 and 0 < int(w.get("mem_limit", 0)) <= 1073741824
        and 0 < int(w.get("pids_limit", 0)) <= 128)
require(set(w.get("networks", {})) == {"default"})
require(set(c.get("networks", {})) == {"default"} and c["networks"]["default"].get("internal") is True
        and not c["networks"]["default"].get("external") and not c["networks"]["default"].get("driver_opts"))
e = w.get("environment", {})
require(str(e.get("OXOMIUM_DEMO_INSTANCE", "")).lower() == "true")
require(str(e.get("DEBUG", "")).lower() == "false")
require(e.get("DB_NAME") == "data/demo.sqlite3" and e.get("MEDIA_ROOT") == "/app/media")
require(e.get("STATIC_ROOT") == "/app/staticfiles" and e.get("DEMO_IMAGE_REF") == sys.argv[2])
require(str(e.get("SESSION_COOKIE_SECURE", "")).lower() == "true")
require(str(e.get("SECURE_SSL_REDIRECT", "")).lower() == "true")
require(str(e.get("SESSION_COOKIE_HTTPONLY", "")).lower() == "true")
require(int(e.get("SECURE_HSTS_SECONDS", 0)) >= 31536000)
require(bool(e.get("SECRET_KEY")) and bool(e.get("DEMO_PASSWORD"))
        and e.get("SECRET_KEY") != "replace-with-a-unique-secret"
        and e.get("DEMO_PASSWORD") != "replace-with-a-demo-password")
ports = w.get("ports", [])
require(len(ports) == 1 and ports[0].get("host_ip") == "127.0.0.1"
        and str(ports[0].get("published")) == "8001" and ports[0].get("target") == 8000)
mounts = w.get("volumes", [])
require(len(mounts) == 3 and not c.get("volumes"))
require({(v.get("type"), v.get("source"), v.get("target")) for v in mounts} ==
        {("bind", sys.argv[1] + "/" + name, "/app/" + name)
         for name in ("data", "media", "staticfiles")})
require(all(v.get("bind", {}).get("create_host_path", False) is False
            and v.get("bind", {}).get("propagation", "rprivate") in ("", "private", "rprivate") and not v.get("read_only") for v in mounts))
' "$STORAGE" "$image"

check_foreign_mounts() {
    # Check every container on the shared daemon, including stopped consumers.
    local ids id details
    ids="$(docker_local ps -aq)"
    while IFS= read -r id; do
        [[ -n "$id" ]] || continue
        details="$(docker_local inspect "$id")"
        python3 -c '
import json, os, sys
c = json.load(sys.stdin)[0]
labels = c["Config"].get("Labels") or {}
if labels.get("com.docker.compose.project") == sys.argv[2]:
    raise SystemExit(0)  # separately verified by check_project_containers
root = sys.argv[1]
for m in c.get("Mounts", []):
    source = m.get("Source")
    if source and os.path.isabs(source):
        source = os.path.realpath(source)
        if os.path.commonpath([root, source]) in (root, source):
            raise SystemExit("Foreign container has access to demo storage")
if sys.argv[2] + "_default" in (c.get("NetworkSettings", {}).get("Networks") or {}):
    raise SystemExit("Foreign container attached to demo network")
' "$STORAGE" "$PROJECT" <<< "$details" || fail 'Foreign storage or network consumer'
    done <<< "$ids"
}
check_project_containers() {
    local ids id ownership
    ids="$(docker_local ps -aq --filter "label=com.docker.compose.project=$PROJECT")"
    while IFS= read -r id; do
        [[ -n "$id" ]] || continue
        ownership="$(docker_local inspect --format '{{ index .Config.Labels "com.docker.compose.project" }}:{{ index .Config.Labels "com.docker.compose.service" }}:{{ index .Config.Labels "com.docker.compose.project.working_dir" }}:{{ index .Config.Labels "com.docker.compose.project.config_files" }}' "$id")"
        [[ "$ownership" == "$PROJECT:web:$ROOT:$ROOT/compose.yaml" ]] || fail 'Unexpected container in demo project'
    done <<< "$ids"
}
check_project_containers
check_foreign_mounts
# Candidate preflight uses no production or demo mounts, no network and dummy credentials.
log "Preparing $mode revision=$revision image=$image"
docker_local pull "$image"
docker_local run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --pids-limit 64 --memory 256m --cpus 1 \
    -e OXOMIUM_DEMO_INSTANCE=true -e DEBUG=False -e SECRET_KEY=preflight-only \
    -e DEMO_USERNAME=preflight -e DEMO_PASSWORD=preflight-only \
    --entrypoint python "$image" manage.py initialize_demo --check-config
check_daemon
check_host_bounds
check_project_containers
check_foreign_mounts
# Probe the actual daemon's mount namespace and candidate UID before deletion.
device="$(stat -c '%d' "$STORAGE")"
compose run --rm --no-deps -T --entrypoint python web -c '
import os, sys
for name in ("data", "media", "staticfiles"):
    path = "/app/" + name
    if os.stat(path).st_dev != int(sys.argv[1]) or not os.access(path, os.W_OK | os.X_OK):
        raise SystemExit("Demo mount not visible or candidate UID cannot write")
' "$device"

# The pending marker prevents an unattended nightly rollback after a failed release.
# It is written before stopping any application processes.
printf '%s %s %s\n' "$image" "$revision" "$published" > rebuild-pending
started=false
response="$(mktemp)"
cleanup() {
    local rc=$?
    trap - EXIT
    rm -f "$response"
    if (( rc != 0 )); then
        if [[ "$started" == true ]]; then compose stop web || true; fi
        log 'Rebuild failed; inspect journal and recover explicitly'
    fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
log 'Stopping demo containers'
compose down
[[ -z "$(docker_local ps -aq --filter "label=com.docker.compose.project=$PROJECT")" ]] || fail 'Demo containers remain after shutdown'
check_foreign_mounts
check_host_bounds
# The application identity deletes only the contents of the three fixed bind
# mounts, never their roots or any host-selected path. Symlinks are unlinked.
log 'Clearing bounded demo data, media and static files'
compose run --rm --no-deps -T --entrypoint python web -c '
import os, shutil, sys
if not shutil.rmtree.avoids_symlink_attacks:
    raise SystemExit("Symlink-safe removal unavailable")
device = int(sys.argv[1])
for name in ("data", "media", "staticfiles"):
    root = "/app/" + name
    if os.stat(root).st_dev != device:
        raise SystemExit("Unexpected demo mount")
    for base, directories, files in os.walk(root, followlinks=False):
        for entry in directories + files:
            if os.lstat(os.path.join(base, entry)).st_dev != device:
                raise SystemExit("Nested filesystem in demo storage")
    for entry in os.scandir(root):
        if entry.is_dir(follow_symlinks=False):
            shutil.rmtree(entry.path)
        else:
            os.unlink(entry.path)
' "$device"

log 'Migrating, loading released fixtures, provisioning demo account and refreshing static files'
compose run --rm --no-deps -T --entrypoint /bin/sh web -ec \
    'python manage.py migrate --no-input && python manage.py initialize_demo && python manage.py collectstatic --clear --no-input && python manage.py smoke_demo'
log 'Starting initialized application'
started=true
compose up --detach --wait --wait-timeout 120 web
container="$(compose ps -q web)"
[[ -n "$container" ]] || fail 'Web container not running'
[[ "$(docker_local inspect --format '{{.Image}}' "$container")" == "$(docker_local image inspect --format '{{.Id}}' "$image")" ]] \
    || fail 'Running container image does not match release digest'

# Verify effective kernel limits rather than only Docker configuration.
compose exec -T web python -c '
from pathlib import Path
cg = Path("/sys/fs/cgroup")
quota, period = (cg / "cpu.max").read_text().split()
if quota == "max" or not 0 < int(quota) / int(period) <= 2:
    raise SystemExit("CPU limit missing")
if not 0 < int((cg / "memory.max").read_text()) <= 1073741824:
    raise SystemExit("Memory limit missing")
if not 0 < int((cg / "pids.max").read_text()) <= 128:
    raise SystemExit("PID limit missing")
' || fail 'Container resource limits are not effective'

healthy=false
for attempt in {1..12}; do
    if status="$(curl -q --proto '=https' --silent --show-error --max-time 10 \
        --output "$response" --write-out '%{http_code}' "$health_url")" \
        && [[ "$status" == 200 ]] && [[ "$(cat "$response")" == "$image" ]]; then
        healthy=true; break
    fi
    sleep 5
done
[[ "$healthy" == true ]] || fail 'HTTPS readiness check failed'
state="$(mktemp "$STATE/.deployed-release.XXXXXX")"
printf '%s %s %s\n' "$image" "$revision" "$published" > "$state"
mv -T "$state" deployed-release
rm -f rebuild-pending
log "Rebuild succeeded revision=$revision image=$image"
