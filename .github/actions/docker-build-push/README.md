# Docker Build & Push

This composite builds and optionally pushes OCI images. **OCI vulnerability scanning is intentionally not part of this build action.**

The goal is to keep image publication fast and deterministic: build, push, signing, SBOM/provenance and registry-cache handling stay in the critical path; Trivy image scanning does not.

## OCI vulnerability scanning

workflow-ci currently performs **no OCI image vulnerability gate**. Registry-side scanning can be enabled independently later, but builds and releases must not claim that such a gate exists while it is disabled operationally.

Filesystem/security scanning remains separate and unchanged.

## Build bootstrap performance

`native-multiarch` defaults to `auto`.

- On ARC runners (`runner.name` starts with `arc-runner-`), published linux/amd64 and linux/arm64 builds use the persistent native remote BuildKit workers. No QEMU emulation and no per-job binfmt image pull are used. A non-push build uses one remote node when `platforms` is empty or matches the runner architecture (`linux/amd64` or `linux/arm64`). It loads the image into the runner's local Docker daemon (`--load`), without publishing it. Other platform requests keep the previous local validation path.
- **Trust decides the worker, not the push flag.** A build is *trusted* only for `push`, `release`, `schedule` or `workflow_dispatch` on the default branch or a tag. Everything else (pull requests, other branches, previews, manual runs on a branch) is *untrusted*: it never reaches the release workers `buildkitd-amd64` / `buildkitd-arm64`, whose cache mounts are shared by every repository's releases. Untrusted builds use `buildkit-untrusted-amd64-endpoint` (`buildkitd-pr`, continuous-delivery#2861) for a single `linux/amd64` platform, push included; multi-platform untrusted builds, forks and public repositories take the local path. Untrusted builds read the release registry cache but never export one. Tags count as trusted: anyone who can push a tag can send its commit to the release workers. Tag rulesets are not available on private repositories of the current GitHub plan, so this rests on who holds write access.
- `native-multiarch: true` requests the native remote workers, with the same single-runner-platform restriction for non-push builds.
- `native-multiarch: false` keeps the portable docker-container/QEMU fallback for runners that cannot reach the in-cluster BuildKit services.
- Non-ARC runners in `auto` keep the portable fallback.

The repository controls which architectures are published through `platforms` (`linux/amd64`, `linux/arm64`, or both). Validation without push builds and imports registry caches for the runner platform. It never exports registry caches. If remote setup fails (each setup command is bounded to 30 seconds), or if a remote validation build fails, the action warns and uses a local docker-container builder; a failed local build remains fatal. The release build and its native retry policy are unchanged.

The persistent remote worker retains layers and BuildKit cache mounts between jobs. A cold cache or local fallback may still download dependencies. See [Buildx remote driver](https://docs.docker.com/build/builders/drivers/remote/) for single-platform local image loading.
