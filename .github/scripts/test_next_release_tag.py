"""Regression tests for automatic release version selection (no network access)."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from next_release_tag import next_tag


SCRIPT = Path(__file__).with_name("next_release_tag.py")


def refs(*tags):
    return "\n".join(f"{tag}\tcommit\tfixture" for tag in tags)


class VersionTests(unittest.TestCase):
    def test_bumps_and_resets(self):
        for bump, expected in (("patch", "v1.2.4"), ("minor", "v1.3.0"), ("major", "v2.0.0")):
            with self.subTest(bump=bump):
                self.assertEqual(next_tag(refs("v1.2.3"), bump), expected)

    def test_numeric_order_and_ignore_other_formats(self):
        tags = refs("v1.9.99", "v1.10.9", "v1.10.10", "v99.0.0-rc.1", "v100.0.0+build", "v01.0.0", "v2.0", "v1x20x30")
        self.assertEqual(next_tag(tags, "patch"), "v1.10.11")

    def test_no_stable_tags(self):
        for bump, expected in (("patch", "v0.0.1"), ("minor", "v0.1.0"), ("major", "v1.0.0")):
            with self.subTest(bump=bump):
                self.assertEqual(next_tag(refs("v1.0.0-rc.1"), bump), expected)

    def test_retry_reuses_own_tag_even_after_other_releases(self):
        tags = refs("v2.0.0") + "\nv1.2.4\ttag\tretri-release-run:123"
        self.assertEqual(next_tag(tags, "patch", "123"), "v1.2.4")

    def test_new_run_increments_instead_of_reusing_previous_run_tag(self):
        self.assertEqual(next_tag("v1.2.4\ttag\tretri-release-run:123", "minor", "124"), "v1.3.0")

    def test_lightweight_tag_commit_message_is_not_a_retry_marker(self):
        self.assertEqual(next_tag("v1.2.4\tcommit\tretri-release-run:123", "patch", "123"), "v1.2.5")

    def test_ambiguous_retry_fails(self):
        tags = "v1.2.4\ttag\tretri-release-run:123\nv1.2.5\ttag\tretri-release-run:123"
        with self.assertRaisesRegex(ValueError, "Multiple release tags"):
            next_tag(tags, "patch", "123")


class CLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cwd = Path(self.temp.name)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), *args], cwd=self.cwd, capture_output=True, text=True, timeout=10)

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.cwd, check=True, capture_output=True, text=True, timeout=10,
        ).stdout

    def test_help_succeeds_without_git_or_side_effects(self):
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                result = self.cli(flag)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout)
                self.assertIn("Requires Python 3 and Git", " ".join(result.stdout.split()))
                self.assertEqual(list(self.cwd.iterdir()), [])

    def test_invalid_or_missing_arguments(self):
        for args in ((), ("development",), ("patch", "--run-id", "abc"), ("patch", "--run-id", "0"), ("$(touch injected)",)):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("error:", result.stderr)
                self.assertEqual(list(self.cwd.iterdir()), [])

    def test_non_repository_fails(self):
        result = self.cli("patch")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Cannot select release tag", result.stderr)

    def test_actual_git_tags_and_retry_without_writes(self):
        self.git("init", "--quiet")
        self.git("commit", "--quiet", "--allow-empty", "-m", "fixture")
        self.git("tag", "v1.9.9")
        self.git("tag", "v1.10.0")
        self.git("tag", "v99.0.0-rc.1")
        before = self.git("show-ref", "--tags")
        result = self.cli("minor", "--run-id", "123")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "v1.11.0")
        self.assertEqual(self.git("show-ref", "--tags"), before)
        self.git("tag", "-a", "v1.11.0", "-m", "retri-release-run:123")
        self.git("tag", "v2.0.0")
        before = self.git("show-ref", "--tags")
        result = self.cli("minor", "--run-id", "123")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "v1.11.0")
        self.assertEqual(self.git("show-ref", "--tags"), before)


if __name__ == "__main__":
    unittest.main()
