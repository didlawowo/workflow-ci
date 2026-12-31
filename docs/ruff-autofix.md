# Ruff autofix

Ruff failures are mostly mechanical: unused imports, import order, formatting. Instead of
asking a reviewer or a model to guess the fix, this action computes the exact patch and
gives it to whoever can apply it.

It is opt-in: a consumer adds one step to its pull request workflow. Without that step,
nothing changes.

## What it does

1. Runs `ruff check --fix` then `ruff format` in the working tree, captures the combined
   `git diff`, then restores the tree.
2. Publishes the patch in the job summary and, for a same-repository pull request, in a
   single pull request comment identified by `<!-- ruff-autofix -->` (updated on each run,
   never duplicated).
3. Fails the step when a patch exists, so the red gate stays red until the fix is applied.

Only mechanical fixes are in the patch. Violations that `ruff` cannot fix remain, and the
existing `python-quality-security` action still reports them as annotations.

## Usage

```yaml
permissions:
  contents: read
  pull-requests: write

steps:
  - uses: actions/checkout@v6
    with:
      persist-credentials: false
      ref: ${{ github.event.pull_request.head.sha }}
  - uses: didlawowo/workflow-ci/.github/actions/ruff-autofix@RELEASE_TAG
    with:
      mode: patch
```

The `ref` is mandatory: on a `pull_request` event the default checkout is the merge
commit, and the action refuses any `HEAD` that is not
`github.event.pull_request.head.sha`. A patch or commit computed on the merge commit
would not be the pull request's change.

Pin the action to the released tag of `workflow-ci`, like the other actions.

## Modes

| Mode | Effect | Requirements |
|---|---|---|
| `patch` (default) | Comments the patch and fails | `pull-requests: write` for the comment; same-repository PR |
| `commit` | Applies the patch, commits `chore(ruff): autofix [ruff-autofix]` and pushes to the PR branch | `token` input and `contents: write` |

### Commit mode and CI

A push made with the workflow `github.token` does **not** trigger workflows, so the new
commit would carry no checks and the pull request would wait forever. Commit mode therefore
refuses `github.token` and requires a bot or GitHub App token supplied through the `token`
input; such a push triggers CI again. The token is never placed in the remote URL or the
command line: a one-shot git credential helper reads it from the environment, and the push
targets the plain repository URL. It also refuses fork pull requests, a remote branch that
is not at the pull request head, and any push target other than the pull request branch.

For a fork pull request, comment publishing needs a write token the workflow does not have;
the patch remains in the job summary.

If the last commit already carries the `[ruff-autofix]` marker and ruff still finds a patch
(version or configuration changed), commit mode fails instead of pushing a second autofix:
the loop stops and a human decides. A patch after an autofix commit is never reported as
"no fix".

## Version

Use a dedicated job with no preceding project commands or job-level credentials.
Only the publication step receives the bot token in commit mode. The computation
uses isolated uvx with binary wheels only, ignoring project package sources.
It reads a numeric Ruff version from uv.lock on Python 3.11+ and falls back to
0.16.8 otherwise. A different lint version can produce a different patch.

If the command fails to run `ruff --version`, the action fails with an explicit error: an
unavailable tool is never reported as "no fix". After the fixes, the diff is also checked:
any file outside `*.py`, `*.pyi` and `*.ipynb` aborts the run and restores the tree, so a
lockfile or generated file can never enter the patch.

## Limits

- It never weakens a gate: the step fails when a patch exists, and no rule is disabled.
- It does not touch files outside the working directory or commit on `main`.
- A patch larger than the pull request comment limit is truncated in the comment; the job
  summary keeps the full diff.
