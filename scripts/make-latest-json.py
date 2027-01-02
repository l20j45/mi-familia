#!/usr/bin/env python3
"""Genera el latest.json que consume el actualizador de Tauri en escritorio."""
import argparse
import datetime
import json
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--platform", default="windows-x86_64")
    ap.add_argument("--signature-file", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--notes", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--merge", action="store_true", help="conservar otras plataformas de --input")
    ap.add_argument("--input", default="", help="latest.json existente para --merge")
    args = ap.parse_args()

    signature = Path(args.signature_file).read_text(encoding="utf-8").strip()
    if not signature:
        raise SystemExit("La firma está vacía")
    version = args.version.strip().lstrip("v")
    platforms = {}
    if args.merge and args.input and Path(args.input).is_file():
        try:
            previous = json.loads(Path(args.input).read_text(encoding="utf-8"))
            if isinstance(previous.get("platforms"), dict):
                platforms = previous["platforms"]
        except Exception:
            platforms = {}
    platforms[args.platform] = {
        "signature": signature,
        "url": args.url,
    }
    notes = "\n".join(
        line.strip() for line in args.notes.replace("\r\n", "\n").split("\n") if line.strip()
    )
    payload = {
        "version": version,
        "notes": notes[:500],
        "pub_date": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "platforms": platforms,
    }
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
