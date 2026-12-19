# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.6.0] - 2026-12-19

### Added
- `update-mirrors` command (and `ZenodoMirrorUpdater` API) to add or remove
  mirror URLs in a published Zenodo record, then republish it. Mirrors being
  added are checked first. Requires a Zenodo personal access token.
- Mirrors on AWS S3 are downloaded with `aws s3 cp --no-sign-request` when the
  AWS CLI is installed, which is much faster than a single HTTP download. If
  the AWS CLI is missing or cannot access the object, the URL is downloaded
  over HTTP instead.
- `ZenodoBackpackDownloader` takes an `api_url`, e.g. to use the Zenodo sandbox.

### Changed
- The `zenodo_backpack` command is now installed as a `console_scripts` entry
  point, so editable installs no longer run a stale copy of the script.
- CI tests run on push only, not on pull requests.

## [0.5.0] - 2026-12-02

### Added
- zstd compression (`--compression zstd` or a `.tar.zst` output file) and a
  configurable `--compression-level`.
- Download from mirrors listed in the Zenodo record (related identifiers with
  relation "Is identical to"), falling back to the next source or Zenodo if a
  mirror is unreachable, the wrong size, or has the wrong md5sum.
- `check-mirrors` command to check mirrors serve exactly the file in the record.

### Fixed
- The output archive is excluded from its own payload.

## [0.4.0] - 2025-09-09

### Added
- Resume partial downloads.
- pixi environment.

## [0.3.1] - 2024-06-03

### Changed
- Better error message, and more tests.

## [0.3.0] - 2024-05-01

### Added
- Download a specific version of the data (`--version-of-data`).
- GitHub Actions for testing and publishing to PyPI.

## [0.2.0] - 2022-10-07

- Initial release.

[0.6.0]: https://github.com/centre-for-microbiome-research/zenodo_backpack/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/centre-for-microbiome-research/zenodo_backpack/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/centre-for-microbiome-research/zenodo_backpack/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/centre-for-microbiome-research/zenodo_backpack/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/centre-for-microbiome-research/zenodo_backpack/compare/0.2.0...v0.3.0
[0.2.0]: https://github.com/centre-for-microbiome-research/zenodo_backpack/releases/tag/0.2.0
