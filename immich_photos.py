#!/usr/bin/env python3
import argparse
import os
import sys
from datetime import datetime, timezone

import requests

# ---------------------------------------------------------------------------
# Config / arguments
# ---------------------------------------------------------------------------

BATCH_SIZE = 200
REQUEST_TIMEOUT = 30


def resolve_config(args):
    url = args.url or os.environ.get("IMMICH_URL")
    api_key = args.api_key or os.environ.get("IMMICH_API_KEY")

    if not url or not api_key:
        missing = []
        if not url:
            missing.append("l'URL du serveur (--url ou IMMICH_URL)")
        if not api_key:
            missing.append("la clé API (--api-key ou IMMICH_API_KEY)")
        print("Erreur : " + " et ".join(missing) + " manquant(e).", file=sys.stderr)
        sys.exit(1)

    return url.rstrip("/"), api_key


def parse_date_arg(value, end_of_day):
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "date invalide : '%s' (attendu YYYY-MM-DD ou un datetime ISO 8601)" % value
        )

    if dt.tzinfo is None:
        if len(value) <= 10:
            if end_of_day:
                dt = dt.replace(hour=23, minute=59, second=59, microsecond=999000)
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


# ---------------------------------------------------------------------------
# Client Immich
# ---------------------------------------------------------------------------


class ImmichError(Exception):
    pass


class ImmichClient:
    def __init__(self, url, api_key):
        self.url = url
        self.session = requests.Session()
        self.session.headers.update(
            {
                "x-api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

    def _request(self, method, path, **kwargs):
        try:
            response = self.session.request(
                method, self.url + path, timeout=REQUEST_TIMEOUT, **kwargs
            )
        except requests.exceptions.RequestException as exc:
            raise ImmichError("Erreur réseau lors de l'appel à %s : %s" % (path, exc))

        if response.status_code >= 400:
            body = ""
            try:
                body = response.text
            except Exception:
                pass
            raise ImmichError(
                "Erreur HTTP %s sur %s%s"
                % (response.status_code, path, " : " + body if body else "")
            )

        if not response.content:
            return None
        return response.json()

    def search_assets(self, taken_after=None, taken_before=None, is_not_in_album=None,
                       album_ids=None, asset_type=None):
        items = []
        page = 1
        while True:
            body = {"page": page, "size": BATCH_SIZE}
            if taken_after is not None:
                body["takenAfter"] = taken_after
            if taken_before is not None:
                body["takenBefore"] = taken_before
            if is_not_in_album:
                body["isNotInAlbum"] = True
            if album_ids:
                body["albumIds"] = album_ids
            if asset_type is not None:
                body["type"] = asset_type

            data = self._request("POST", "/api/search/metadata", json=body)
            assets = data.get("assets", {}) if data else {}
            items.extend(assets.get("items", []))

            next_page = assets.get("nextPage")
            if not next_page:
                break
            page = int(next_page)

        return items

    def list_albums(self):
        return self._request("GET", "/api/albums") or []

    def find_album_by_name(self, name):
        for album in self.list_albums():
            if album.get("albumName", "").lower() == name.lower():
                return album
        return None

    def create_album(self, name):
        return self._request("POST", "/api/albums", json={"albumName": name})

    def add_assets_to_album(self, album_id, asset_ids):
        results = []
        for i in range(0, len(asset_ids), BATCH_SIZE):
            batch = asset_ids[i:i + BATCH_SIZE]
            result = self._request(
                "PUT", "/api/albums/%s/assets" % album_id, json={"ids": batch}
            )
            results.extend(result or [])
        return results


# ---------------------------------------------------------------------------
# Formatage
# ---------------------------------------------------------------------------


def asset_date(asset):
    return asset.get("fileCreatedAt") or asset.get("localDateTime") or "?"


def print_assets_table(assets):
    for index, asset in enumerate(assets, start=1):
        print(
            "%-5d %-36s %-26s %s"
            % (index, asset.get("id", "?"), asset_date(asset), asset.get("originalFileName", "?"))
        )


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------


def resolve_album_id_filter(args, client):
    if args.album:
        album = client.find_album_by_name(args.album)
        if album is None:
            print("Erreur : album introuvable : '%s'" % args.album, file=sys.stderr)
            sys.exit(1)
        return [album["id"]]
    return None


def search_with_args(args, client):
    album_ids = resolve_album_id_filter(args, client)
    return client.search_assets(
        taken_after=args.after,
        taken_before=args.before,
        is_not_in_album=args.not_in_album,
        album_ids=album_ids,
        asset_type=args.type,
    )


def cmd_search(args, client):
    assets = search_with_args(args, client)
    print_assets_table(assets)
    print("\nTotal : %d asset(s) trouvé(s)" % len(assets))


def cmd_add_to_album(args, client):
    assets = search_with_args(args, client)

    if not assets:
        print("Aucun asset trouvé pour ces critères.")
        return

    print_assets_table(assets)
    print("\nTotal : %d asset(s) trouvé(s)" % len(assets))

    if args.dry_run:
        print(
            "\nDry-run : %d asset(s) seraient ajouté(s) à l'album '%s'"
            % (len(assets), args.target_album)
        )
        return

    if not args.yes:
        answer = input(
            "\nAjouter ces %d asset(s) à l'album '%s' ? [y/N] " % (len(assets), args.target_album)
        )
        if answer.strip().lower() not in ("y", "yes", "o", "oui"):
            print("Annulé.")
            return

    album = client.find_album_by_name(args.target_album)
    if album is None:
        if not args.create:
            print(
                "Erreur : album '%s' introuvable (utilisez --create pour le créer)."
                % args.target_album,
                file=sys.stderr,
            )
            sys.exit(1)
        album = client.create_album(args.target_album)
        print("Album '%s' créé (id=%s)" % (args.target_album, album["id"]))

    asset_ids = [asset["id"] for asset in assets]
    results = client.add_assets_to_album(album["id"], asset_ids)

    added = sum(1 for r in results if r.get("success"))
    duplicates = sum(1 for r in results if not r.get("success") and r.get("error") == "duplicate")
    failed = [r for r in results if not r.get("success") and r.get("error") != "duplicate"]

    print("\nRésumé :")
    print("  Ajoutés avec succès : %d" % added)
    print("  Déjà présents (doublons) : %d" % duplicates)
    print("  Échecs : %d" % len(failed))
    if failed:
        for r in failed:
            print("    - %s : %s" % (r.get("id", "?"), r.get("error", "erreur inconnue")))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser():
    filter_parser = argparse.ArgumentParser(add_help=False)
    filter_parser.add_argument(
        "--after", type=lambda v: parse_date_arg(v, end_of_day=False),
        help="Date/heure de début (YYYY-MM-DD ou ISO 8601)",
    )
    filter_parser.add_argument(
        "--before", type=lambda v: parse_date_arg(v, end_of_day=True),
        help="Date/heure de fin (YYYY-MM-DD ou ISO 8601)",
    )
    album_group = filter_parser.add_mutually_exclusive_group()
    album_group.add_argument(
        "--not-in-album", action="store_true", help="Ne garder que les assets sans album"
    )
    album_group.add_argument(
        "--album", help="Restreindre la recherche aux assets de cet album"
    )
    filter_parser.add_argument("--type", choices=["IMAGE", "VIDEO"], help="Type d'asset")

    parser = argparse.ArgumentParser(
        description="CLI pour interroger et gérer les albums Immich"
    )
    parser.add_argument("--url", help="URL du serveur Immich (surcharge IMMICH_URL)")
    parser.add_argument("--api-key", help="Clé API Immich (surcharge IMMICH_API_KEY)")

    subparsers = parser.add_subparsers(dest="command", required=True)

    search_parser = subparsers.add_parser(
        "search", parents=[filter_parser], help="Rechercher des assets"
    )
    search_parser.set_defaults(func=cmd_search)

    add_parser = subparsers.add_parser(
        "add-to-album", parents=[filter_parser], help="Ajouter des assets à un album"
    )
    add_parser.add_argument("--target-album", required=True, help="Nom de l'album cible")
    add_parser.add_argument(
        "--create", action="store_true", help="Créer l'album s'il n'existe pas"
    )
    add_parser.add_argument(
        "-y", "--yes", action="store_true", help="Ne pas demander de confirmation"
    )
    add_parser.add_argument(
        "--dry-run", action="store_true", help="Simuler sans appeler l'API d'ajout"
    )
    add_parser.set_defaults(func=cmd_add_to_album)

    return parser


def validate_filters(args):
    if not (args.after or args.before or args.not_in_album or args.album):
        print(
            "Erreur : spécifiez au moins un filtre (date et/ou album)",
            file=sys.stderr,
        )
        sys.exit(1)


def main():
    parser = build_parser()
    args = parser.parse_args()

    validate_filters(args)
    url, api_key = resolve_config(args)
    client = ImmichClient(url, api_key)

    try:
        args.func(args, client)
    except ImmichError as exc:
        print("Erreur : %s" % exc, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
