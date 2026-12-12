#!/usr/bin/env bash
# Only the explicitly provisioned demo installation may use this script.
set -Eeuo pipefail
umask 077
readonly ROOT=/opt/oxomium-demo PROJECT=oxomium-demo
readonly TRUSTED_UID=0 RUNTIME_USER=oxomium-demo
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
readonly IMAGE_PATTERN='^docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}$'
readonly SHA_PATTERN='^[0-9a-f]{40}$'
readonly TIME_PATTERN='^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'
fail() { printf 'Demo rebuild failed: %s\n' "$*" >&2; exit 1; }
log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

# Never accept a caller-controlled Compose project, directory or Docker context.
[[ "$EUID" != 0 && "$(id -un)" == "$RUNTIME_USER" ]] || fail 'Expected unprivileged demo account'
readonly STATE="$ROOT/state" DATA_ROOT="$ROOT/docker-data/engine"
readonly CGROUP="/sys/fs/cgroup/user.slice/user-$EUID.slice"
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
[[ -d staticfiles && ! -L staticfiles && "$(realpath -e staticfiles)" == "$ROOT/staticfiles" ]] || fail 'Unexpected static directory'
for directory in "$STATE" "$ROOT/docker-data"; do
    [[ -d "$directory" && ! -L "$directory" && "$(realpath -e "$directory")" == "$directory" ]] || fail 'Unexpected runtime directory'
    [[ "$(stat -c '%u:%a' "$directory")" == "$EUID:700" ]] || fail 'Unsafe runtime directory owner/mode'
done
[[ -d "$DATA_ROOT" && ! -L "$DATA_ROOT" && "$(realpath -e "$DATA_ROOT")" == "$DATA_ROOT" && "$(stat -c '%u' "$DATA_ROOT")" == "$EUID" ]] || fail 'Unexpected engine storage'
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
    [[ -S "$SOCKET" && ! -L "$SOCKET" && "$(realpath -e "$SOCKET")" == "$SOCKET" ]] || fail 'Dedicated rootless socket unavailable'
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
    # The complete demo installation must be on its own bounded filesystem.
    [[ "$(findmnt --mountpoint "$ROOT" -n -o TARGET)" == "$ROOT" ]] || fail 'Dedicated demo filesystem not mounted'
    local device
    device="$(stat -c '%d' "$ROOT")"
    [[ "$device" != "$(stat -c '%d' /)" ]] || fail 'Demo shares the host root filesystem'
    for path in "$STATE" "$DATA_ROOT" "$ROOT/staticfiles"; do
        [[ "$(stat -c '%d' "$path")" == "$device" ]] || fail 'Demo storage outside bounded filesystem'
    done
    python3 - "$ROOT" "$CGROUP" <<'PY'
import os
from pathlib import Path
import sys

root, cg = Path(sys.argv[1]), Path(sys.argv[2])
fs = os.statvfs(root)
if not 0 < fs.f_blocks * fs.f_frsize <= 20 * 1024**3:
    raise SystemExit("Demo filesystem exceeds the 20 GiB budget")
quota, period = (cg / "cpu.max").read_text().split()
if quota == "max" or not 0 < int(quota) / int(period) <= 3:
    raise SystemExit("Demo user slice CPU limit missing")
if not 0 < int((cg / "memory.max").read_text()) <= 3 * 1024**3:
    raise SystemExit("Demo user slice memory limit missing")
if not 0 < int((cg / "pids.max").read_text()) <= 512:
    raise SystemExit("Demo user slice PID limit missing")
if not Path("/proc/self/cgroup").read_text().split("::", 1)[-1].startswith("/user.slice/" + cg.name + "/"):
    raise SystemExit("Rebuild is not running inside the dedicated user slice")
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
mounts = {(v.get("type"), v.get("source"), v.get("target")) for v in w.get("volumes", [])}
require(mounts == {("volume", "data", "/app/data"), ("volume", "media", "/app/media"),
                   ("bind", sys.argv[1] + "/staticfiles", "/app/staticfiles")})
require(set(c.get("volumes", {})) == {"data", "media"})
for name, v in c["volumes"].items():
    require(v.get("name") == "oxomium-demo_" + name and not v.get("external")
            and not v.get("driver_opts") and v.get("driver", "local") == "local"
            and v.get("labels", {}).get("oxomium.demo.disposable") == "true")
' "$ROOT" "$image"

check_volumes() {
    local existing name volume actual attached id owner
    existing="$(docker_local volume ls --format '{{.Name}}')"
    for name in data media; do
        volume="${PROJECT}_$name"
        if grep -Fxq "$volume" <<< "$existing"; then
            actual="$(docker_local volume inspect --format '{{ index .Labels "com.docker.compose.project" }}:{{ index .Labels "com.docker.compose.volume" }}:{{ index .Labels "oxomium.demo.disposable" }}:{{ .Driver }}:{{ len .Options }}' "$volume")"
            [[ "$actual" == "$PROJECT:$name:true:local:0" ]] || fail "Unexpected ownership or driver of $volume"
            attached="$(docker_local ps -aq --filter "volume=$volume")"
            while IFS= read -r id; do
                [[ -n "$id" ]] || continue
                owner="$(docker_local inspect --format '{{ index .Config.Labels "com.docker.compose.project" }}:{{ index .Config.Labels "com.docker.compose.service" }}' "$id")"
                [[ "$owner" == "$PROJECT:web" ]] || fail "Volume $volume is shared with another container"
            done <<< "$attached"
        fi
    done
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
check_volumes
# Candidate preflight uses no production or demo mounts, no network and dummy credentials.
log "Preparing $mode revision=$revision image=$image"
docker_local pull "$image"
docker_local run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --pids-limit 64 --memory 256m --cpus 1 \
    -e OXOMIUM_DEMO_INSTANCE=true -e DEBUG=False -e SECRET_KEY=preflight-only \
    -e DEMO_USERNAME=preflight -e DEMO_PASSWORD=preflight-only \
    --entrypoint python "$image" manage.py initialize_demo --check-config
check_daemon
check_project_containers
check_volumes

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
check_volumes
existing="$(docker_local volume ls --format '{{.Name}}')"
for name in data media; do
    volume="${PROJECT}_$name"
    if grep -Fxq "$volume" <<< "$existing"; then
        log "Recreating $volume"
        docker_local volume rm "$volume"
    fi
done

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
