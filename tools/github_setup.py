"""One-time GitHub settings for the dev/main flow (CONTRIBUTING.md#release).

Usage: python -I tools/github_setup.py [--repo OWNER/NAME] [--dry-run]

Run it once after the first push of main and dev; again whenever this file
changes (it sets every value, so a second run changes nothing). Needs gh with
admin rights on the repository; --repo defaults to the repository of the
current folder. --dry-run prints the API calls instead.

  - main is the default branch (visitors see the released state).
  - Pull requests are merged only as merge commits: squash or rebase would put
    other commits on main than on dev, and the next merge would conflict. The
    merge commit takes the pull request's title ("Leeward <version>").
  - Branches stay after merging (dev must).
  - main: changes only through pull requests whose check ci-ok passed (the CI
    workflow, release check included); no force pushes, no deletion. The owner
    can still push past it in an emergency.
  - dev: no force pushes, no deletion.
  - Private vulnerability reporting is on (Security → Report a vulnerability;
    the bug template points there).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

REQUIRED_CHECK = "ci-ok"  # the summary job in .github/workflows/ci.yml

REPOSITORY = {
    "default_branch": "main",
    "allow_merge_commit": True,
    "allow_squash_merge": False,
    "allow_rebase_merge": False,
    "allow_auto_merge": False,
    "delete_branch_on_merge": False,
    "merge_commit_title": "PR_TITLE",
    "merge_commit_message": "PR_BODY",
}

PROTECTION = {
    "main": {
        "required_status_checks": {"strict": False, "checks": [{"context": REQUIRED_CHECK}]},
        "enforce_admins": False,
        "required_pull_request_reviews": {"required_approving_review_count": 0},
        "restrictions": None,
        "allow_force_pushes": False,
        "allow_deletions": False,
    },
    "dev": {
        "required_status_checks": None,
        "enforce_admins": False,
        "required_pull_request_reviews": None,
        "restrictions": None,
        "allow_force_pushes": False,
        "allow_deletions": False,
    },
}


def calls(repo: str) -> list[tuple[str, str, dict]]:
    out = [("PATCH", f"repos/{repo}", REPOSITORY)]
    out += [("PUT", f"repos/{repo}/branches/{branch}/protection", body) for branch, body in PROTECTION.items()]
    out.append(("PUT", f"repos/{repo}/private-vulnerability-reporting", {}))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", help="OWNER/NAME (default: the repository of this folder)")
    ap.add_argument("--dry-run", action="store_true", help="print the API calls only")
    args = ap.parse_args(argv)
    gh = shutil.which("gh")
    repo = args.repo
    if repo is None:
        if gh is None:
            print("github_setup: gh not found (https://cli.github.com), or pass --repo with --dry-run",
                  file=sys.stderr)
            return 1
        r = subprocess.run([gh, "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print(f"github_setup: no GitHub repository here: {r.stderr.strip()}", file=sys.stderr)
            return 1
        repo = r.stdout.strip()
    for method, path, body in calls(repo):
        if args.dry_run:
            print(f"{method} {path}\n{json.dumps(body, indent=2)}")
            continue
        if gh is None:
            print("github_setup: gh not found", file=sys.stderr)
            return 1
        r = subprocess.run([gh, "api", "-X", method, path, "--input", "-", "--silent"],
                           input=json.dumps(body), capture_output=True, text=True)
        if r.returncode != 0:
            print(f"github_setup: {method} {path}: {r.stderr.strip()}", file=sys.stderr)
            return 1
        print(f"ok: {method} {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
