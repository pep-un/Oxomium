#!/usr/bin/env bash
# Run Compose against the verified OCI candidate without rebuilding.
set -euo pipefail
layout="$1"
image="oxomium:validated"
skopeo copy "oci:$layout" "docker-daemon:$image"
image_id="$(python3 scripts/ci/oci_candidate.py runtime "$layout" "$image")"
docker run --rm -e SECRET_KEY --entrypoint python "$image" manage.py check
cp .env.example .env
override="$(mktemp "$RUNNER_TEMP/compose-override-XXXXXX.yaml")"
printf 'services:\n  web:\n    image: %s\n    pull_policy: never\n' "$image" > "$override"
compose=(docker compose --project-name oxomium-ci -f compose.yaml -f "$override")
cleanup() {
  local status=$?
  trap - EXIT
  if (( status != 0 )); then
    "${compose[@]}" logs --no-color 2>&1 | tee "$RUNNER_TEMP/test-image.log" || true
  fi
  "${compose[@]}" down --volumes --remove-orphans || status=1
  rm -f "$override" .env "${headers:-}"
  exit "$status"
}
trap cleanup EXIT
docker pull nginx:alpine
"${compose[@]}" up --no-build --pull never --detach --wait --wait-timeout 60
container="$("${compose[@]}" ps -q web)"
[[ -n "$container" && "$(docker inspect --format '{{.Image}}' "$container")" == "$image_id" ]]
headers="$(mktemp "$RUNNER_TEMP/root-headers-XXXXXX")"
status="$(curl -q --silent --show-error --max-time 10 --output /dev/null --dump-header "$headers" --write-out '%{http_code}' http://127.0.0.1:3000/)"
[[ "$status" == 302 ]] || { echo "::error::Root returned HTTP $status, expected 302"; exit 1; }
tr -d '\r' < "$headers" | grep -Eiq '^Location: /accounts/login/\?next=/
rm -f "$headers"
for path in /accounts/login/ /static/admin/css/base.css; do
  status="$(curl -q --silent --show-error --max-time 10 --output /dev/null --write-out '%{http_code}' "http://127.0.0.1:3000$path")"
  [[ "$status" == 200 ]] || { echo "::error::$path returned HTTP $status, expected 200"; exit 1; }
done
printf '### Test Image\nVerified Docker runtime image ID %s; Compose used --no-build; root/login/static HTTP checks passed.\n' "$image_id" >> "$GITHUB_STEP_SUMMARY"
 || { echo '::error::Unexpected root redirect'; exit 1; }
rm -f "$headers"
for path in /accounts/login/ /static/admin/css/base.css; do
  status="$(curl -q --silent --show-error --max-time 10 --output /dev/null --write-out '%{http_code}' "http://127.0.0.1:3000$path")"
  [[ "$status" == 200 ]] || { echo "::error::$path returned HTTP $status, expected 200"; exit 1; }
done
printf '### Test Image\nVerified Docker runtime image ID %s; Compose used --no-build; root/login/static HTTP checks passed.\n' "$image_id" >> "$GITHUB_STEP_SUMMARY"
