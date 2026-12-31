# workflow-ci

Reusable GitHub Actions composite actions and workflow templates for CI/CD pipelines.

## Composite Actions

### Language-agnostic

| Action                  | Description                                                |
| ----------------------- | ---------------------------------------------------------- |
| [`detect-image-changes`](.github/actions/detect-image-changes/README.md) | Skip image rebuilds for releases containing only declared non-image changes |
| `docker-build-push`     | Build, push, scan (Trivy), sign (Cosign), SBOM, provenance |
| `trivy-filesystem-scan` | Vulnerability, secret, misconfiguration, license scanning  |

### Python

| Action                    | Description                      |
| ------------------------- | -------------------------------- |
| `setup-python-env`        | Python + uv; packages use runner-configured Proxpi |
| `run-python-tests`        | pytest + coverage + Codecov      |
| `python-quality-security` | ruff, bandit, trufflehog, safety |
| [`ruff-autofix`](docs/ruff-autofix.md) | Exact ruff fix patch as a PR comment, or commit with a bot token (opt-in) |

### Go

| Action                | Description                         |
| --------------------- | ----------------------------------- |
| `setup-go-env`        | Go + module download via runner-configured GOPROXY |
| `run-go-tests`        | go test -race + coverage + Codecov  |
| `go-quality-security` | golangci-lint, go vet, gofmt, gosec |

### Node.js

| Action                  | Description                        |
| ----------------------- | ---------------------------------- |
| `setup-node-env`        | Node.js + package manager via runner-configured registry |
| `run-node-tests`        | test script + Playwright + Codecov |
| `node-quality-security` | eslint + npm/pnpm/yarn audit       |

## Usage

Reference actions from your workflows:

```yaml
steps:
  - uses: actions/checkout@v6

  - uses: didlawowo/workflow-ci/.github/actions/docker-build-push@v1.8.0
    with:
      image-name: myuser/myapp
      image-tag: v1.0.0
      push: "true"
      registry-username: ${{ secrets.DOCKER_USERNAME }}
      registry-password: ${{ secrets.DOCKER_PASSWORD }}
```

## Workflow Templates

Copy templates from `templates/<language>/` into your repo's `.github/workflows/`:

```text
templates/
├── common/          # security-review.yml, dependabot.yaml
├── python/          # ci-branch-pipeline.yml, cd-production.yml, security-orchestrator.yml
├── go/              # ci-branch-pipeline.yml, cd-production.yml, security-orchestrator.yml
└── node/            # ci-branch-pipeline.yml
```

Each template has a `PROJECT CONFIGURATION` section at the top for project-specific values such as `IMAGE_NAME`, language version and working directory.

Runner selection has a single source of truth: the GitHub repository variable `vars.RUNNER`. If it is unset, GitHub templates fall back to `arc-runner-<repo>`; do not add a separate `env.RUNNER`.

### Nested projects and test evidence

Python, Go and Node actions accept `working-directory` so monorepos and projects below the repository root are supported consistently. Python custom test commands have an explicit evidence contract: a successful command must create the configured `junit-report-path` (default `coverage-reports/pytest-report.xml`, relative to `working-directory`). `coverage-report-path` follows the same rule.

Go actions and reusable workflows, when called without `go-version`, read the consumer's `go.mod` in
`working-directory` by default, including its toolchain directive when present.
An explicit `go-version` remains an override and takes precedence over that file.
This keeps independent tests, lint and security checks aligned with the module,
including patch releases, without hardcoding a shared Go version in generated
quality-evidence wrappers. Existing Go pipeline templates that explicitly pass
`GO_VERSION` retain that override and require their own adoption change to follow
the module. Dependency downloads continue to use the runner's `GOPROXY`.

Node dependency audits use the selected `package-manager`: `npm audit`, `pnpm audit`, Yarn Classic `yarn audit`, or Yarn Berry `yarn npm audit`.
Only a readable audit report counts vulnerabilities. An unreadable or inconsistent
report (invalid JSON, non-zero exit without a finding) is retried once, then reported
as a scanner execution error (`security-scan-errors`), distinct from a finding; it
still fails the quality gate.

### Environnements preview (label-gated)

Si un repo build une image preview via un job conditionné au label `preview`
(`if: contains(github.event.pull_request.labels.*.name, 'preview')`), le trigger
`pull_request` **doit** inclure le type `labeled` :

```yaml
on:
  pull_request:
    branches: [main]
    types: [opened, synchronize, reopened, labeled]
```

Sinon, poser le label après le run initial ne déclenche aucun build → l'image
`pr-<n>` n'existe pas → `ImagePullBackOff` sur le pod preview. Les templates
`ci-branch-pipeline.yml` incluent déjà ce type par défaut.

## Parallel Python test shards

`quality-evidence.yml` accepts an opt-in `python-test-shards` input (2 to 8). The default, 1,
keeps the single test run inside `Independent quality execution` and starts no extra job.

```yaml
    with:
      python-test-shards: 3
```

With a value above 1, `Python test shard <i>` jobs run the same `python-test-command` in
parallel. A pytest plugin loaded through `PYTEST_ADDOPTS` lets every shard collect the whole
suite and keep one test file out of N, so a collected file belongs to exactly one shard.
`Independent quality execution` then checks that every shard succeeded and saw the same suite,
that their files cover it with no gap and no duplicate, merges the raw coverage
(`coverage combine`, from the consumer's locked environment) and enforces the same threshold on
the merged report, which SonarQube reads as before. Any failed or missing shard, or an
unsupported value, fails the trusted gate. The command must run one pytest collection with pytest-cov, honor PYTEST_ADDOPTS and COVERAGE_FILE, and emit the requested JUnit XML. An empty partition is allowed only when the other partitions cover a non-empty collection. Each shard takes one runner of the caller's queue.

## Documentation-only pull requests

`quality-evidence.yml` accepts an opt-in `documentation-only-paths` input: multiline Git glob
patterns (same syntax as `detect-image-changes`, no pathspec magic). Empty, the default, keeps
the current behaviour.

```yaml
    with:
      documentation-only-paths: |
        docs/**
        **/*.md
```

A `Change scope` job, started only when the input is set, compares the pull request head with
its merge base using workflow-ci code on the git graph only. When the pull request changes files
and every one of them matches, `Independent quality execution` still runs but skips tests,
coverage and SonarQube as not applicable; quality and security checks, including the TruffleHog
secret scan, remain enforced, and the quality report says "documentation only" instead of
"missing". The mutation gate is unchanged.

Some files never count as documentation, whatever the patterns (even `**`): `.github/**`,
`.ci/**`, `.forgejo/**`, `.gitea/**`, `.gitmodules`, `.gitattributes`,
`sonar-project.properties`, `.pre-commit-config.yaml`, `conftest.py`, build files (Dockerfile,
Taskfile, Makefile), dependency manifests and lockfiles (Python, Node, Go, Rust), symlinks and
submodules. An empty diff, a non pull request event or an
unavailable comparison keeps the full verification; a failed or cancelled classification fails
the trusted gate. Without the input the Change scope check is reported as skipped and nothing else changes.

## Pull request events that keep the running evidence

A pull request event cancels the running evidence only when it can change the code or the
mutation classification: `opened`, `synchronize`, `reopened`, a re-run, a `labeled` or
`unlabeled` event on a `complexity:*` or `mutation:*` label, and an `edited` event that changes
the body (linked `Closes #N` issues) or the base branch. Any other label, or a title-only edit,
does not cancel the campaign in progress: `quality-evidence.yml` and `mutation-policy.yml` use
this rule for `cancel-in-progress`. No gate, threshold or classification input changes, and no
result is reused: every evidence run still classifies and verifies its own head commit.

A caller wrapper subscribed to `labeled`, `unlabeled` or `edited` keeps its own `concurrency`
from cancelling the run, and avoids repeating it, by applying the same rule at the caller job.
Skip the job that calls `quality-evidence.yml`, never a job inside it: a skipped job inside
the called workflow would replace the running verdict under the same check name, while a
skipped caller job only adds its own `evidence` check. Jobs that do not call the evidence,
such as a ref policy check, keep running on every event.

```yaml
concurrency:
  group: trusted-quality-${{ github.repository }}-${{ github.event.pull_request.number || github.ref_name }}${{ (github.event_name == 'pull_request' && github.run_attempt == '1' && ((contains(fromJSON('["labeled","unlabeled"]'), github.event.action) && !startsWith(github.event.label.name, 'complexity:') && !startsWith(github.event.label.name, 'mutation:')) || (github.event.action == 'edited' && github.event.changes.title != null && github.event.changes.body == null && github.event.changes.base == null))) && format('-noop-{0}', github.run_id) || '' }}
  cancel-in-progress: true

jobs:
  evidence:
    if: ${{ !(github.event_name == 'pull_request' && github.run_attempt == '1' && ((contains(fromJSON('["labeled","unlabeled"]'), github.event.action) && !startsWith(github.event.label.name, 'complexity:') && !startsWith(github.event.label.name, 'mutation:')) || (github.event.action == 'edited' && github.event.changes.title != null && github.event.changes.body == null && github.event.changes.base == null))) }}
    # uses: quality-evidence.yml at the pinned release; needs, with and secrets unchanged
```

The no-op condition must stay identical in the group and in `if`. A re-run (`run_attempt` above
1), including the re-run started by `mutation-issue-policy.yml` when a linked issue gains a
risk label, always joins the pull request group, cancels the running evidence and classifies
again.

## SonarQube Quality Gate

The reusable `quality-evidence.yml` workflow runs the official SonarQube scanner against
`https://sonarqube.dc-tech.work` and waits for the server-side Quality Gate. A failed gate
fails the trusted quality job; the PR quality report also links to the SonarQube project.

Consumers keep the release pin at the workflow boundary:

```yaml
jobs:
  trusted-quality:
    uses: didlawowo/workflow-ci/.github/workflows/quality-evidence.yml@v1.8.0
    with:
      repo-type: python
      runner: ${{ vars.RUNNER }}
    secrets:
      SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
      SONAR_ROOT_CERT: ${{ secrets.SONAR_ROOT_CERT }} # optional
```

`SONAR_TOKEN` must be able to analyze the configured project. `SONAR_PROJECT_KEY` is read
directly from the caller repository variable by the reusable workflow; it is deliberately not a
workflow input, so a pull request cannot redirect analysis to another SonarQube project. The
SonarQube host, full-repository scan base and blocking Quality Gate wait are also fixed by
workflow-ci. A pull request that changes `sonar-project.properties` is rejected by trusted
quality evidence; such policy changes must be reviewed separately on the protected base branch.

`sonar-project.properties` is optional: the project key, host and blocking Quality Gate settings
are supplied centrally. If a repository needs custom Sonar properties such as source/exclusion
rules, merge that file to `main` before enabling Sonar. Only then set `SONAR_ENABLED=true`; the
evaluated PR is intentionally not allowed to change its own Sonar policy.

The short `Trusted quality gate` and `Publish trusted quality evidence` jobs run on the caller's
`LIGHT_RUNNER` repository variable when it is set (a warm ARC pool without Docker, declared in
github-manager), otherwise on `runner`. The verdict job keeps no write permission either way.

Quality Gate thresholds stay in SonarQube, so tightening coverage/security/duplication rules does
not require another workflow-ci release.

Same-repository action composition uses GitHub's `$/...` self-reference. This resolves internal
actions to the exact commit of the tagged workflow and prevents stale cross-version pins.

Reusable workflows that run central scripts read them through the `central-implementation` action,
loaded with that same self-reference: it copies the repository the runner already downloaded for
the called workflow into the job workspace, after checking that the runner loaded it from the
repository and the reference of that workflow, instead of fetching this repository again.

## Secrets Required

| Secret                 | Used by           |
| ---------------------- | ----------------- |
| `DOCKER_USERNAME`      | docker-build-push |
| `DOCKER_PASSWORD`      | docker-build-push |
| `CODECOV_TOKEN`        | test actions      |
| `ANTHROPIC_API_KEY`    | security-review   |
| `RELEASE_PLEASE_TOKEN` | cd-production     |
| `SONAR_TOKEN`          | quality-evidence  |
| `SONAR_ROOT_CERT`      | quality-evidence (optional internal CA) |

## Repository variables for quality evidence

| Variable | Value |
| --- | --- |
| `SONAR_PROJECT_KEY` | Exact SonarQube project key imported for the repository |
| `SONAR_ENABLED` | `true` to execute the SonarQube gate; otherwise Sonar is skipped |

### Dependency proxies and runner-local storage

Dependency reuse is centralized behind the package proxies operated by the runner
infrastructure:

- Python / PyPI → **Proxpi**;
- npm / pnpm / Yarn registry traffic → **Verdaccio**;
- Go modules → **Athens** through `GOPROXY`.

`workflow-ci` does not choose different registries based on the runner name and
does not fall back to public registries when an internal proxy is unreachable.
Endpoint selection belongs to infrastructure:

- ARC runners use the Kubernetes Service DNS names (`*.svc.cluster.local`);
- system/out-of-cluster runners use LAN DNS endpoints to the same services.

A proxy resolution or connectivity failure is therefore an infrastructure error,
not a signal to create a new per-runner package cache or rewrite a lockfile.

Local ephemeral storage remains appropriate for checkouts, workspaces, build
intermediates and isolated mutation sandboxes. These directories are scratch:
they must be disposable without changing dependency resolution or reproducibility.

The NFS helper remains available only for workflows that explicitly require
runner-provided persistent NFS storage. Generic Python, Node and Go setup actions
do not require NFS dependency caches.

See [Package proxies and runner storage](docs/cache-profiles.md) for the
architecture and troubleshooting order.

## Forgejo reusable workflows (V1)

Forgejo 15+ consumers can call the workflows in `.forgejo/workflows/` from
this public GitHub repository using a fully qualified URL. The workflow jobs
run on the consumer's internal Forgejo runner, not on GitHub-hosted runners.
See [Forgejo V1 setup](docs/forgejo-ci-v1.md) and the
[moto-tracker example](templates/forgejo/moto-tracker-ci.yaml).

Releases on Forgejo use the `.forgejo/actions/release` action: same version
policy as `release.yml`, plus an optional integer build number written to the
declared files. See [Forgejo release](docs/forgejo-release.md).

## Release follow-up

After every new workflow-ci release, update the version used by
[github-manager](https://github.com/didlawowo/github-manager). Update
`WORKFLOW_CI_VERSION` in `src/quality_policy.py`, align static workflow/action
references in `.github/workflows/` and `forgejo-content/`, and adjust the associated tests.
Use an actually published tag, run the github-manager checks, open its update
PR and verify its CI. This follow-up is mandatory and automatic for the agent:
wait for the release containing the latest merged changes, then create or update
the github-manager adoption PR without another user request. Monitor an ongoing
release in the background and never substitute a branch or an unpublished version
for its tag. Keep the follow-up open until the adoption PR CI is green.
Publishing workflow-ci alone does not update managed
consumer workflows. Any production rollout still requires explicit authorization.


## Shared local pre-commit contract

Workflow CI owns the default local developer gates for managed repositories.

Templates:
- `templates/python/.pre-commit-config.yaml`
- `templates/node/.pre-commit-config.yaml`
- `templates/go/.pre-commit-config.yaml`

The contract separates fast commit-time checks from full pre-push tests:
- **pre-commit**: syntax/configuration, lint, formatting and type/static checks;
- **pre-push**: the repository test suite.

Consumers install both hooks with:

```bash
pre-commit install --hook-type pre-commit --hook-type pre-push --install-hooks
```

CI can verify that the local contract still passes with the shared composite action
`.github/actions/precommit-contract`. Consumer workflow templates must reference
an immutable published tag, never `main`.


For how the mutation campaign is split into shards, why it lasts as long as it does and which settings change it, see [docs/mutation-shards.md](docs/mutation-shards.md).

### Changed-line mutation scope

Set the Actions repository variable `MUTATION_CHANGED_LINES_ONLY=true` to
limit the central Python campaign and Node runner on pull requests. The default
is off. With automatic execution, a low complexity label no longer exempts a
supported production change. Explicit on-demand execution remains on demand.
Depth still classifies risk. Verdicts and survivor proof requirements still apply.

- Python campaigns (automatic shards or more than one shard) compare the
  generated variant with the candidate function at either depth. A deletion,
  ambiguous location or no locally attributable variant retains the function.
  An empty automatic plan still needs independent verification.
- Node uses changed ranges even at high depth. A deletion with no new line
  keeps the file because the diff alone cannot identify its enclosing function.
- Go keeps the existing Gremlins diff filter. Single-worker legacy Python
  entrypoints, custom planners and scheduled campaigns retain their own scope.

### Mixed Go and Node projects

When mutation testing is required for a Go project containing `web/package.json`,
a production JavaScript or TypeScript change under `web/` also runs the central
Stryker runner. Keep a supported lockfile and a working test command in that
directory. The configured Go runner must publish `.quality/gremlins.json` at
the checkout root, including its no-target decision for a web-only change.
The central Node runner writes `.quality/stryker.json` at the same root.
Verification checks both reports against the pull request and publishes the
combined counts and per-engine results. Missing or failing evidence from
either engine blocks the check.

### Repository-specific mutation requests

`MUTATION_EXECUTION_MODE` is an Actions repository variable, read by both
central execution and independent verification. Its default, `automatic`,
preserves complexity-driven enforcement. `on-demand` requires the explicit
`mutation:requested` label on the pull request itself; issue complexity and
labels in a PR body do not request a campaign. An explicit request remains
blocking until its real mutation evidence passes. Invalid mode values fail
closed. Independent tests, coverage, security and policy integrity are unchanged.

For the Ioniq-only policy approved by its owner: `gh variable set MUTATION_EXECUTION_MODE --repo didlawowo/ioniq-control --body on-demand`.
Other repositories retain their existing policy unless their own trusted
configuration is deliberately changed. Adopt a published workflow-ci tag
containing this support before changing a consumer's mode.
