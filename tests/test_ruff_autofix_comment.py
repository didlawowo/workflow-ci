import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMMENT = ROOT / ".github" / "actions" / "ruff-autofix" / "comment.py"

spec = importlib.util.spec_from_file_location("ruff_comment", COMMENT)
comment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comment)


def test_body_uses_a_fence_longer_than_the_patch():
    patch = "--- a.py\n+++ a.py\n+" + "~" * 70 + "\n"
    body = comment.body(patch)
    assert "~" * 73 + "diff" in body
    assert body.rstrip().endswith("~" * 73)


def test_body_truncates_large_patches():
    patch = "+" + "x" * (comment.MAX_BODY + 100)
    body = comment.body(patch)
    assert "patch tronqué" in body
    assert len(body) < comment.MAX_BODY + 1000


def test_existing_comment_paginates(monkeypatch):
    calls = []

    def fake_request(method, path, payload=None):
        calls.append(path)
        if path.endswith("page=1"):
            return [{"id": 1, "body": "other"}] * 100
        return [{"id": 42, "body": comment.MARKER + "\nreview"}]

    monkeypatch.setattr(comment, "request", fake_request)
    assert comment.existing_comment(7) == 42
    assert len(calls) == 2


def test_existing_comment_rejects_an_unexpected_payload(monkeypatch):
    monkeypatch.setattr(comment, "request", lambda *a, **k: {"message": "nope"})
    with pytest.raises(TypeError):
        comment.existing_comment(7)


def test_main_posts_then_updates(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    calls = []
    state = {"comment": None}

    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        if method == "GET":
            return state["comment"] or []
        state["comment"] = [{"id": 9, "body": payload["body"]}]
        return {}

    monkeypatch.setattr(comment, "request", fake_request)
    patch = tmp_path / "fix.patch"
    patch.write_text("--- a.py\n+++ a.py\n+x\n")

    monkeypatch.setattr(sys, "argv", ["comment.py", "12", str(patch)])
    assert comment.main() == 0
    assert calls[-1][0] == "POST"
    assert calls[-1][1].endswith("/issues/12/comments")

    assert comment.main() == 0
    assert calls[-1][0] == "PATCH"
    assert calls[-1][1].endswith("/issues/comments/9")


def test_main_rejects_a_non_numeric_pr_number(monkeypatch, tmp_path):
    patch = tmp_path / "fix.patch"
    patch.write_text("")
    monkeypatch.setattr(sys, "argv", ["comment.py", "twelve", str(patch)])
    assert comment.main() == 2
