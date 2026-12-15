"""Read the public Docker Hub manifest digest; distinguish absence from failure."""
import argparse
import hashlib
import json
import re
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ACCEPT = ", ".join((
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
))


def remote_digest(repository, tag):
    """Return the raw manifest SHA-256 or None for a confirmed unknown manifest."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9._/-]*", repository):
        raise ValueError("Invalid registry repository")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
        raise ValueError("Invalid registry tag")
    query = urlencode({"service": "registry.docker.io", "scope": f"repository:{repository}:pull"})
    with urlopen(f"https://auth.docker.io/token?{query}", timeout=20) as response:
        token = json.load(response)["token"]
    request = Request(f"https://registry-1.docker.io/v2/{repository}/manifests/{quote(tag, safe='')}",
                      headers={"Authorization": f"Bearer {token}", "Accept": ACCEPT})
    try:
        with urlopen(request, timeout=30) as response:
            digest = "sha256:" + hashlib.sha256(response.read()).hexdigest()
            if response.headers.get("Docker-Content-Digest") != digest:
                raise ValueError("Registry digest header mismatch")
            return digest
    except HTTPError as exc:
        if exc.code == 404:
            errors = json.load(exc).get("errors", [])
            if errors and all(error.get("code") == "MANIFEST_UNKNOWN" for error in errors):
                return None
        raise


def main():
    """Print an exact digest or the literal absent marker."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository")
    parser.add_argument("tag")
    args = parser.parse_args()
    print(remote_digest(args.repository, args.tag) or "absent")


if __name__ == "__main__":
    main()
