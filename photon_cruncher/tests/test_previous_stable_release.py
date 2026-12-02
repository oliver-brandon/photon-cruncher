"""Synthetic GitHub release inventories for stable predecessor selection."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "previous_stable_release", ROOT / "scripts" / "previous_stable_release.py"
)
previous_stable_release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(previous_stable_release)


def release(tag, *, draft=False, prerelease=False):
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease}


class PreviousStableReleaseTests(unittest.TestCase):
    def run_resolver(self, pages, candidate="2.1.0", build_only="true"):
        output = io.StringIO()
        env = {
            "CANDIDATE_VERSION": candidate,
            "GITHUB_REPOSITORY": "owner/repo",
            "BUILD_ONLY": build_only,
        }
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(
                previous_stable_release.subprocess, "check_output",
                return_value=json.dumps(pages),
            ) as gh,
            contextlib.redirect_stdout(output),
        ):
            previous_stable_release.main()
        gh.assert_called_once_with(
            ["gh", "api", "--paginate", "--slurp", "repos/owner/repo/releases"], text=True
        )
        return output.getvalue().strip()

    def test_build_only_uses_latest_strict_predecessor(self):
        pages = [
            [release("v2.1.0"), release("v2.0.9"), release("v2.2.0", draft=True)],
            [release("v2.0.10"), release("v3.0.0", prerelease=True), release("dev-v9.0.0")],
        ]
        self.assertEqual(self.run_resolver(pages), "v2.0.10")
        self.assertEqual(self.run_resolver([[release("v2.1.0")]]), "")

    def test_publishing_same_version_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "newer than the latest stable release"):
            self.run_resolver([[release("v2.1.0")]], build_only="false")

    def test_build_only_older_than_current_stable_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "newer than the latest stable release"):
            self.run_resolver([[release("v2.2.0")]])

    def test_api_failure_is_not_treated_as_empty_history(self):
        env = {"CANDIDATE_VERSION": "2.1.0", "GITHUB_REPOSITORY": "owner/repo"}
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(
                previous_stable_release.subprocess, "check_output",
                side_effect=subprocess.CalledProcessError(1, "gh"),
            ),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            previous_stable_release.main()


if __name__ == "__main__":
    unittest.main()
