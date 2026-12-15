"""Validate and sanitize scan and SBOM reports before publication."""
import argparse
import json
from scripts.ci.ci_paths import checkout_version, ordinary_directory, ordinary_file, runner_temp

SEVERITIES = {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
VULNERABILITY_FIELDS = {
    "VulnerabilityID", "PkgName", "InstalledVersion", "FixedVersion", "Severity",
    "Title", "Description", "PrimaryURL", "References", "Status", "DataSource",
    "CVSS", "CweIDs", "PublishedDate", "LastModifiedDate",
}


def require(condition, message):
    """Reject malformed reports."""
    if not condition:
        raise ValueError(message)


def load(path):
    """Load a JSON report."""
    return json.loads(ordinary_file(path).read_text(encoding="utf-8"))


def sanitize_trivy(data):
    """Retain vulnerability evidence without environment or raw secret matches."""
    require(isinstance(data, dict) and data.get("SchemaVersion") == 2,
            "Invalid Trivy report schema")
    require(isinstance(data.get("Results"), list) and data["Results"],
            "Trivy report contains no results")
    results = []
    blocked = 0
    for result in data["Results"]:
        require(isinstance(result, dict) and isinstance(result.get("Target"), str)
                and result["Target"] and isinstance(result.get("Class"), str),
                "Malformed Trivy result")
        item = {key: result[key] for key in ("Target", "Class", "Type") if key in result}
        vulnerabilities = result.get("Vulnerabilities")
        require(vulnerabilities is None or isinstance(vulnerabilities, list),
                "Malformed Trivy vulnerability list")
        item["Vulnerabilities"] = []
        for vuln in vulnerabilities or []:
            require(isinstance(vuln, dict) and vuln.get("Severity") in SEVERITIES
                    and isinstance(vuln.get("VulnerabilityID"), str) and vuln["VulnerabilityID"]
                    and isinstance(vuln.get("PkgName"), str) and vuln["PkgName"],
                    "Malformed Trivy vulnerability")
            item["Vulnerabilities"].append({key: value for key, value in vuln.items()
                                            if key in VULNERABILITY_FIELDS})
            blocked += int(vuln["Severity"] in {"HIGH", "CRITICAL"})
        secrets = result.get("Secrets")
        require(secrets is None or isinstance(secrets, list), "Malformed secret findings")
        # Never publish secret matches. Fail if any are detected.
        blocked += len(secrets or [])
        results.append(item)
    return {"SchemaVersion": 2, "ArtifactType": data.get("ArtifactType", ""),
            "Results": results}, blocked


def validate_sbom(data):
    """Require a CycloneDX JSON BOM with version and components."""
    require(isinstance(data, dict) and data.get("bomFormat") == "CycloneDX"
            and isinstance(data.get("specVersion"), str)
            and isinstance(data.get("version"), int)
            and isinstance(data.get("components"), list) and data["components"]
            and all(isinstance(item, dict) and isinstance(item.get("name"), str)
                    and item["name"] and isinstance(item.get("type"), str)
                    for item in data["components"]), "Invalid or empty CycloneDX SBOM")


def main():
    """Check only the fixed reports produced by the workflow."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("trivy", "trivy-format", "image-sbom",
                                         "source-sbom", "pr-image-sbom"))
    args = parser.parse_args()
    root = runner_temp()
    if args.kind == "image-sbom":
        directory = ordinary_directory(root / "generated")
        validate_sbom(load(directory / f"oxomium-{checkout_version()}-docker.sbom.cdx.json"))
    elif args.kind == "source-sbom":
        directory = ordinary_directory(root / "generated")
        validate_sbom(load(directory / f"oxomium-{checkout_version()}.sbom.cdx.json"))
    elif args.kind == "pr-image-sbom":
        validate_sbom(load(root / "pr-image.sbom.cdx.json"))
    else:
        sanitized, blocked = sanitize_trivy(load(root / "trivy-raw.json"))
        if args.kind == "trivy":
            with (root / "trivy-report.json").open("x", encoding="utf-8") as output:
                output.write(json.dumps(sanitized, indent=2) + "\n")
        print(f"Trivy blocking findings: {blocked}")
        if args.kind == "trivy":
            require(blocked == 0, "Blocking vulnerability or secret findings")


if __name__ == "__main__":
    main()
