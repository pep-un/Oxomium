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
workspace="$(mktemp -d /tmp/oxomium-demo-ci.XXXXXXXX)"
project="oxomium-e2e-$(basename "$workspace" | cut -d. -f2 | tr '[:upper:]' '[:lower:]')"
root="$workspace/install"
registry="$project-registry"
proxy="$project-proxy"
witness="$project-witness"
registry_repo=127.0.0.1:5000/oxomium
image=''
second_container=''
password='synthetic-ci-demo-password'
url=https://127.0.0.1
cleanup() {
    local rc=$?
    trap - EXIT
    if [[ -n "$image" && -f "$root/compose.yaml" ]]; then
        if (( rc != 0 )); then
            sudo env OXOMIUM_IMAGE_REF="$image" docker compose --project-name "$project" \
                --project-directory "$root" --env-file "$root/.env" -f "$root/compose.yaml" logs --tail 80 >&2 || true
        fi
        sudo env OXOMIUM_IMAGE_REF="$image" docker compose --project-name "$project" \
            --project-directory "$root" --env-file "$root/.env" -f "$root/compose.yaml" down --volumes || true
    fi
    if [[ -n "$second_container" ]]; then docker rm -f "$second_container" >/dev/null 2>&1 || true; fi
    docker rm -f "$proxy" "$registry" >/dev/null 2>&1 || true
    docker volume rm "$witness" >/dev/null 2>&1 || true
    sudo rm -rf -- "$workspace"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
chmod 755 "$workspace"
# The test names and paths are unique; no production installation is opened.
sudo install -d -o root -g root -m 755 "$root" "$root/staticfiles"
sudo install -o root -g root -m 644 "$source_root/deploy/demo/compose.yaml" "$root/compose.yaml"
sudo sed -i "s/oxomium-demo/$project/g" "$root/compose.yaml"
printf '%s\n' "$project" | sudo tee "$root/.demo-instance" >/dev/null
printf '%s/demo-health/\n' "$url" | sudo tee "$root/health-url" >/dev/null
sudo install -o root -g root -m 600 "$source_root/deploy/demo/env.example" "$root/.env"
secret="$(openssl rand -hex 48)"
sudo sed -i \
    -e "s/replace-with-a-unique-secret/$secret/" \
    -e "s/replace-with-a-demo-password/$password/" \
    -e 's/^ALLOWED_HOSTS=.*/ALLOWED_HOSTS=127.0.0.1,localhost/' \
    "$root/.env"
# Only substitute test-specific constants in a disposable copy. The real guards,
# locking, pull, volume deletion, initialization, start and health logic run.
python3 - "$source_root/deploy/demo/rebuild-demo.sh" "$root" "$project" <<'PY' > "$workspace/rebuild-demo.sh"
import pathlib
import sys
text = pathlib.Path(sys.argv[1]).read_text()
assert "readonly ROOT=/opt/oxomium-demo PROJECT=oxomium-demo" in text
assert r"docker\.io/pepun/oxomium@sha256:" in text
print(text.replace("/opt/oxomium-demo", sys.argv[2])
      .replace("oxomium-demo", sys.argv[3])
      .replace(r"docker\.io/pepun/oxomium@sha256:", r"127\.0\.0\.1:5000/oxomium@sha256:"), end="")
PY
sudo install -o root -g root -m 755 "$workspace/rebuild-demo.sh" "$root/rebuild-demo.sh"
uid="$(docker run --rm --entrypoint id "$candidate" -u)"
gid="$(docker run --rm --entrypoint id "$candidate" -g)"
sudo chown "$uid:$gid" "$root/staticfiles"
# Bind the registry exclusively to loopback; Docker permits the local registry.
docker run -d --name "$registry" -p 127.0.0.1:5000:5000 registry:3 >/dev/null
for attempt in {1..20}; do
    if curl -q --fail --silent http://127.0.0.1:5000/v2/ >/dev/null; then break; fi
    sleep 1
done
curl -q --fail --silent --show-error http://127.0.0.1:5000/v2/ >/dev/null
publish_local() {
    local tag="$1" digest
    docker push "$tag" > "$workspace/push.log"
    digest="$(sed -nE 's/.*digest: (sha256:[0-9a-f]{64}).*/\1/p' "$workspace/push.log" | tail -n 1)"
    [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
    printf '%s@%s' "$registry_repo" "$digest"
}
docker tag "$candidate" "$registry_repo:first"
first="$(publish_local "$registry_repo:first")"
# Distinct image configuration, same application filesystem, to exercise digest handoff.
second_container="$(docker create "$candidate")"
docker commit --change 'LABEL org.oxomium.ci.revision=second' "$second_container" "$registry_repo:second" >/dev/null
docker rm "$second_container" >/dev/null
second_container=''
second="$(publish_local "$registry_repo:second")"
[[ "$first" != "$second" ]]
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
    sed "s@/opt/oxomium-demo/staticfiles/@$root/staticfiles/@g" "$source_root/deploy/demo/nginx.conf.example"
    printf '%s\n' '}' '}'
} > "$workspace/nginx.conf"
docker run -d --name "$proxy" --network host \
    -v "$workspace/nginx.conf:/etc/nginx/nginx.conf:ro" \
    -v "$workspace/cert.pem:/test/cert.pem:ro" -v "$workspace/key.pem:/test/key.pem:ro" \
    -v "$root/staticfiles:$root/staticfiles:ro" nginx:alpine >/dev/null
# Foreign volume contains a sentinel which must survive both rebuild modes.
docker volume create --label "com.docker.compose.project=$project-foreign" "$witness" >/dev/null
docker run --rm --network none --user 0 -v "$witness:/witness" \
    --entrypoint sh "$candidate" -ec 'printf untouched >/witness/sentinel'
compose() {
    sudo env OXOMIUM_IMAGE_REF="$image" docker compose --project-name "$project" \
        --project-directory "$root" --env-file "$root/.env" -f "$root/compose.yaml" "$@"
}
rebuild() {
    sudo env CURL_CA_BUNDLE="$workspace/cert.pem" bash "$root/rebuild-demo.sh" "$@"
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
verify_clean() {
    [[ "$(baseline)" == "$expected" ]]
    compose exec -T web python manage.py shell -c \
        'from conformity.models import Organization, Attachment; from django.core.files.storage import default_storage; assert not Organization.objects.filter(name="CI temporary organization").exists(); assert not Organization.objects.filter(description="CI altered record").exists(); assert not Attachment.objects.exists(); assert not default_storage.exists("attachments/ci-temporary.txt")'
    [[ "$(https -b "$workspace/old.cookies" -o /dev/null -w '%{http_code}' "$url/")" == 302 ]]
    [[ "$(https --fail "$url/demo-health/")" == "$image" ]]
    https --fail "$url/static/admin/css/base.css" >/dev/null
    [[ "$(docker run --rm --network none -v "$witness:/witness:ro" --entrypoint cat "$candidate" /witness/sentinel)" == untouched ]]
}
bash -n "$root/rebuild-demo.sh"
echo 'Initial reconstruction using candidate digest'
image="$first"
rebuild release "$image" "$GITHUB_SHA" 2026-01-01T00:00:00Z
if curl -q --proto '=https' --silent --max-time 10 "$url/demo-health/" >/dev/null; then
    echo 'Unexpectedly trusted synthetic TLS certificate' >&2
    exit 1
fi
expected="$(baseline)"
[[ -n "$expected" ]]
login "$workspace/old.cookies"
mutate
echo 'Nightly reconstruction using the recorded digest'
rebuild nightly
verify_clean
login "$workspace/old.cookies"
mutate
echo 'Reconstruction using a second release digest'
image="$second"
rebuild release "$image" "$GITHUB_SHA" 2026-01-02T00:00:00Z
verify_clean
login "$workspace/new.cookies"
[[ "$(sudo cat "$root/deployed-release")" == "$second $GITHUB_SHA 2026-01-02T00:00:00Z" ]]
sudo test ! -e "$root/rebuild-pending"
echo 'End-to-end demo reconstruction passed: real image, migrations, fixtures, login, reset, media, sessions, HTTPS and witness volume.'
