# CI Pipelines

Four reusable GitHub Actions workflows for GitHub.com. The caller owns its triggers, source, application tests, configuration and secrets. This repository contains no environment-specific credentials or deployment destinations.

| Workflow | Purpose |
| --- | --- |
| `security.yml` | zizmor, actionlint, OSV, optional GuardDog and changed-image SBOM/malware scans |
| `docker-build.yml` | Hadolint, native architecture tests, Trivy, SBOM, provenance, keyless Cosign signing, GHCR |
| `helm-release.yml` | lint, render, package, optional OCI or GitHub Pages publishing |
| `cleanup-images.yml` | conservative GHCR retention, preview by default |

## Usage

Replace every `<reviewed-commit-sha>` in the examples with the same reviewed full Git commit SHA of this repository, and keep the release version in a comment. Public and private callers are supported. Configure any GitHub Actions / GHCR permissions in the calling repository. Dependabot's github-actions ecosystem tracks workflow references. Pin third-party actions and review dependency updates.

Example caller for a container project:

```yaml
name: CI
on:
  pull_request:
  push:
    branches: [main]
  workflow_dispatch:
  schedule:
    - cron: '17 4 */3 * *'

permissions:
  contents: read

jobs:
  security:
    uses: dmuiX/ci-pipelines/.github/workflows/security.yml@<reviewed-commit-sha>
    permissions:
      contents: read
      actions: read
      security-events: write
    with:
      allow-no-lockfiles: true

  docker:
    needs: security
    uses: dmuiX/ci-pipelines/.github/workflows/docker-build.yml@<reviewed-commit-sha>
    permissions:
      contents: read
      packages: write
      actions: read
      security-events: write
      id-token: write
    with:
      multiarch: true
      test-script: tests/ci-image.sh
      publish: true
      no-cache: true

  cleanup:
    needs: docker
    if: ${{ needs.docker.outputs.digest != '' }}
    uses: dmuiX/ci-pipelines/.github/workflows/cleanup-images.yml@<reviewed-commit-sha>
    permissions:
      contents: read
      packages: write
    with:
      keep: 3
      min-age-days: 30
      dry-run: true
```

The example schedule is every third calendar day, not exactly every 72 hours. Reusable workflows do not decide when a project builds. No secrets are inherited; each job uses the caller's ephemeral GITHUB_TOKEN only when needed. Private GHCR packages must grant the caller Actions access.

### Security

Optional inputs enable GuardDog (using a caller-supplied requirements-file path), SARIF uploads, and manifest-image SBOM checks for PRs. The shared SBOM script is checked out from the exact central workflow revision. The manifest scan blocks malicious-package advisories; it reports other OSV advisories but is not a general CVE gate. OSV source scanning blocks vulnerabilities. Code Scanning uploads are opt-in, since private repositories may require a separate license. No pull_request_target or privileged PR checkout is used.

### Container contract

The caller provides a tracked Bash test script. It receives TEST_IMAGE (a local tag of the tested image) and ARCH (amd64 or arm64). It must use that image, fail nonzero on errors, and clean up its own containers. Do not mount real credentials in tests. No secrets or credentials should be passed as build arguments. Use the context, dockerfile, hadolint-config, build-args, multiarch and extra-tags inputs as appropriate.

On a trusted default-branch run with publish enabled, build once with BuildKit SBOM and provenance, push only a unique candidate tag, pull the exact candidate digest on native runners, test and scan each requested architecture, sign and verify the index, and promote that digest. PRs and other non-publishing runs build locally without registry login. Trivy blocks fixable HIGH and CRITICAL OS/library vulnerabilities. No-cache defaults to true; source reproducibility still depends on the caller's Dockerfile and dependency pins. Only successful promotion sets the image and digest outputs. Tags latest and sha-<source-commit> may move; build-<run-id>-<attempt> identifies each build. Use a digest for deployment. Extra release tags are newline separated and may not use reserved managed prefixes. Failed candidates remain in GHCR until eligible for cleanup.

**Cosign trust:** the reusable workflow's pinned ref is the certificate subject, NOT the calling workflow's identity. Consumers must verify the exact central SHA plus the calling repository and trusted source ref. For example (substitute the actual caller repository and reviewed SHA):

```sh
cosign verify \
  --certificate-identity 'https://github.com/dmuiX/ci-pipelines/.github/workflows/docker-build.yml@<reviewed-commit-sha>' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-github-workflow-repository OWNER/REPO \
  --certificate-github-workflow-ref refs/heads/main \
  ghcr.io/owner/repo@sha256:<digest>
```

Do not trust the shared certificate subject alone. When updating a consumer that previously trusted its own workflow identity, update its verification policy as part of the migration. Keyless Sigstore certificates/transparency logs disclose repository/workflow identity and artifact digest, including private callers; review that metadata exposure before enabling publishing for private projects.

### Helm

```yaml
  helm:
    uses: dmuiX/ci-pipelines/.github/workflows/helm-release.yml@<reviewed-commit-sha>
    permissions:
      contents: write
      packages: write
    with:
      chart-path: charts/my-chart
      target: oci
      publish: true
```

The caller can provide extra tracked Helm tests. The workflow lints and renders the chart, packages and validates it, and publishes the resulting archive on a trusted default-branch run. OCI publishes to the caller owner's GHCR charts namespace (configurable via oci-path), and accepts chart-version and app-version overrides. For Pages use target: pages, set versions in Chart.yaml, and configure the pages branch and chart-releaser permissions in the caller. The workflow does not modify caller source files or dispatch GitOps updates. For chart tag-trigger publishing, keep the existing release logic until the desired policy has been reviewed; this initial workflow only publishes on the default branch.

### Cleanup

Cleanup never runs on PRs, and dry-run defaults to true. A latest-tagged version must exist. It retains the newest managed versions, any explicit protected digests, and versions newer than min-age-days. By default only versions carrying exclusively candidate-<run>-<attempt> tags are eligible. Opt in to prune-release-builds to additionally consider build- and sha- tags. Any other tag, untagged manifest, artifact/subject metadata, or unknown metadata protects the version. This deliberately does NOT attempt full registry garbage collection: child manifests, SBOMs, provenance, signatures and untagged entries are not deleted. A manifest can still be referenced by an external deployment by digest; supply keep-digests and review the preview before enabling deletion. The package must grant the caller token admin permission for deletion. The workflow checks fresh metadata before each delete; it cannot provide a transactional lock against external publishers.

Docker builds and cleanup share a caller-scoped concurrency group. Do not reuse that group for a caller workflow; GitHub allows only one pending run per group.

### Validation and rollout

The repository's Validate reusable pipelines workflow runs the common security checks, synthetic cleanup unit tests, local multiarchitecture fixture builds/scans, and Helm packaging. It intentionally does not sign, publish or delete live packages. Test trusted default-branch publishing, private registry access, and each actual project's integration before migrating production callers. Keep repo-specific tests, upstream-version discovery, GitOps dispatch secrets, and deployment settings in the caller.

Based on the generic CI patterns already used in the author's public repositories. No private repository state or credentials are included.
