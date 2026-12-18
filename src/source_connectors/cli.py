import argparse
import csv
import sys

from .importers import musicbrainz_json, qobuz_json, spotify_csv
from .io import read_json, write_json


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only import of explicit music metadata exports"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    spotify = commands.add_parser("spotify-csv")
    spotify.add_argument("input")
    spotify.add_argument("--collection-id", required=True)
    spotify.add_argument("--name", required=True)
    spotify.add_argument("--expected-count", type=int)
    spotify.add_argument("--output")
    qobuz = commands.add_parser("qobuz-json")
    qobuz.add_argument("input")
    qobuz.add_argument("--collection-id")
    qobuz.add_argument("--name")
    qobuz.add_argument("--output")
    musicbrainz = commands.add_parser("musicbrainz-json")
    musicbrainz.add_argument("input")
    musicbrainz.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        if args.command == "spotify-csv":
            result = spotify_csv(
                args.input,
                collection_id=args.collection_id,
                name=args.name,
                expected_count=args.expected_count,
            )
        elif args.command == "qobuz-json":
            result = qobuz_json(
                read_json(args.input), collection_id=args.collection_id, name=args.name
            )
        else:
            result = musicbrainz_json(read_json(args.input))
        write_json(result, args.output)
        return 0
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
