#!/usr/bin/env bash
# Only the explicitly provisioned demo installation may use this script.
set -Eeuo pipefail
umask 077
readonly ROOT=/opt/oxomium-demo PROJECT=oxomium-demo
readonly TRUSTED_UID=0
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
readonly IMAGE_PATTERN='^docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}$'
readonly SHA_PATTERN='^[0-9a-f]{40}$'
readonly TIME_PATTERN='^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'
fail() { printf 'Demo rebuild failed: %s\n' "$*" >&2; exit 1; }
log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

# Never accept a caller-controlled Compose project, directory or Docker context.
[[ -d "$ROOT" && "$(realpath -e "$ROOT")" == "$ROOT" ]] || fail 'Unexpected installation directory'
trusted_file() {
    local path="$1" owner mode
    owner="$(stat -c '%u' "$path")"
    mode="$(stat -c '%a' "$path")"
    [[ "$owner" == "$TRUSTED_UID" ]] && (( (8#$mode & 022) == 0 )) || fail "Untrusted ownership or mode: $path"
}
trusted_file "$ROOT"
cd "$ROOT"
for file in .demo-instance .env compose.yaml health-url; do
    [[ -f "$file" && ! -L "$file" ]] || fail "Missing or unsafe $file"
    trusted_file "$file"
done
[[ "$(stat -c '%a' .env)" == 600 ]] || fail 'Demo configuration must have mode 0600'
[[ "$(cat .demo-instance)" == "$PROJECT" ]] || fail 'Demo marker does not match'
[[ -d staticfiles && ! -L staticfiles && "$(realpath -e staticfiles)" == "$ROOT/staticfiles" ]] || fail 'Unexpected static directory'
for file in .rebuild.lock deployed-release rebuild-pending; do
    [[ ! -L "$file" ]] || fail "Unsafe $file"
    if [[ -e "$file" ]]; then
        [[ -f "$file" ]] || fail "Not a regular file: $file"
        trusted_file "$file"
    fi
done
exec 9>.rebuild.lock
flock -w 120 9 || fail 'Another rebuild holds the lock'

unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_CONFIG
unset COMPOSE_PATH_SEPARATOR COMPOSE_DISABLE_ENV_FILE COMPOSE_PARALLEL_LIMIT
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_ENV_FILES
docker_local() { docker --host unix:///var/run/docker.sock "$@"; }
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
health_url="$(cat health-url)"
[[ "$health_url" =~ ^https://[A-Za-z0-9.-]+(:[0-9]+)?/demo-health/$ ]] || fail 'Invalid HTTPS health endpoint'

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
require(float(w.get("cpus", 0)) > 0 and int(w.get("mem_limit", 0)) > 0 and int(w.get("pids_limit", 0)) > 0)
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
state="$(mktemp "$ROOT/.deployed-release.XXXXXX")"
printf '%s %s %s\n' "$image" "$revision" "$published" > "$state"
mv -T "$state" deployed-release
rm -f rebuild-pending
log "Rebuild succeeded revision=$revision image=$image"
