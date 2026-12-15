"""Validate and sanitize scan and SBOM reports before publication."""
import argparse
import json
from pathlib import Path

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
    return json.loads(Path(path).read_text(encoding="utf-8"))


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
    """Check or sanitize a report; blocking scans exit nonzero."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("trivy", "trivy-format", "sbom"))
    parser.add_argument("input")
    parser.add_argument("output", nargs="?")
    args = parser.parse_args()
    data = load(args.input)
    if args.kind == "sbom":
        validate_sbom(data)
    else:
        sanitized, blocked = sanitize_trivy(data)
        if args.output:
            Path(args.output).write_text(json.dumps(sanitized, indent=2) + "\n", encoding="utf-8")
        print(f"Trivy blocking findings: {blocked}")
        if args.kind == "trivy":
            require(blocked == 0, "Blocking vulnerability or secret findings")


if __name__ == "__main__":
    main()
