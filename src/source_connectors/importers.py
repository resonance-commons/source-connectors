"""Explicit local exports become provider observations; nothing is downloaded."""

import csv
import math
import re
from pathlib import Path
from urllib.parse import urlsplit


def _duration(value, *, milliseconds=False):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("Invalid duration")
    try:
        result = float(value) / (1000 if milliseconds else 1)
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid duration") from error
    if not math.isfinite(result) or result <= 0:
        raise ValueError("Duration must be positive and finite")
    return result


def _isrc(value):
    normalized = re.sub(r"[\s-]", "", value or "").upper()
    return normalized if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{7}", normalized) else None


def _collection(provider, collection_id, name, items, expected, warnings=None):
    if (
        not isinstance(collection_id, str)
        or not collection_id
        or not isinstance(name, str)
        or not name
    ):
        raise ValueError("A collection_id and name are required")
    if isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
        raise ValueError("expected_count must be a nonnegative integer")
    return {
        "schema_version": "1.0.0",
        "provider": provider,
        "collection_id": collection_id,
        "name": name,
        "expected_count": expected,
        "items": items,
        "status": "inventoried" if len(items) == expected else "metadata_incomplete",
        "warnings": warnings or [],
    }


def spotify_csv(path, *, collection_id, name, expected_count=None):
    """Read an Exportify CSV, preserving every exported row and unknown entries."""
    path = Path(path)
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("CSV exceeds 64 MiB")
    items, warnings = [], []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        required = {"Track URI", "Track Name", "Artist Name(s)", "Track Duration (ms)"}
        if not reader.fieldnames or not required <= set(reader.fieldnames):
            raise ValueError("Expected an Exportify track CSV with URI, name, artists and duration")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("Duplicate CSV column names")
        for position, row in enumerate(reader, 1):
            if None in row:
                raise ValueError(f"CSV row {position} has unexpected fields")
            uri = (row.get("Track URI") or "").strip()
            if not uri:
                items.append({"position": position, "track": None})
                continue
            matched = re.fullmatch(r"spotify:track:([A-Za-z0-9]{22})", uri)
            local = uri.startswith("spotify:local:")
            if not matched and not local:
                raise ValueError(f"CSV row {position} has an unsupported track URI")
            title, artist_text = (
                (row.get("Track Name") or "").strip(),
                (row.get("Artist Name(s)") or "").strip(),
            )
            if not title or not artist_text:
                items.append(
                    {
                        "position": position,
                        "track": None,
                        "provider_id": matched[1] if matched else uri,
                        "metadata_error": "Missing title or artist metadata",
                    }
                )
                continue
            names = artist_text.split(", ")
            uris = (row.get("Artist URI(s)") or "").split(", ")
            if len(names) != len(uris) or not uris[0]:
                names = [artist_text]
                if ", " in artist_text:
                    warnings.append(
                        f"Artist boundaries are ambiguous at position {position}; original text preserved"
                    )
            track = {
                "schema_version": "1.0.0",
                "provider": "spotify",
                "provider_id": matched[1] if matched else uri,
                "title": title,
                "artists": names,
                "artists_text": artist_text,
                "album": (row.get("Album Name") or "").strip() or None,
                "duration_seconds": _duration(row.get("Track Duration (ms)"), milliseconds=True),
                "isrc": _isrc(row.get("ISRC")),
                "version": None,
                "available": None,
                "is_local": local,
                "uri": uri,
            }
            preview = row.get("Track Preview URL") or ""
            parsed = urlsplit(preview)
            if (
                parsed.scheme == "https"
                and parsed.hostname
                and not parsed.username
                and not parsed.password
            ):
                track["preview_url"] = preview
            items.append(
                {"position": position, "track": track, "added_at": row.get("Added At") or None}
            )
    expected = len(items) if expected_count is None else expected_count
    return _collection("spotify", collection_id, name, items, expected, warnings)


def qobuz_json(document, *, collection_id=None, name=None):
    """Normalize one saved album/get or playlist/get response, including partial pages."""
    if not isinstance(document, dict) or not isinstance(document.get("tracks"), dict):
        raise ValueError("Expected a Qobuz album/playlist response with a tracks object")
    page = document["tracks"]
    tracks = page.get("items")
    if not isinstance(tracks, list):
        raise ValueError("Qobuz tracks.items must be a list")
    identifier = collection_id if collection_id is not None else document.get("id")
    if isinstance(identifier, bool) or identifier is None:
        raise ValueError("Missing Qobuz collection id")
    title = name or document.get("title") or document.get("name")
    offset = page.get("offset", 0)
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("Invalid Qobuz page offset")
    items = []
    for index, item in enumerate(tracks, offset + 1):
        if item is None:
            items.append({"position": index, "track": None})
            continue
        if not isinstance(item, dict):
            raise ValueError("Invalid Qobuz track")
        tid = item.get("id")
        if isinstance(tid, bool) or tid is None:
            raise ValueError("Missing Qobuz track id")
        album = item.get("album") or document
        if not isinstance(album, dict):
            raise ValueError("Qobuz album must be an object")
        performer = item.get("performer") or item.get("artist") or album.get("artist") or {}
        artist = performer.get("name") if isinstance(performer, dict) else None
        artists = (
            [artist]
            if artist
            else [
                a.get("name")
                for a in item.get("artists", [])
                if isinstance(a, dict) and a.get("name")
            ]
        )
        track_title = item.get("title")
        if (
            not isinstance(track_title, str)
            or not track_title.strip()
            or not artists
            or any(not isinstance(a, str) or not a.strip() for a in artists)
        ):
            items.append(
                {
                    "position": index,
                    "track": None,
                    "provider_id": str(tid),
                    "metadata_error": "Missing title or artist metadata",
                }
            )
            continue
        rights = item.get("rights") or {}
        if not isinstance(rights, dict):
            raise ValueError("Qobuz rights must be an object")
        availability = item.get("streamable", rights.get("streamable"))
        if availability is not None and not isinstance(availability, bool):
            raise ValueError("Qobuz streamable must be boolean or null")
        if item.get("version") is not None and not isinstance(item["version"], str):
            raise ValueError("Qobuz version must be a string or null")
        track = {
            "schema_version": "1.0.0",
            "provider": "qobuz",
            "provider_id": str(tid),
            "title": track_title.strip(),
            "artists": artists,
            "album": album.get("title") or None,
            "duration_seconds": _duration(item.get("duration")),
            "isrc": _isrc(item.get("isrc")),
            "version": item.get("version") or None,
            "available": availability,
        }
        items.append({"position": index, "track": track})
    expected = page.get("total", document.get("tracks_count", len(items)))
    result = _collection("qobuz", str(identifier), title, items, expected)
    if offset or page.get("next"):
        result["status"] = "metadata_incomplete"
        result["warnings"].append("Partial Qobuz page; fetch/export remaining pages explicitly")
    return result


def musicbrainz_json(document):
    """Normalize an explicitly saved MusicBrainz recording response."""
    if (
        not isinstance(document, dict)
        or not isinstance(document.get("id"), str)
        or not document["id"]
        or not isinstance(document.get("title"), str)
        or not document["title"]
    ):
        raise ValueError("Expected a MusicBrainz recording object")
    credits = document.get("artist-credit") or []
    artists = [
        credit.get("name") or (credit.get("artist") or {}).get("name")
        for credit in credits
        if isinstance(credit, dict)
    ]
    artists = [a for a in artists if isinstance(a, str) and a]
    if not artists:
        raise ValueError("MusicBrainz recording has no artist credit")
    releases = document.get("releases") or []
    if not isinstance(releases, list) or any(not isinstance(r, dict) for r in releases):
        raise ValueError("MusicBrainz releases must be objects")
    return {
        "schema_version": "1.0.0",
        "provider": "musicbrainz",
        "provider_id": str(document["id"]),
        "title": document["title"],
        "artists": artists,
        "album": releases[0].get("title") if releases else None,
        "duration_seconds": _duration(document.get("length"), milliseconds=True),
        "isrc": next((i for i in map(_isrc, document.get("isrcs") or []) if i), None),
        "version": document.get("disambiguation") or None,
        "available": None,
    }
