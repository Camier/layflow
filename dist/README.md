# Dist Directory

Last updated: 2026-02-20

Purpose:
- Store generated/distribution bundles.

Rule:
- Treat everything in `dist/` as generated output.
- Do not edit dist files as source-of-truth.
- Apply source changes under canonical paths (`app/`, `services/`, `tools/`, `scripts/`, `docs/`) and rebuild bundles.

## Duplication notes
- The `layflow-headless/` subtree copies selected runtime sources (`app/`, `tools/`, `scripts/`, `docs/`) as bundle mirrors.
- Rebuild the bundle with `scripts/build_headless_bundle.sh` rather than editing `dist/`, and delete stale bundles by rerunning the build script so duplicates don't linger.

Current bundle:
- `dist/layflow-headless/` generated via `scripts/build_headless_bundle.sh`.

Dedup policy:
- `dist/layflow-headless/` is intentionally ephemeral and ignored in git.
- Rebuild on demand; do not keep a persistent mirrored tree in-repo.
