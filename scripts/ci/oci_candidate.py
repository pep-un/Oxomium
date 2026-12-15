"""Pack, verify and import one immutable single-platform OCI candidate."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

from scripts.ci.ci_paths import checkout_version, ordinary_directory, ordinary_file, runner_temp

MANIFEST = "application/vnd.oci.image.manifest.v1+json"
CONFIG = "application/vnd.oci.image.config.v1+json"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
MEMBER = re.compile(r"(oci-layout|index\.json|blobs/sha256/[0-9a-f]{64})")


def require(condition, message):
    """Fail closed with a diagnostic."""
    if not condition:
        raise ValueError(message)


def sha256(path):
    """Return a streaming SHA-256 checksum, without a prefix."""
    with ordinary_file(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    """Read JSON from an ordinary file."""
    return json.loads(ordinary_file(path).read_text(encoding="utf-8"))


def blob(layout, descriptor):
    """Verify an OCI descriptor's size and raw bytes."""
    digest = descriptor["digest"]
    require(isinstance(digest, str) and DIGEST.fullmatch(digest), "Invalid blob digest")
    path = layout / "blobs" / "sha256" / digest.split(":")[1]
    require(path.is_file() and not path.is_symlink(), "Missing or invalid blob")
    require(type(descriptor["size"]) is int and path.stat().st_size == descriptor["size"],
            "OCI blob size mismatch")
    require("sha256:" + sha256(path) == digest, "OCI blob digest mismatch")
    return path


def verify_layout(layout):
    """Verify index, manifest, config and every referenced layer."""
    layout = ordinary_directory(layout)
    ordinary_directory(layout / "blobs")
    ordinary_directory(layout / "blobs" / "sha256")
    require(read_json(layout / "oci-layout") == {"imageLayoutVersion": "1.0.0"},
            "Invalid OCI layout")
    index = read_json(layout / "index.json")
    require(index.get("schemaVersion") == 2 and isinstance(index.get("manifests"), list)
            and len(index["manifests"]) == 1, "Expected a single OCI manifest")
    descriptor = index["manifests"][0]
    require(descriptor.get("mediaType") == MANIFEST, "Unexpected OCI descriptor type")
    manifest = read_json(blob(layout, descriptor))
    require(manifest.get("schemaVersion") == 2 and manifest.get("mediaType") == MANIFEST,
            "Unexpected manifest media type")
    config_desc = manifest["config"]
    require(config_desc.get("mediaType") == CONFIG, "Unexpected config media type")
    config = read_json(blob(layout, config_desc))
    layers = manifest.get("layers")
    require(isinstance(layers, list) and layers, "Missing OCI layers")
    for layer in layers:
        require(isinstance(layer.get("mediaType"), str)
                and layer["mediaType"].startswith("application/vnd.oci.image.layer."),
                "Unexpected OCI layer media type")
        blob(layout, layer)
    rootfs = config["rootfs"]
    diff_ids = rootfs["diff_ids"]
    require(rootfs.get("type") == "layers" and len(diff_ids) == len(layers)
            and all(isinstance(item, str) and DIGEST.fullmatch(item) for item in diff_ids),
            "Invalid OCI root filesystem")
    return descriptor["digest"], config_desc["digest"], diff_ids


def identity(version, attempt):
    """Return identity bound to GitHub's exact checked-out commit and run."""
    return {"schema_version": 1, "repository": os.environ["GITHUB_REPOSITORY"],
            "git_sha": os.environ["GITHUB_SHA"], "version": version,
            "run_id": os.environ["GITHUB_RUN_ID"], "run_attempt": attempt}


def pack(layout, destination, version):
    """Verify and archive only the expected regular OCI files."""
    layout, destination = ordinary_directory(layout), Path(destination)
    digest, _, _ = verify_layout(layout)
    destination.mkdir(exist_ok=False)
    archive = destination / "oci.tar"
    with tarfile.open(archive, "w") as tar:
        paths = [layout / "index.json", layout / "oci-layout",
                 *sorted((layout / "blobs" / "sha256").iterdir())]
        for path in paths:
            name = path.relative_to(layout).as_posix()
            require(MEMBER.fullmatch(name) and path.is_file() and not path.is_symlink(),
                    "Unexpected OCI archive member")
            tar.add(path, arcname=name, recursive=False)
    checksum = sha256(archive)
    metadata = identity(version, os.environ["GITHUB_RUN_ATTEMPT"])
    metadata.update(manifest_digest=digest, archive_sha256=checksum)
    (destination / "candidate.json").write_text(json.dumps(metadata, sort_keys=True) + "\n",
                                                encoding="utf-8")
    return metadata


def unpack(candidate, destination, version, attempt, digest, checksum):
    """Verify the producer outputs, transfer checksum and all OCI blobs."""
    candidate, destination = ordinary_directory(candidate), Path(destination)
    require({path.name for path in candidate.iterdir()} == {"candidate.json", "oci.tar"},
            "Unexpected or missing OCI candidate files")
    require(DIGEST.fullmatch(digest) and re.fullmatch(r"[a-f0-9]{64}", checksum),
            "Invalid expected digest or checksum")
    require(re.fullmatch(r"[1-9][0-9]*", attempt), "Invalid producer attempt")
    metadata = identity(version, attempt)
    metadata.update(manifest_digest=digest, archive_sha256=checksum)
    require(read_json(candidate / "candidate.json") == metadata, "Candidate identity mismatch")
    archive = candidate / "oci.tar"
    require(archive.is_file() and not archive.is_symlink() and sha256(archive) == checksum,
            "OCI transfer checksum mismatch")
    destination.mkdir(exist_ok=False)
    seen = set()
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            require(member.isfile() and MEMBER.fullmatch(member.name)
                    and member.name not in seen, "Unexpected or duplicate archive member")
            seen.add(member.name)
            path = destination / member.name
            path.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, path.open("xb") as target:
                shutil.copyfileobj(source, target)
    actual, _, _ = verify_layout(destination)
    require(actual == digest, "OCI manifest digest mismatch")


def verify_saved_config(archive, expected_config):
    """Check the config actually exported by Docker, regardless of image ID type."""
    with tarfile.open(archive, "r:*") as tar:
        manifest = json.load(tar.extractfile("manifest.json"))
        require(isinstance(manifest, list) and len(manifest) == 1, "Unexpected Docker archive manifest")
        config_name = manifest[0]["Config"]
        require(isinstance(config_name, str) and re.fullmatch(
            r"(?:blobs/sha256/)?[a-f0-9]{64}(?:\.json)?", config_name),
            "Unexpected Docker config path")
        actual_config = json.load(tar.extractfile(config_name))
    if actual_config != expected_config:
        differing = sorted(key for key in set(actual_config) | set(expected_config)
                           if actual_config.get(key) != expected_config.get(key))
        raise ValueError(f"Imported image config differs in fields: {', '.join(differing)}")


def verify_runtime(layout):
    """Prove config content and layer identities, without equating Docker ID and OCI digest."""
    layout = Path(layout)
    _, config_digest, diff_ids = verify_layout(layout)
    expected_config = read_json(layout / "blobs" / "sha256" / config_digest.split(":")[1])
    images = json.loads(subprocess.check_output(["docker", "image", "inspect", "oxomium:validated"]))
    require(len(images) == 1, "Unexpected Docker image")
    image_id = images[0]["Id"]
    require(isinstance(image_id, str) and DIGEST.fullmatch(image_id), "Invalid Docker image ID")
    require(images[0]["RootFS"]["Layers"] == diff_ids, "Imported Docker layer mismatch")
    # Docker Engine may use a manifest ID rather than the config digest.
    # A local runtime export is used for verification only, never for publication.
    if image_id != config_digest:
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "runtime.tar"
            subprocess.run(["docker", "image", "save", "--output", str(archive), "oxomium:validated"], check=True)
            verify_saved_config(archive, expected_config)
    return image_id


def main():
    """Use only the workflow's fixed locations and runtime image."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pack")
    unpack_args = commands.add_parser("unpack")
    for field in ("attempt", "digest", "checksum"):
        unpack_args.add_argument(field)
    commands.add_parser("runtime")
    commands.add_parser("verify")
    args = parser.parse_args()
    root = runner_temp()
    if args.command == "pack":
        destination = root / "oci-candidate"
        data = pack(root / "oxomium-oci", destination, checkout_version())
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            for field in ("manifest_digest", "archive_sha256", "run_attempt", "version"):
                output.write(f"{field}={data[field]}\n")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            size = (destination / "oci.tar").stat().st_size
            summary.write(f"### OCI candidate\nSHA: {data['git_sha']}\n\n"
                          f"Digest: {data['manifest_digest']}\n\nArchive: {size} bytes\n")
    elif args.command == "unpack":
        unpack(root / "downloaded-oci", root / "validated-oci", checkout_version(),
               args.attempt, args.digest, args.checksum)
    elif args.command == "runtime":
        print(verify_runtime(root / "validated-oci"))
    else:
        print(verify_layout(root / "validated-oci")[0])


if __name__ == "__main__":
    main()
