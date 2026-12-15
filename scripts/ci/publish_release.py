"""Create or resume a matching GitHub draft, then verify and publish its assets."""
import os
from pathlib import Path
import re
import subprocess

from scripts.ci.oci_candidate import sha256
from scripts.ci.release_assets import asset_checksums, asset_names
from scripts.ci.release_policy import (DIGEST, REPOSITORY, candidate_lines, release_for,
                                       require, require_candidate, require_fresh_main,
                                       selected_version, tag_commit, tag_object)
from scripts.ci.registry_manifest import remote_digest


def gh(*arguments):
    """Execute a GitHub Release command without shell interpolation."""
    subprocess.run(["gh", "release", *arguments], check=True)


def check_assets(release, directory, names):
    """Verify existing remote asset names and digests before any upload."""
    assets = release["assets"]
    require(isinstance(assets, list), "Invalid release assets")
    found = set()
    for asset in assets:
        name = asset["name"]
        require(name in names and name not in found, "Unexpected or duplicate release asset")
        require(asset.get("state") == "uploaded"
                and asset.get("digest") == "sha256:" + sha256(directory / name),
                f"Remote asset is incomplete or differs: {name}; manual recovery required")
        found.add(name)
    return found


def main():
    """Only publish the draft containing the exact verified original assets."""
    version = selected_version()
    tag = "v" + version
    digest = os.environ["OCI_DIGEST"]
    checksum = os.environ["ASSET_CHECKSUM"]
    directory = Path(os.environ["RUNNER_TEMP"]) / "release-assets"
    require(DIGEST.fullmatch(digest), "Invalid OCI digest")
    require(asset_checksums(directory, version, verify=True) == checksum,
            "Asset identity differs from verified checksum job")
    names = set(asset_names(version)) | {"SHA256SUMS"}
    require_fresh_main()
    require(remote_digest(REPOSITORY, version) == digest, "Official Docker image digest mismatch")

    release = release_for(tag)
    if not release:
        require(tag_object(tag) is None, "Git tag already exists without matching release")
        notes = "\n".join(candidate_lines(os.environ["GITHUB_SHA"], digest,
                                          os.environ["GITHUB_RUN_ID"], checksum))
        args = ["create", tag, "--draft", "--target", os.environ["GITHUB_SHA"],
                "--title", tag, "--generate-notes", "--notes", notes]
        if "-" in version:
            args.append("--prerelease")
        gh(*args)
        release = release_for(tag)
    require(release is not None, "Unable to verify created draft")
    require_candidate(release, tag, digest, checksum)
    found = check_assets(release, directory, names)
    if release["draft"]:
        require(tag_object(tag) is None, "Git tag unexpectedly exists before draft publication")
        for name in sorted(names - found):
            require_fresh_main()
            gh("upload", tag, str(directory / name))
        release = release_for(tag)
        require(release is not None and release["draft"], "Draft changed unexpectedly")
        require_candidate(release, tag, digest, checksum)
        require(check_assets(release, directory, names) == names, "Incomplete release assets")
        require_fresh_main()
        require(tag_object(tag) is None, "Git tag unexpectedly exists before publish")
        require(remote_digest(REPOSITORY, version) == digest, "Registry version changed")
        gh("edit", tag, "--draft=false")
        release = release_for(tag)
    require(release is not None and not release["draft"], "Release publication not confirmed")
    require_candidate(release, tag, digest, checksum)
    require(check_assets(release, directory, names) == names, "Published release assets mismatch")
    require(tag_commit(tag) == os.environ["GITHUB_SHA"], "Published tag SHA mismatch")
    published_at = release.get("published_at")
    require(isinstance(published_at, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", published_at),
        "Publication timestamp missing")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"published_at={published_at}\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(f"### Published Release\n[{tag}](https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/tag/{tag})\n\n"
                      f"Source SHA: {os.environ['GITHUB_SHA']}\n\nOCI digest: {digest}\n")


if __name__ == "__main__":
    main()
