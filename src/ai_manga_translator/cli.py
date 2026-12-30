"""Command-line interface for ai-manga-translator."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .client import MangaTranslateClient
from .glossary import GlossaryEntry, GlossaryValidator
from .prompting import Bubble, PageContext, PromptAssembler
from .tiling import TilePlanner


def _load_json(path: str) -> object:
    if path == "-":
        return json.load(sys.stdin)
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-manga-translator",
        description="Cross-page manga translation prompt assembler, glossary validator, tile planner, and API v3 CLI.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_prompt = sub.add_parser("assemble-prompt", help="Assemble a token-budgeted cross-page prompt from JSON.")
    p_prompt.add_argument("input_json", help="Path to chapter JSON file (or '-' for stdin).")
    p_prompt.add_argument("--source", default="ja")
    p_prompt.add_argument("--target", default="en")
    p_prompt.add_argument("--honorifics", choices=("preserve", "localize", "strip"), default="preserve")

    p_gloss = sub.add_parser("check-glossary", help="Audit translated bubbles for glossary and honorific consistency.")
    p_gloss.add_argument("input_json", help="Path to JSON containing 'glossary' and 'pairs'.")
    p_gloss.add_argument("--honorifics", choices=("preserve", "localize", "strip"), default="preserve")

    p_tile = sub.add_parser("plan-tiles", help="Plan bubble-safe vertical tiles or double-page spread splits.")
    p_tile.add_argument("--width", type=int, required=True)
    p_tile.add_argument("--height", type=int, required=True)
    p_tile.add_argument("--max-tile-height", type=int, default=2048)
    p_tile.add_argument(
        "--spread",
        action="store_true",
        help="Plan a double-page spread split instead of vertical tiling.",
    )
    p_tile.add_argument("--direction", choices=("rtl", "ltr"), default="rtl")

    p_tr = sub.add_parser("translate", help="Submit an image translation request (or inspect offline with --dry-run).")
    p_tr.add_argument("--image-url", required=True)
    p_tr.add_argument("--source", default="auto")
    p_tr.add_argument("--target", required=True)
    p_tr.add_argument("--direction", choices=("rtl", "ltr", "ttb"), default="rtl")
    p_tr.add_argument("--dry-run", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    if args.command == "assemble-prompt":
        data = _load_json(args.input_json)
        assert isinstance(data, dict)
        prev = [
            PageContext(
                page_number=int(p["page_number"]),
                bubbles=tuple(
                    Bubble(
                        bubble_id=str(b["bubble_id"]),
                        text=str(b["text"]),
                        speaker=b.get("speaker"),
                        kind=str(b.get("kind", "dialogue")),
                        translated_text=b.get("translated_text"),
                    )
                    for b in p.get("bubbles", [])
                ),
            )
            for p in data.get("previous_pages", [])
        ]
        cur_raw = data["current_page"]
        cur = PageContext(
            page_number=int(cur_raw["page_number"]),
            bubbles=tuple(
                Bubble(
                    bubble_id=str(b["bubble_id"]),
                    text=str(b["text"]),
                    speaker=b.get("speaker"),
                    kind=str(b.get("kind", "dialogue")),
                )
                for b in cur_raw.get("bubbles", [])
            ),
        )
        glossary = [(str(k), str(v)) for k, v in dict(data.get("glossary", {})).items()]
        assembler = PromptAssembler(
            source_lang=args.source, target_lang=args.target, honorific_policy=args.honorifics
        )
        assembled = assembler.assemble(cur, previous_pages=prev, glossary=glossary)
        print(json.dumps(asdict(assembled), ensure_ascii=False, indent=2))
        return 0

    if args.command == "check-glossary":
        data = _load_json(args.input_json)
        assert isinstance(data, dict)
        entries = [
            GlossaryEntry(
                source_term=str(e["source_term"]),
                target_term=str(e["target_term"]),
                aliases=tuple(e.get("aliases", ())),
            )
            for e in data.get("glossary", [])
        ]
        validator = GlossaryValidator(entries=entries, honorific_policy=args.honorifics)
        report = validator.validate(data.get("pairs", []))
        out = asdict(report)
        out["term_coverage"] = report.term_coverage
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if report.passed else 1

    if args.command == "plan-tiles":
        if args.spread:
            tiles = TilePlanner.plan_spread_split(args.width, args.height, direction=args.direction)
        else:
            tiles = TilePlanner.plan_tiles(args.width, args.height, max_tile_height=args.max_tile_height)
        print(json.dumps([asdict(t) for t in tiles], indent=2))
        return 0

    if args.command == "translate":
        client = MangaTranslateClient()
        payload = client.build_translation_payload(
            image_url=args.image_url,
            source_lang=args.source,
            target_lang=args.target,
            direction=args.direction,
        )
        if args.dry_run:
            preview = {"dry_run": True, "endpoint": f"{client.base_url}/translate", "payload": payload}
            print(json.dumps(preview, indent=2))
            return 0
        if not client.api_key:
            print("Error: MANGA_API_KEY is not set. Pass --dry-run to preview offline.", file=sys.stderr)
            return 2
        res = client.submit_translation(
            image_url=args.image_url,
            source_lang=args.source,
            target_lang=args.target,
            direction=args.direction,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
