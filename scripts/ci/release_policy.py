"""Small fail-closed checks for an official main release."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import json

from scripts.ci.registry_manifest import remote_digest

IMAGE = "docker.io/pepun/oxomium"
REPOSITORY = "pepun/oxomium"
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


def require(condition, message):
    """Stop instead of guessing at publication state."""
    if not condition:
        raise ValueError(message)


def gh_json(endpoint, *options):
    """Read GitHub metadata; API errors are not interpreted as absence."""
    data = subprocess.check_output(["gh", "api", *options, endpoint])
    return json.loads(data)


def repo():
    """Repository selected by the trusted workflow context."""
    return os.environ["GITHUB_REPOSITORY"]


def selected_version():
    """Validate the exact selected main revision and version."""
    require(os.environ["GITHUB_REF"] == "refs/heads/main", "Official release requires main")
    sha = os.environ["GITHUB_SHA"]
    require(re.fullmatch(r"[a-f0-9]{40}", sha), "Invalid release SHA")
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == sha,
            "Checkout SHA differs from selected SHA")
    version = Path("VERSION").read_text(encoding="utf-8").rstrip("\n")
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version),
            "Invalid release version")
    subprocess.run(["bash", "scripts/validate_release_tag.sh", "v" + version], check=True)
    return version


def require_fresh_main():
    """Never allow a retry to publish or deploy an older main commit."""
    selected_version()
    ref = gh_json(f"repos/{repo()}/git/ref/heads/main")
    require(ref["object"]["sha"] == os.environ["GITHUB_SHA"],
            "Selected main commit is no longer the branch head; manual recovery required")


def tag_object(tag):
    """Find an exact Git tag without treating transport errors as absence."""
    refs = gh_json(f"repos/{repo()}/git/matching-refs/tags/{tag}")
    require(isinstance(refs, list), "Invalid Git refs response")
    matches = [ref for ref in refs if ref["ref"] == f"refs/tags/{tag}"]
    require(len(matches) <= 1, "Conflicting Git tag metadata")
    return matches[0]["object"] if matches else None


def tag_commit(tag):
    """Resolve an annotated or lightweight tag to its actual commit."""
    obj = tag_object(tag)
    for _ in range(5):
        if not obj:
            return None
        if obj["type"] == "commit":
            return obj["sha"]
        require(obj["type"] == "tag", "Tag does not resolve to a commit")
        obj = gh_json(f"repos/{repo()}/git/tags/{obj['sha']}")["object"]
    raise ValueError("Unexpected nested tag depth")


def select_release(releases, tag):
    """Require at most one release for the version."""
    matches = [release for release in releases if release["tag_name"] == tag]
    require(len(matches) <= 1, "Conflicting GitHub release metadata")
    return matches[0] if matches else None


def release_for(tag):
    """Read all available release metadata, including visible drafts."""
    pages = gh_json(f"repos/{repo()}/releases?per_page=100", "--paginate", "--slurp")
    require(isinstance(pages, list) and all(isinstance(page, list) for page in pages),
            "Invalid releases response")
    return select_release([release for page in pages for release in page], tag)


def candidate_lines(sha, digest, run_id, checksum):
    """Exact markers bind a recoverable draft to one run and candidate."""
    return (f"Source commit: {sha}", f"OCI image: {IMAGE}@{digest}",
            f"Release run: {run_id}", f"Release checksums: sha256:{checksum}")


def require_candidate(release, tag, digest, checksum):
    """A draft or already-published recovery must belong to this candidate."""
    markers = candidate_lines(os.environ["GITHUB_SHA"], digest,
                              os.environ["GITHUB_RUN_ID"], checksum)
    require(release["tag_name"] == tag
            and release["target_commitish"] == os.environ["GITHUB_SHA"]
            and release["prerelease"] == ("-" in tag)
            and all(line in (release.get("body") or "").splitlines() for line in markers),
            "Release belongs to another or unverified candidate; manual recovery required")


def check_version():
    """Determine publication eligibility; normal existing versions still validate."""
    version = selected_version()
    tag = "v" + version
    obj = tag_object(tag)
    release = release_for(tag)
    if obj:
        require(not release or not release["draft"], "Existing tag has a conflicting draft")
        publish = False
        reason = "Existing Git tag; validate main without packaging or publication"
    else:
        require(not release, "Existing release/draft without a tag; retry the original run or recover manually")
        require_fresh_main()
        require(remote_digest(REPOSITORY, version) is None,
                "Registry version already exists without Git tag; retry original candidate or recover manually")
        publish = True
        reason = "New release candidate"
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"version={version}\ntag={tag}\npublish={str(publish).lower()}\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(f"### Check Release Version\nVersion: {version}\n\nSHA: {os.environ['GITHUB_SHA']}\n\n{reason}\n")


def ordered_tags(version, generated):
    """Verify metadata-action tags and put the immutable version first."""
    if "-" in version:
        expected = [version]
    else:
        major, minor, _ = version.split(".")
        expected = [version, f"{major}.{minor}", major, "latest"]
    actual = generated.splitlines()
    require(len(actual) == len(expected) and set(actual) == {f"{IMAGE}:{tag}" for tag in expected},
            "Unexpected Docker release tags")
    return expected


def before_push(version, digest, checksum):
    """Recheck freshness, tag state and any visible draft before Docker mutation."""
    require(selected_version() == version and DIGEST.fullmatch(digest)
            and re.fullmatch(r"[a-f0-9]{64}", checksum), "Invalid publication identity")
    require_fresh_main()
    tag = "v" + version
    require(tag_object(tag) is None, "Git tag already exists; no registry mutation allowed")
    release = release_for(tag)
    if release:
        require(release["draft"], "Release already published")
        require_candidate(release, tag, digest, checksum)
    existing = remote_digest(REPOSITORY, version)
    require(existing is None or existing == digest,
            "Immutable Docker version has a conflicting digest; manual recovery required")
    return existing


def main():
    """Run a small publication preflight or tag validation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check-version", "fresh", "before-push", "tags"))
    parser.add_argument("--version")
    parser.add_argument("--digest")
    parser.add_argument("--checksum")
    args = parser.parse_args()
    if args.command == "check-version":
        check_version()
    elif args.command == "fresh":
        require_fresh_main()
    elif args.command == "before-push":
        print(before_push(args.version, args.digest, args.checksum) or "absent")
    else:
        print("\n".join(ordered_tags(args.version, os.environ["DOCKER_TAGS"])))


if __name__ == "__main__":
    main()
