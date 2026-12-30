"""ai-manga-translator public API."""

from .client import (
    DEFAULT_API_BASE_URL,
    AsyncMangaTranslateClient,
    MangaTranslateClient,
    MangaTranslateError,
)
from .glossary import (
    ConsistencyIssue,
    ConsistencyReport,
    GlossaryEntry,
    GlossaryValidator,
)
from .prompting import (
    AssembledPrompt,
    Bubble,
    PageContext,
    PromptAssembler,
    parse_structured_response,
)
from .tiling import Tile, TilePlanner

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_API_BASE_URL",
    "AssembledPrompt",
    "AsyncMangaTranslateClient",
    "Bubble",
    "ConsistencyIssue",
    "ConsistencyReport",
    "GlossaryEntry",
    "GlossaryValidator",
    "MangaTranslateClient",
    "MangaTranslateError",
    "PageContext",
    "PromptAssembler",
    "Tile",
    "TilePlanner",
    "__version__",
    "parse_structured_response",
]
