from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from ai_manga_translator import (
    AsyncMangaTranslateClient,
    Bubble,
    GlossaryEntry,
    GlossaryValidator,
    MangaTranslateClient,
    MangaTranslateError,
    PageContext,
    PromptAssembler,
    TilePlanner,
    parse_structured_response,
)
from ai_manga_translator.cli import main as cli_main


def test_prompt_assembler_respects_history_budget_and_glossary() -> None:
    prev = [
        PageContext(
            page_number=1,
            bubbles=(
                Bubble("p1_b1", "蒼井先輩、待って！", speaker="Rin", translated_text="Aoi-senpai, wait!"),
                Bubble("p1_b2", "遅れるよ！", speaker="Aoi", translated_text="We'll be late!"),
            ),
        )
    ]
    cur = PageContext(
        page_number=2,
        bubbles=(
            Bubble("p2_b1", "黒曜学院へ急ごう。", speaker="Aoi"),
            Bubble("p2_b2", "うん！", speaker="Rin"),
        ),
    )
    assembler = PromptAssembler(source_lang="ja", target_lang="en", max_history_turns=1, honorific_policy="preserve")
    assembled = assembler.assemble(cur, previous_pages=prev, glossary=[("黒曜学院", "Obsidian Academy")])

    assert assembled.expected_ids == ("p2_b1", "p2_b2")
    assert assembled.included_history_count == 1
    assert assembled.truncated_history_count == 1
    assert "Obsidian Academy" in assembled.user_prompt
    assert "P1/p1_b2" in assembled.user_prompt
    assert "P1/p1_b1" not in assembled.user_prompt
    assert assembled.estimated_tokens > 20


def test_parse_structured_response_extracts_fenced_json_and_checks_missing_ids() -> None:
    raw = '```json\n{"p2_b1": "Let us hurry to Obsidian Academy.", "p2_b2": "Yeah!"}\n```'
    parsed = parse_structured_response(raw, ["p2_b1", "p2_b2"])
    assert parsed["p2_b1"] == "Let us hurry to Obsidian Academy."
    assert parsed["p2_b2"] == "Yeah!"

    with pytest.raises(ValueError, match="Missing bubble_id"):
        parse_structured_response('{"p2_b1": "Only one"}', ["p2_b1", "p2_b2"])


def test_glossary_validator_checks_terms_honorifics_and_artifacts() -> None:
    entries = [
        GlossaryEntry(source_term="黒曜学院", target_term="Obsidian Academy"),
        GlossaryEntry(source_term="蒼井", target_term="Aoi"),
    ]
    validator_keep = GlossaryValidator(entries=entries, honorific_policy="preserve")
    report_ok = validator_keep.validate(
        [
            {"bubble_id": "b1", "source": "蒼井先輩、黒曜学院へ！", "target": "Aoi-senpai, to Obsidian Academy!"},
        ]
    )
    assert report_ok.passed is True
    assert report_ok.term_coverage == 1.0
    assert report_ok.issues == ()

    report_bad = validator_keep.validate(
        [
            {"bubble_id": "b1", "source": "蒼井先輩、黒曜学院へ！", "target": "Aoi, let's go to the school! TODO"},
        ]
    )
    assert report_bad.passed is False
    codes = {i.code for i in report_bad.issues}
    assert "MISSING_GLOSSARY_TERM" in codes
    assert "HONORIFIC_DROPPED" in codes
    assert "ARTIFACT_LEAK" in codes

    validator_strip = GlossaryValidator(entries=entries, honorific_policy="strip")
    report_strip = validator_strip.validate(
        [{"bubble_id": "b2", "source": "蒼井さん", "target": "Aoi-san, hello!"}]
    )
    assert any(i.code == "HONORIFIC_LEAKED" for i in report_strip.issues)


def test_tile_planner_spread_and_bubble_safe_webtoon_tiling() -> None:
    rtl_pages = TilePlanner.plan_spread_split(2400, 1600, direction="rtl")
    assert len(rtl_pages) == 2
    assert rtl_pages[0].x == 1200  # Right page first in Japanese manga RTL
    assert rtl_pages[1].x == 0

    ltr_pages = TilePlanner.plan_spread_split(2400, 1600, direction="ltr")
    assert ltr_pages[0].x == 0

    bubbles = [(100.0, 1950.0, 400.0, 220.0), (120.0, 3900.0, 380.0, 240.0)]
    tiles = TilePlanner.plan_tiles(800, 6000, max_tile_height=2048, min_tile_height=900, bubble_boxes=bubbles)
    assert tiles[0].y == 0
    assert tiles[-1].y + tiles[-1].height == 6000
    assert all(not t.cut_inside_bubble for t in tiles)
    for t in tiles:
        cut_y = t.y + t.height
        if cut_y < 6000:
            for _, by, _, bh in bubbles:
                assert not (by < cut_y < by + bh)


def test_async_and_sync_client_with_injected_transport() -> None:
    recorded: list[tuple[str, str]] = []

    def mock_transport(
        method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        recorded.append((method, url))
        if method == "POST":
            return 200, json.dumps({"task_id": "job_123", "status": "queued"}).encode("utf-8")
        return 404, json.dumps({"error": "not_found"}).encode("utf-8")

    client = AsyncMangaTranslateClient(api_key="demo", transport=mock_transport)
    res = asyncio.run(client.submit_translation(image_url="https://example.org/p.png", target_lang="en"))
    assert res["task_id"] == "job_123"
    assert recorded[0] == ("POST", "https://www.mangatranslate.com/api/v3/translate")

    sync_client = MangaTranslateClient(api_key="demo", transport=mock_transport)
    with pytest.raises(MangaTranslateError) as exc:
        sync_client.get_task_status("missing")
    assert exc.value.status == 404


def test_client_rejects_file_scheme_and_oversized_response() -> None:
    with pytest.raises(ValueError, match="http:// and https://"):
        MangaTranslateClient(base_url="file:///etc/passwd")

    def oversized_transport(
        method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        return 200, b"x" * 2048

    client = MangaTranslateClient(api_key="demo", max_response_bytes=512, transport=oversized_transport)
    with pytest.raises(MangaTranslateError, match="exceeded maximum allowed size"):
        client.get_task_status("tsk_big")


def test_cli_subcommands_offline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gloss_file = tmp_path / "gloss.json"
    gloss_file.write_text(
        json.dumps(
            {
                "glossary": [{"source_term": "黒曜学院", "target_term": "Obsidian Academy"}],
                "pairs": [{"bubble_id": "b1", "source": "黒曜学院", "target": "Obsidian Academy"}],
            }
        ),
        encoding="utf-8",
    )
    rc = cli_main(["check-glossary", str(gloss_file)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["passed"] is True
    assert out["term_coverage"] == 1.0

    rc2 = cli_main(["plan-tiles", "--width", "2400", "--height", "1600", "--spread", "--direction", "rtl"])
    assert rc2 == 0
    tiles = json.loads(capsys.readouterr().out)
    assert len(tiles) == 2 and tiles[0]["x"] == 1200

    rc3 = cli_main(["translate", "--image-url", "https://example.org/p.png", "--target", "en", "--dry-run"])
    assert rc3 == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] is True
