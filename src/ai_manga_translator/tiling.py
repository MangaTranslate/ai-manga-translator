"""Bubble-aware manga image tiling and double-page spread planning."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    """Crop region within a manga page or vertical webtoon strip."""

    index: int
    x: int
    y: int
    width: int
    height: int
    cut_inside_bubble: bool = False


class TilePlanner:
    """Plan lossless spread splits and bubble-safe vertical tiles before OCR/translation."""

    @staticmethod
    def plan_spread_split(width: int, height: int, direction: str = "rtl") -> list[Tile]:
        """Split a double-page manga spread (aspect ratio > 1.25) into reading-ordered single pages."""
        if width <= 0 or height <= 0:
            raise ValueError("width and height must be positive integers")
        if direction not in {"rtl", "ltr"}:
            raise ValueError("direction must be 'rtl' or 'ltr'")
        if width / height < 1.25:
            return [Tile(index=0, x=0, y=0, width=width, height=height)]

        mid = width // 2
        left = Tile(index=0, x=0, y=0, width=mid, height=height)
        right = Tile(index=1, x=mid, y=0, width=width - mid, height=height)
        ordered = [right, left] if direction == "rtl" else [left, right]
        return [Tile(index=i, x=t.x, y=t.y, width=t.width, height=t.height) for i, t in enumerate(ordered)]

    @staticmethod
    def plan_tiles(
        width: int,
        height: int,
        max_tile_height: int = 2048,
        min_tile_height: int = 900,
        bubble_boxes: Sequence[tuple[float, float, float, float]] = (),
        bubble_padding: int = 16,
    ) -> list[Tile]:
        """Split tall webtoon/manhwa strips into vertical tiles while avoiding speech bubbles."""
        if width <= 0 or height <= 0:
            raise ValueError("width and height must be positive integers")
        if max_tile_height <= 0 or min_tile_height <= 0 or min_tile_height > max_tile_height:
            raise ValueError("Invalid tile height bounds")
        if height <= max_tile_height:
            return [Tile(index=0, x=0, y=0, width=width, height=height)]

        protected = [
            (max(0.0, b[1] - bubble_padding), min(float(height), b[1] + b[3] + bubble_padding))
            for b in bubble_boxes
        ]

        def penalty(y: int, target_y: int) -> tuple[int, float]:
            hits = sum(1 for a, b in protected if a < y < b)
            return hits, abs(target_y - y) * 0.01

        tiles: list[Tile] = []
        cursor = 0
        idx = 0
        while cursor < height:
            rem = height - cursor
            if rem <= max_tile_height:
                tiles.append(Tile(index=idx, x=0, y=cursor, width=width, height=rem))
                break
            low = cursor + min_tile_height
            high = min(height - 1, cursor + max_tile_height)
            target_y = min(high, cursor + int(max_tile_height * 0.9))

            candidates = list(range(low, high + 1, 8))
            for a, b in protected:
                for edge in (int(a), int(b) + 1):
                    if low <= edge <= high:
                        candidates.append(edge)

            best_y = high
            best_score = penalty(high, target_y)
            for y in candidates:
                sc = penalty(y, target_y)
                if sc < best_score:
                    best_score = sc
                    best_y = y

            tiles.append(
                Tile(
                    index=idx,
                    x=0,
                    y=cursor,
                    width=width,
                    height=best_y - cursor,
                    cut_inside_bubble=best_score[0] > 0,
                )
            )
            cursor = best_y
            idx += 1

        return tiles
