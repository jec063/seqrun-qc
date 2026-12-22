# Package and publish a GitHub release

1. Update `pyproject.toml` and the README install example, open a PR, and confirm the full Python CI matrix passes. Merge the reviewed PR and wait for CI on the resulting `main` commit.
2. Create a stable GitHub draft release for the new tag. Point it at the tested commit.
3. Push the matching stable tag, such as `v2.7.1`, to that commit. The Release packages workflow checks the commit and its successful CI run on `main`. It installs and tests the built wheel and source distribution before attaching them and `SHA256SUMS` to the draft.
4. Confirm both workflow jobs passed, review the notes and assets, then publish the draft. Download the three files together and run `sha256sum -c SHA256SUMS` in that directory to verify the packages.

If the tag already exists, run **Release packages** manually from `main` with that exact tag. The upload checks existing asset digests and never replaces an asset. If a digest differs, keep the draft open and review the two builds before deciding which file belongs on the release.

The build job has read-only repository access. Only the separate attachment job writes to the draft. Publishing the draft is a separate action.
