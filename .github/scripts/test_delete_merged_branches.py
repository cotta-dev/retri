"""Run the branch cleanup workflow against a mock gh; never contact GitHub."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / "workflows/delete-merged-branches.yml"
SCRIPT = textwrap.dedent(WORKFLOW.read_text().split("        run: |\n", 1)[1])
REPO = "repos/cotta-dev/retri"
BRANCH = "fix/example"
ENCODED = "fix%2Fexample"
SHA = "a" * 40
CURRENT = {"name": BRANCH, "protected": False, "commit": {"sha": SHA}}
LOOKUP = f"{REPO}/branches/{ENCODED}"
DELETE = f"{REPO}/git/refs/heads/{ENCODED}"
MATCHING = f"{REPO}/git/matching-refs/heads/{ENCODED}"

MOCK_GH = '''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

path = Path(os.environ["MOCK_RESPONSES"])
responses = json.loads(path.read_text())
args = sys.argv[1:]
method = args[args.index("--method") + 1] if "--method" in args else "GET"
endpoint = next(arg for arg in args if arg.startswith("repos/"))
expected = responses.pop(0)
assert [method, endpoint] == expected[:2], (method, endpoint, expected)
path.write_text(json.dumps(responses))
if expected[3]:
    print(expected[2], file=sys.stderr)
else:
    print(expected[2])
sys.exit(expected[3])
'''


def reply(endpoint, data, method="GET", error=False):
    output = data if isinstance(data, str) else json.dumps(data)
    return [method, endpoint, output, int(error)]


def missing():
    return reply(LOOKUP, "gh: Branch not found (HTTP 404)", error=True)


def delete_error(message="gh: Reference does not exist (HTTP 422)"):
    return reply(DELETE, message, method="DELETE", error=True)


class CleanupTests(unittest.TestCase):
    def run_workflow(self, responses, branches=None, open_prs=None, prs=None):
        if branches is None:
            branches = [CURRENT]
        if prs is None:
            prs = [{
                "merged_at": "2026-12-11T00:00:00Z",
                "base": {"ref": "main"},
                "head": {"repo": {"full_name": "cotta-dev/retri"}, "ref": BRANCH, "sha": SHA},
            }]
        initial = [
            reply(REPO, "main"),
            reply(f"{REPO}/branches?per_page=100", [branches]),
            reply(f"{REPO}/pulls?state=open&per_page=100", [open_prs or []]),
            reply(f"{REPO}/pulls?state=closed&per_page=100", [prs]),
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mock = root / "gh"
            mock.write_text(MOCK_GH)
            mock.chmod(0o700)
            state = root / "responses.json"
            state.write_text(json.dumps(initial + responses))
            summary = root / "summary"
            env = os.environ | {
                "PATH": f"{root}:" + os.environ["PATH"],
                "MOCK_RESPONSES": str(state), "GITHUB_STEP_SUMMARY": str(summary),
                "GH_REPO": "cotta-dev/retri", "GH_TOKEN": "",
            }
            result = subprocess.run(
                ["bash", "-c", SCRIPT], cwd=root, env=env,
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(json.loads(state.read_text()), [], result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return result, summary.read_text() if summary.exists() else ""

    def test_successful_deletion(self):
        result, summary = self.run_workflow([
            reply(LOOKUP, CURRENT), reply(DELETE, "", method="DELETE"),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Deleted merged branch: {BRANCH}", summary)

    def test_deleted_before_final_lookup(self):
        result, summary = self.run_workflow([missing(), reply(MATCHING, [])])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Skipped already deleted branch: {BRANCH}", summary)

    def test_deleted_between_lookup_and_delete(self):
        result, summary = self.run_workflow([
            reply(LOOKUP, CURRENT), delete_error(), reply(MATCHING, []),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Skipped already deleted branch: {BRANCH}", summary)

    def test_other_refs_with_same_prefix_do_not_count_as_the_branch(self):
        result, _ = self.run_workflow([
            missing(), reply(MATCHING, [{"ref": f"refs/heads/{BRANCH}-other"}]),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_still_existing_branch_keeps_delete_failure(self):
        result, summary = self.run_workflow([
            reply(LOOKUP, CURRENT), delete_error("gh: Forbidden (HTTP 403)"),
            reply(MATCHING, [{"ref": f"refs/heads/{BRANCH}"}]),
        ])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(summary, "")

    def test_lookup_failure_with_existing_ref_fails(self):
        result, _ = self.run_workflow([
            reply(LOOKUP, "gh: Server error (HTTP 500)", error=True),
            reply(MATCHING, [{"ref": f"refs/heads/{BRANCH}"}]),
        ])
        self.assertNotEqual(result.returncode, 0)

    def test_confirmation_api_failure_is_not_treated_as_absent(self):
        for error in ("gh: Unauthorized (HTTP 401)", "gh: Rate limited (HTTP 403)", "network failure"):
            with self.subTest(error=error):
                result, summary = self.run_workflow([
                    missing(), reply(MATCHING, error, error=True),
                ])
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(summary, "")

    def test_invalid_confirmation_response_fails(self):
        for data in ({}, "not JSON"):
            with self.subTest(data=data):
                result, summary = self.run_workflow([missing(), reply(MATCHING, data)])
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(summary, "")

    def test_missing_branch_does_not_stop_remaining_candidates(self):
        second = CURRENT | {"name": "fix/next"}
        prs = [{
            "merged_at": "2026-12-11T00:00:00Z", "base": {"ref": "main"},
            "head": {"repo": {"full_name": "cotta-dev/retri"}, "ref": name, "sha": SHA},
        } for name in (BRANCH, "fix/next")]
        result, summary = self.run_workflow([
            missing(), reply(MATCHING, []),
            reply(f"{REPO}/branches/fix%2Fnext", second),
            reply(f"{REPO}/git/refs/heads/fix%2Fnext", "", method="DELETE"),
        ], branches=[CURRENT, second], prs=prs)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Skipped already deleted branch: {BRANCH}", summary)
        self.assertIn("Deleted merged branch: fix/next", summary)

    def test_changed_or_protected_branch_is_not_deleted(self):
        for current in (CURRENT | {"protected": True}, CURRENT | {"commit": {"sha": "b" * 40}}):
            with self.subTest(current=current):
                result, summary = self.run_workflow([reply(LOOKUP, current)])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(summary, "")

    def test_already_absent_from_initial_list(self):
        result, summary = self.run_workflow([], branches=[])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(summary, "")

    def test_branch_used_by_open_pr_is_not_deleted(self):
        open_prs = [{"head": {"repo": {"full_name": "cotta-dev/retri"}, "ref": BRANCH}}]
        result, summary = self.run_workflow([], open_prs=open_prs)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(summary, "")


if __name__ == "__main__":
    unittest.main()
