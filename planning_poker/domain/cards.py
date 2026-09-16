from __future__ import annotations

from typing import List, Optional, Tuple


class Deck:
    """The Fibonacci estimation deck and its neighbourhood rules."""

    UNSURE = "?"
    CARDS: List[str] = ["0", "1", "2", "3", "5", "8", "13", "21",
                        "34", "55", "89", UNSURE]

    @classmethod
    def numeric(cls) -> List[str]:
        return [c for c in cls.CARDS if c != cls.UNSURE]

    @classmethod
    def is_valid(cls, value: Optional[str]) -> bool:
        return value in cls.CARDS

    @classmethod
    def are_adjacent(cls, a: str, b: str) -> bool:
        """True when a and b are neighbours in the deck ('?' never is)."""
        if a == cls.UNSURE or b == cls.UNSURE or a == b:
            return False
        numeric = cls.numeric()
        try:
            return abs(numeric.index(a) - numeric.index(b)) == 1
        except ValueError:
            return False

    @classmethod
    def ordered_pair(cls, a: str, b: str) -> Tuple[str, str]:
        numeric = cls.numeric()
        return tuple(sorted((a, b), key=numeric.index))  # type: ignore[return-value]
