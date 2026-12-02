"""Resolve a previous stable tag without hiding authentication or network errors."""

import json
import os
import re
import subprocess

_VERSION = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")


def main():
    candidate = os.environ["CANDIDATE_VERSION"]
    match = _VERSION.fullmatch("v" + candidate)
    if not match:
        raise ValueError("Candidate version must be a three-part stable version.")
    current = tuple(map(int, match.groups()))
    response = subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", f"repos/{os.environ['GITHUB_REPOSITORY']}/releases"],
        text=True,
    )
    releases = json.loads(response)
    versions = []
    for release in (item for page in releases for item in page):
        if release["draft"] or release["prerelease"]:
            continue
        found = _VERSION.fullmatch(release["tag_name"])
        if found:
            versions.append((tuple(map(int, found.groups())), release["tag_name"]))
    build_only = os.environ.get("BUILD_ONLY", "").lower() == "true"
    if versions:
        latest = max(versions)[0]
        if current < latest or (current == latest and not build_only):
            raise ValueError("Candidate version must be newer than the latest stable release.")
    prior = [release for release in versions if release[0] < current]
    print(max(prior)[1] if prior else "")


if __name__ == "__main__":
    main()
