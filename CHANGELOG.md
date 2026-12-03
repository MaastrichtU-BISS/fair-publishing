# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
While the version is 0.x, minor releases may contain breaking changes.

## [Unreleased]

## [0.4.0] - 2026-12-03

### Upgrading

- New migration `fp_0003_publication_related_dataset_url` adds a nullable
  `related_dataset_url` column to `publications`. Run it (or add the column)
  before serving this version.

### Added

- A Model whose training Dataset was imported from elsewhere can be published
  citing that Dataset's source instead of a DOI here (BAIGLE #243). The host
  marks such a Dataset with `training_dataset["source"]`
  (`{"name", "url", "doi"}`). Publishing or previewing such a Model without a
  DOI here answers 409 `dataset_source_doi_possible` with the source; with
  `"proceed_without_dataset_doi": true` it goes ahead, and the deposit's
  related identifier, DataCite and RO-Crate cite the source's DOI, else its URL.
  The registry entry keeps the URL in `related_dataset_url`, and the card
  template names the source under Training data. A Dataset with no source still
  answers `dataset_doi_required`, and a Dataset published here is still cited by
  its DOI. A source is cited only when its URL is https and at most 500
  characters, or its DOI starts with `10.` and is at most 255 characters;
  otherwise the Model answers `dataset_doi_required` as for an uploaded Dataset.

## [0.3.0] - 2026-12-02

### Upgrading

- **`PUT /api/publishing/token` now asks Zenodo before it saves a token.** A
  host's tests that save a token must answer Zenodo's
  `GET /api/deposit/depositions?size=1` (200 with a JSON list for a token they
  treat as valid). The check goes through urllib3, not `requests`: serve it from
  a local HTTP server, or replace `fair_publishing.zenodo._token_check_pool` with
  a pool whose `request()` returns an object with `status`, `headers`,
  `read1(amount, decode_content=False)` and `close()` (this package's
  `tests/conftest.py` has one).

### Fixed

- Saving a token no longer accepts any value. The token is checked with Zenodo
  first, by listing one of the user's depositions, and only a token Zenodo
  accepts is saved. This proves a live token, not its deposit scopes. A refused
  token leaves any token already saved in place.
  - A token with spaces, line breaks or non-ASCII characters, or longer than
    512 characters: `400 token_refused`, saying which, without asking Zenodo.
  - Zenodo answers 401 or 403 (zenodo.org answers 403 to an unknown token):
    `400 token_refused`, "Zenodo did not accept this token", and on Zenodo
    Sandbox that its tokens are made on sandbox.zenodo.org.
  - Zenodo cannot be reached, answers with another status (a redirect is
    neither followed nor read), answers 200 with anything but a list of
    depositions, or takes more than 1 MiB or about 10 seconds to send it:
    `503 repository_unreachable`, and nothing is saved. A refusal is read from
    the status alone, without waiting for its body.
- `Zenodo.check_token()` does the check, and `TokenRefused` (a
  `RepositoryError`, exported from the package) says the token was refused. Like
  the public reads, the check goes through urllib3, so a `~/.netrc` entry cannot
  replace the token, and one deadline covers connecting, the headers and the
  body (headers that keep trickling in can run past it).

## [0.2.0] - 2026-11-19

### Upgrading

- **Run `fp_0002_publication_creators` (or a host migration that adds the same
  column) before deploying 0.2.0.** `Publication` now has a `creators` column, and
  every registry query selects it, so an unmigrated database fails with "no such
  column". `create_all` does not add columns to an existing table.

### Added

- `Zenodo.record_files(record_id)` and `Zenodo.download(record_id, key, max_bytes)`:
  token-free reads of open records and their public files. They read both
  Zenodo's InvenioRDM and legacy record shapes.
  - Only the configured Zenodo host is requested, for the record and the file,
    redirects included. Each redirect is checked before it is followed, and its
    body is not read. URLs with backslashes, whitespace or credentials are refused.
  - Record ids must be numeric.
  - Each request (the record read, the file fetch) has a 10-minute deadline,
    redirects included. Connect and read timeouts are capped at the time left,
    and the body is checked against it as it streams. It is approximate: a
    server that keeps trickling headers can run past it.
  - A malformed record or file entry reads as not downloadable or raises
    `RepositoryError`, never a bare Python error. Relative file links resolve
    against the record as served, and links off Zenodo are left out of the listing.
  - These reads use urllib3 directly, so no `.netrc` credentials are sent, and
    they ask for unencoded bodies, so `max_bytes` counts the bytes that arrive.
  - `RecordNotDownloadable` ("This record is no longer downloadable") covers a
    record or file that is gone (404/410) or no longer public (401/403),
    restricted and metadata-only records, and a missing file.
  - `FileTooLarge` covers `max_bytes`. It is checked on the declared size and
    while streaming.
- `open_datasets(session)`: the open dataset Publications with a DOI and a Zenodo
  record id, for a host's Community source.
- The registry gets a `creators` column (revision `fp_0002_publication_creators`).
  Entries published before this version list no creators.
- `urllib3>=2.2` is now a direct dependency (`HTTPResponse.read1` arrived in 2.2).

### Changed

- `Zenodo(base_url, token=None)`: the token is optional, and sent only when given.
- Public reads connect directly and trust the system CA store. Proxy and CA
  settings for requests (`HTTPS_PROXY`, `REQUESTS_CA_BUNDLE`) apply to deposits only.

## [0.1.0] - 2026-11-06

### Added

- `init_publishing(app, ...)`: publishing datasets and models to Zenodo under the
  user's own account, through a host-supplied artefact provider and secret store,
  with a host feature gate (on by default), and the HTTP API in
  `docs/openapi.yaml`: config, a write-only token, the user's artefacts, a card
  draft (template, or the host's drafter), preview, publish and the registry.
- Publishing requires the license, rights and personal data attestation, the
  host's required fields, an approved card, the training Dataset's DOI for a
  Model, and a passing round trip for a Model. Open, restricted and
  metadata-only access.
- Each deposit carries DataCite metadata, RO-Crate metadata, the card, legal
  fields and label provenance.
- The `publications` registry table, with an Alembic revision for hosts.
- Repository set up with its FAIR4RS metadata (CITATION.cff, codemeta.json,
  .zenodo.json), license, contributing guide and CI.

[Unreleased]: https://github.com/shashankmc/fair-publishing/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/shashankmc/fair-publishing/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/shashankmc/fair-publishing/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/shashankmc/fair-publishing/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/shashankmc/fair-publishing/releases/tag/v0.1.0
