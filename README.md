# Source Connectors

Read-only import of explicit music metadata exports for [Resonance Commons](https://github.com/resonance-commons). Python 3.12+, AGPL-3.0-or-later code, and no runtime dependencies.

This first release reads **Exportify Spotify CSV**, saved **Qobuz album/playlist JSON**, and saved **MusicBrainz recording JSON**. It makes no network requests, reads no browser/native sessions and requires no account credentials. It does not promise full-track Spotify access or export platform audio. Metadata and recordings retain their upstream terms; only code and synthetic fixtures belong in this repository.

## Quick start

```sh
uv sync --locked --dev
mkdir -p private
uv run --locked source-connectors spotify-csv examples/spotify.csv --collection-id demo --name "Synthetic collection" --output private/spotify.json
uv run --locked source-connectors qobuz-json examples/qobuz.json --output private/qobuz.json
```

Both outputs follow the versioned collection contract and can be passed to `music-catalog import`. Example identifiers and metadata are synthetic; they do not represent playable audio.

## API

```python
from source_connectors import spotify_csv, qobuz_json, musicbrainz_json

collection = spotify_csv("export.csv", collection_id="my-playlist", name="My playlist",
                         expected_count=100)
collection = qobuz_json(saved_response)
observation = musicbrainz_json(saved_recording)
```

## Import behavior

`spotify-csv INPUT --collection-id ID --name NAME [--expected-count N] [--output FILE]` accepts Exportify's basic track export. Milliseconds become seconds. Every exported row keeps its position; blank URI rows remain null. Local Spotify URIs remain opaque metadata references and are never opened. Artist text containing ambiguous comma boundaries is preserved intact with a warning. Availability is null because a CSV does not prove current playback rights. HTTPS preview metadata may be preserved but is never downloaded.

An exporter may omit an unavailable entry entirely. `--expected-count` reveals a count discrepancy; CSV alone cannot recover the omitted position. The importer does not invent a placeholder at an arbitrary position.

`qobuz-json INPUT [--collection-id ID] [--name NAME] [--output FILE]` accepts saved `album/get` or `playlist/get` response shapes with `tracks.items`. Parent album/artist metadata is inherited where appropriate. Null tracks, missing identity metadata and known unavailable rights remain explicit. Page offsets are retained. Partial pages or expected-count discrepancies produce `metadata_incomplete`; this command does not silently fetch more pages.

`musicbrainz-json INPUT [--output FILE]` accepts a saved recording object and emits one provider observation. Availability remains unknown. The original metadata must have been obtained in accordance with the source's terms.

Outputs refuse existing files and symlinks and are published atomically. Errors go to stderr with exit status 2; stdout contains JSON only. Files are bounded to 64 MiB. Duplicate JSON keys/CSV columns, unsupported URIs and invalid/nonfinite durations are rejected. Unknown durations and ISRCs remain null.

Live authenticated clients, OAuth orchestration and automatic audio acquisition are outside this release's scope. The import functions are complete offline entry points, not fake API clients. Catalog identity policy belongs in `music-catalog`; analysis belongs in `audio-analysis` and `library-pipeline`.

## Contribute and verify

Read [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) and [contracts](docs/contracts.md). Substantial initial implementation was AI-assisted.

```sh
uv sync --locked --dev
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
uv build --wheel
```

Tests cover synthetic CSV/JSON imports, unknown values, null entries, offset/count discrepancies, malformed data and no-overwrite output. No real account, network service or copyrighted audio is needed.
