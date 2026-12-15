"""Create and verify the exact versioned release asset set."""
import argparse
import re

from scripts.ci.ci_paths import checkout_version, ordinary_directory, runner_temp
from scripts.ci.oci_candidate import sha256
from scripts.ci.reports import load, sanitize_trivy, validate_sbom


def asset_names(version):
    """Return the public asset names, excluding the checksum file."""
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version):
        raise ValueError("Invalid release version")
    prefix = f"oxomium-{version}"
    return (f"{prefix}.tar.gz", f"{prefix}.sbom.cdx.json",
            f"{prefix}-docker.sbom.cdx.json", f"{prefix}-trivy.json")


def asset_checksums(directory, version, verify=False):
    """Require the exact asset set, valid reports and matching checksums."""
    directory = ordinary_directory(directory)
    names = asset_names(version)
    expected = set(names) | ({"SHA256SUMS"} if verify else set())
    if {path.name for path in directory.iterdir()} != expected:
        raise ValueError("Unexpected or missing release assets")
    for name in expected:
        path = directory / name
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"Invalid release asset: {name}")
    validate_sbom(load(directory / names[1]))
    validate_sbom(load(directory / names[2]))
    report = load(directory / names[3])
    sanitized, blocked = sanitize_trivy(report)
    if blocked or sanitized != report:
        raise ValueError("Unsafe or invalid Trivy release report")
    checksums = "".join(f"{sha256(directory / name)}  {name}\n" for name in names)
    checksum_path = directory / "SHA256SUMS"
    if verify:
        if checksum_path.read_text(encoding="utf-8") != checksums:
            raise ValueError("Release asset checksums do not match")
    else:
        with checksum_path.open("x", encoding="utf-8") as output:
            output.write(checksums)
    return sha256(checksum_path)


def main():
    """Generate or verify the release checksums."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("generate", "verify"))
    args = parser.parse_args()
    print(asset_checksums(runner_temp() / "release-assets", checkout_version(),
                          args.command == "verify"))


if __name__ == "__main__":
    main()
