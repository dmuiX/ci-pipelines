#!/usr/bin/env python3
"""Conservative GHCR retention; never infer orphan status from an empty tag list."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
from urllib.parse import quote

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
CANDIDATE = re.compile(r"candidate-[0-9]+-[0-9]+")
BUILD = re.compile(r"build-[0-9]+-[0-9]+")
SOURCE = re.compile(r"sha-[0-9a-f]{40,64}")
PACKAGE = re.compile(r"[a-z0-9][a-z0-9._/-]*")


def version_data(version):
    """Treat incomplete/unknown metadata as protected, never as a deletion target."""
    if not isinstance(version, dict):
        return None
    ident, digest = version.get("id"), version.get("name")
    if type(ident) is not int or ident <= 0 or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        return None
    metadata = version.get("metadata")
    if not isinstance(metadata, dict) or metadata.get("package_type") not in (None, "container"):
        return None
    container = metadata.get("container")
    if not isinstance(container, dict):
        return None
    tags = container.get("tags")
    if not isinstance(tags, list) or not tags or not all(isinstance(t, str) for t in tags):
        return None
    if container.get("subject") or container.get("artifactType"):
        return None
    try:
        created = dt.datetime.fromisoformat(version["created_at"].replace("Z", "+00:00"))
        if created.tzinfo is None:
            return None
    except (KeyError, AttributeError, ValueError):
        return None
    return ident, digest, tuple(sorted(set(tags))), created


def plan(versions, keep, min_age_days, keep_digests, prune_release_builds, now):
    if keep < 1 or min_age_days < 1:
        raise ValueError("keep and min-age-days must be positive integers")
    allowed = (CANDIDATE, BUILD, SOURCE) if prune_release_builds else (CANDIDATE,)
    if not any((data := version_data(v)) and "latest" in data[2] for v in versions):
        # No known published anchor, so refuse to clean up.
        return []
    managed = []
    for version in versions:
        data = version_data(version)
        if data and all(any(pattern.fullmatch(tag) for pattern in allowed) for tag in data[2]):
            managed.append(data)
    managed.sort(key=lambda v: (v[3], v[0]), reverse=True)
    cutoff = now - dt.timedelta(days=min_age_days)
    return [v for v in managed[keep:] if v[1] not in keep_digests and v[3] < cutoff]


def gh(*args):
    return json.loads(subprocess.check_output(
        ["gh", "api", "-H", "Accept: application/vnd.github+json", *args],
        text=True,
    ))


def bool_env(name):
    value = os.environ[name]
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false")
    return value == "true"


def main():
    owner = os.environ["OWNER"]
    package = os.environ["PACKAGE_NAME"].lower()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", owner):
        raise ValueError("Invalid owner")
    if not PACKAGE.fullmatch(package) or ".." in package or package.endswith("/") or "//" in package:
        raise ValueError("Invalid package name")
    keep = int(os.environ["KEEP"])
    age = int(os.environ["MIN_AGE_DAYS"])
    protected = set(os.environ["KEEP_DIGESTS"].split())
    if not all(DIGEST.fullmatch(d) for d in protected):
        raise ValueError("Invalid protected digest")
    prune = bool_env("PRUNE_RELEASE_BUILDS")
    dry = bool_env("DRY_RUN")
    owner_type = gh(f"/users/{owner}").get("type")
    if owner_type not in ("User", "Organization"):
        raise ValueError("Unknown owner type")
    namespace = "orgs" if owner_type == "Organization" else "users"
    endpoint = f"/{namespace}/{owner}/packages/container/{quote(package, safe='')}/versions"
    now = dt.datetime.now(dt.timezone.utc)

    def list_versions():
        pages = gh("--paginate", "--slurp", endpoint + "?per_page=100")
        if not isinstance(pages, list) or not all(isinstance(p, list) for p in pages):
            raise ValueError("Unexpected paginated registry response")
        return [v for page in pages for v in page]

    versions = list_versions()
    candidates = plan(versions, keep, age, protected, prune, now)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    heading = f"### GHCR retention: {owner}/{package}\n\nMode: {'preview' if dry else 'apply'}; eligible: {len(candidates)}\n"
    print(heading)
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(heading + "\n")
    for candidate in candidates:
        ident, digest, tags, _ = candidate
        print(f"{'Would delete' if dry else 'Considering'} {ident}: {digest} ({', '.join(tags)})")
        if dry:
            continue
        # Re-evaluate the live list and individual version before deletion. This
        # is deliberately conservative, not a transaction with the registry.
        live = plan(list_versions(), keep, age, protected, prune, now)
        if candidate not in live or version_data(gh(f"{endpoint}/{ident}")) != candidate:
            print(f"Version {ident} changed or became protected; keeping it")
            continue
        subprocess.run(["gh", "api", "--method", "DELETE", f"{endpoint}/{ident}"], check=True)
        print(f"Deleted version {ident}")


if __name__ == "__main__":
    main()
