# ai-manga-translator

Zero-dependency Python SDK and CLI for AI manga and manhwa translation workflows — maintained by **MangaTranslate** ([mangatranslate.com](https://www.mangatranslate.com/ai-manga-translator/), operated by Ficory LLC).

## Capabilities

- **Cross-Page Context Prompt Assembler (`PromptAssembler`, `parse_structured_response`)**: Builds deterministic, token-budgeted chapter prompts that retain prior-page dialogue context, character glossary tables, and structured JSON output validation across speech bubbles.
- **Character Glossary & Honorific Consistency Validator (`GlossaryValidator`)**: Audits translated bubbles against character glossaries, Japanese/Korean honorific policies (`preserve` / `localize` / `strip` for `-san`, `-kun`, `-chan`, `-senpai`, `oppa`, `hyung`, `sunbae`, etc.), and LLM artifact/placeholder leaks.
- **Bubble-Aware Tile & Spread Planner (`TilePlanner`)**: Splits double-page manga spreads in RTL or LTR reading order and computes lossless vertical tile cuts for tall Korean webtoons without slicing across speech bubbles.
- **Sync & Async MangaTranslate API v3 Client (`MangaTranslateClient`, `AsyncMangaTranslateClient`)**: Standard-library client with injectable transport for offline testing.

## Installation

```bash
pip install ai-manga-translator
```

## Quick Start

```python
from ai_manga_translator import (
    Bubble,
    GlossaryEntry,
    GlossaryValidator,
    PageContext,
    PromptAssembler,
    TilePlanner,
)

# 1. Assemble a cross-page prompt with glossary + bounded history
assembler = PromptAssembler(source_lang="ja", target_lang="en", honorific_policy="preserve")
prompt = assembler.assemble(
    current_page=PageContext(page_number=2, bubbles=(Bubble("b1", "黒曜学院へ急ごう。"),)),
    glossary=[("黒曜学院", "Obsidian Academy")],
)

# 2. Validate chapter consistency
validator = GlossaryValidator(
    entries=[GlossaryEntry(source_term="黒曜学院", target_term="Obsidian Academy")],
    honorific_policy="preserve",
)
report = validator.validate([{"bubble_id": "b1", "source": "黒曜学院へ急ごう。", "target": "Let's hurry to Obsidian Academy!"}])
assert report.passed and report.term_coverage == 1.0

# 3. Split a double-page RTL spread or long webtoon strip
pages = TilePlanner.plan_spread_split(width=2400, height=1600, direction="rtl")
```

## CLI Usage

```bash
ai-manga-translator --help
ai-manga-translator check-glossary chapter_audit.json --honorifics preserve
ai-manga-translator plan-tiles --width 2400 --height 1600 --spread --direction rtl
ai-manga-translator translate --image-url https://example.org/page1.png --target en --dry-run
```

## Links & License

- Product & Web App: [https://www.mangatranslate.com/ai-manga-translator/](https://www.mangatranslate.com/ai-manga-translator/)
- Developer Docs & REST API v3: [https://www.mangatranslate.com/developers/](https://www.mangatranslate.com/developers/)
- Authors: Ethan Lin, Kely Jian, Richard Long (Ficory LLC · `hello@mangatranslate.com`)
- License: [MIT](./LICENSE)
