"""Post or update the ruff autofix patch as a pull request comment.

Usage: comment.py PR_NUMBER PATCH_PATH

Environment: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_API_URL (optional).
Only the pull request comment carrying the marker is created or updated; no
other comment is read or modified.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request

MARKER = "<!-- ruff-autofix -->"
MAX_BODY = 60_000


def request(method: str, path: str, payload: dict | None = None) -> object:
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    repo = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GITHUB_TOKEN"]
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{api}/repos/{repo}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        raw = response.read()
    return json.loads(raw) if raw else {}


def existing_comment(number: int) -> int | None:
    page = 1
    while True:
        comments = request("GET", f"/issues/{number}/comments?per_page=100&page={page}")
        if not isinstance(comments, list):
            raise TypeError("unexpected comments payload")
        for comment in comments:
            if (comment.get("body") or "").lstrip().startswith(MARKER):
                return int(comment["id"])
        if len(comments) < 100:
            return None
        page += 1


def fence_for(patch: str) -> str:
    longest = max((len(run) for run in re.findall(r"~+", patch)), default=0)
    return "~" * max(3, longest + 3)


def body(patch: str) -> str:
    header = (
        f"{MARKER}\n"
        "### Ruff autofix disponible\n\n"
        "Le lint ne passe pas, mais ces corrections sont mécaniques. Applique le patch "
        "ci-dessous (`git apply`), puis relance la CI. Rien n'a été poussé.\n\n"
    )
    suffix = "\n… patch tronqué : lire le résumé du job pour la version complète.\n"
    while True:
        fence = fence_for(patch)
        total = len(header) + 2 * len(fence) + len("diff\n") + len(patch) + 1
        if total <= MAX_BODY:
            break
        cut = len(patch) - (total - MAX_BODY) - len(suffix) - 1
        patch = suffix if cut <= 0 else patch[:cut] + suffix
    return f"{header}{fence}diff\n{patch}{fence}\n"


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        number = int(sys.argv[1])
    except ValueError:
        print("PR_NUMBER must be an integer", file=sys.stderr)
        return 2
    with open(sys.argv[2], encoding="utf-8") as handle:
        patch = handle.read()
    comment_id = existing_comment(number)
    if comment_id is None:
        request("POST", f"/issues/{number}/comments", {"body": body(patch)})
        print(f"comment posted on #{number}")
    else:
        request("PATCH", f"/issues/comments/{comment_id}", {"body": body(patch)})
        print(f"comment {comment_id} updated on #{number}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        KeyError,
        TypeError,
        ValueError,
    ) as error:
        print(f"could not publish the ruff autofix comment: {error}", file=sys.stderr)
        raise SystemExit(1)
