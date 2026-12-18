import csv

import pytest

from source_connectors import musicbrainz_json, qobuz_json, spotify_csv
from source_connectors.cli import main
from source_connectors.io import read_json


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "Track URI",
                "Track Name",
                "Artist Name(s)",
                "Artist URI(s)",
                "Track Duration (ms)",
                "ISRC",
                "Album Name",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def test_spotify_rows_nulls_ambiguous_artists_and_milliseconds(tmp_path):
    path = tmp_path / "export.csv"
    write_csv(
        path,
        [
            {
                "Track URI": "spotify:track:" + "a" * 22,
                "Track Name": "Synthetic Track",
                "Artist Name(s)": "Fixture, Ensemble",
                "Artist URI(s)": "spotify:artist:one",
                "Track Duration (ms)": "123500",
                "ISRC": "fr-abc-24-00001",
            },
            {},
        ],
    )
    result = spotify_csv(path, collection_id="liked", name="Synthetic likes", expected_count=3)
    assert result["status"] == "metadata_incomplete"
    assert result["items"][1] == {"position": 2, "track": None}
    track = result["items"][0]["track"]
    assert track["duration_seconds"] == 123.5
    assert track["artists"] == ["Fixture, Ensemble"]
    assert track["available"] is None and track["isrc"] == "FRABC2400001"
    assert result["warnings"]


def test_spotify_local_is_metadata_not_file_access(tmp_path):
    path = tmp_path / "export.csv"
    write_csv(
        path,
        [
            {
                "Track URI": "spotify:local:Artist:Album:Track:120",
                "Track Name": "Synthetic",
                "Artist Name(s)": "Fixture",
                "Track Duration (ms)": "120000",
            }
        ],
    )
    assert spotify_csv(path, collection_id="c", name="C")["items"][0]["track"]["is_local"] is True


def test_qobuz_album_parent_metadata_and_nulls():
    result = qobuz_json(
        {
            "id": "synthetic-album",
            "title": "Synthetic Album",
            "artist": {"name": "Fixture"},
            "tracks": {
                "items": [{"id": 1, "title": "Track", "duration": 180, "streamable": False}, None],
                "total": 2,
            },
        }
    )
    track = result["items"][0]["track"]
    assert track["album"] == "Synthetic Album" and track["artists"] == ["Fixture"]
    assert track["available"] is False and track["isrc"] is None
    assert result["items"][1]["track"] is None


def test_qobuz_partial_page_preserves_offset():
    result = qobuz_json(
        {"id": 1, "name": "Playlist", "tracks": {"offset": 100, "items": [None], "total": 200}}
    )
    assert result["items"][0]["position"] == 101
    assert result["status"] == "metadata_incomplete"


def test_invalid_duration_and_duplicate_headers_rejected(tmp_path):
    path = tmp_path / "export.csv"
    write_csv(
        path,
        [
            {
                "Track URI": "spotify:track:" + "a" * 22,
                "Track Name": "Track",
                "Artist Name(s)": "Fixture",
                "Track Duration (ms)": "NaN",
            }
        ],
    )
    with pytest.raises(ValueError, match="finite"):
        spotify_csv(path, collection_id="c", name="C")
    path.write_text("Track URI,Track Name,Artist Name(s),Track Duration (ms),Track Name\n")
    with pytest.raises(ValueError, match="Duplicate"):
        spotify_csv(path, collection_id="c", name="C")


def test_musicbrainz_preserves_unknown_availability():
    track = musicbrainz_json(
        {
            "id": "synthetic-id",
            "title": "Track",
            "length": 100000,
            "artist-credit": [{"artist": {"name": "Fixture"}}],
            "isrcs": [],
        }
    )
    assert track["duration_seconds"] == 100
    assert track["available"] is None and track["isrc"] is None


def test_cli_writes_collection_without_overwriting(tmp_path):
    source, output = tmp_path / "export.csv", tmp_path / "collection.json"
    write_csv(source, [])
    args = [
        "spotify-csv",
        str(source),
        "--collection-id",
        "c",
        "--name",
        "C",
        "--output",
        str(output),
    ]
    assert main(args) == 0
    assert read_json(output)["expected_count"] == 0
    assert main(args) == 2


def test_malformed_nested_provider_metadata_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="album"):
        qobuz_json(
            {"id": "a", "title": "A", "tracks": {"items": [{"id": 1, "album": "bad"}], "total": 1}}
        )
    with pytest.raises(ValueError, match="recording"):
        musicbrainz_json({"id": "a", "title": 42})
    source = tmp_path / "bad.csv"
    source.write_text('Track URI,Track Name,Artist Name(s),Track Duration (ms)\n"unterminated')
    assert main(["spotify-csv", str(source), "--collection-id", "c", "--name", "C"]) == 2
