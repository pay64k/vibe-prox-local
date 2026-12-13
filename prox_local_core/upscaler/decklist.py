"""Limitless-style decklist parsing and card-row normalization."""

from __future__ import annotations

import re
from dataclasses import dataclass


_CARD_LINE = re.compile(
    r"^\s*(\d+)\s+(.+?)\s+([A-Za-z0-9]{2,6}(?:-[A-Za-z0-9]{2,6})?)\s+"
    r"(\d{1,4}[A-Za-z]?)\s*$"
)
_SECTION_LINE = re.compile(r"^[^:]+:\s*\d+\s*$")
_SET_CODE_ALIASES = {"PR-SV": "SVP"}
BASIC_ENERGY_VARIANTS = {
    "HS": {
        "grass": ("HS", "115"),
        "fire": ("HS", "116"),
        "water": ("HS", "117"),
        "lightning": ("HS", "118"),
        "psychic": ("HS", "119"),
        "fighting": ("HS", "120"),
        "darkness": ("HS", "121"),
        "metal": ("HS", "122"),
    },
    "Full Bling": {
        "grass": ("FST", "283"),
        "fire": ("FST", "284"),
        "water": ("CRE", "231"),
        "lightning": ("EVS", "235"),
        "psychic": ("CRE", "232"),
        "fighting": ("CRE", "233"),
        "darkness": ("EVS", "236"),
        "metal": ("EVS", "237"),
    },
    "Mega Evolution": {
        "grass": ("MEE", "1"),
        "fire": ("MEE", "2"),
        "water": ("MEE", "3"),
        "lightning": ("MEE", "4"),
        "psychic": ("MEE", "5"),
        "fighting": ("MEE", "6"),
        "darkness": ("MEE", "7"),
        "metal": ("MEE", "8"),
    },
    "SVE": {
        "grass": ("SVE", "9"),
        "fire": ("SVE", "10"),
        "water": ("SVE", "11"),
        "lightning": ("SVE", "12"),
        "psychic": ("SVE", "13"),
        "fighting": ("SVE", "14"),
        "darkness": ("SVE", "15"),
        "metal": ("SVE", "16"),
    },
}


def normalize_set_code(set_code: str) -> str:
    normalized = set_code.upper()
    return _SET_CODE_ALIASES.get(normalized, normalized)


class DeckListError(ValueError):
    pass


@dataclass(frozen=True)
class DeckCard:
    quantity: int
    name: str
    set_code: str
    number: str

    @property
    def key(self) -> tuple[str, str]:
        return self.set_code, self.number

    @property
    def display_name(self) -> str:
        return f"{self.name} ({self.set_code} {self.number})"


def basic_energy_variant(card: DeckCard, variant: str | None) -> DeckCard:
    """Return the selected printing for a basic Energy card, if recognized."""
    if not variant:
        return card
    energy_printings = BASIC_ENERGY_VARIANTS.get(variant)
    if energy_printings is None:
        return card
    normalized_name = " ".join(card.name.casefold().split())
    energy_name_aliases = {
        "grass": ("grass", "g"),
        "fire": ("fire", "r"),
        "water": ("water", "w"),
        "lightning": ("lightning", "l"),
        "psychic": ("psychic", "p"),
        "fighting": ("fighting", "f"),
        "darkness": ("darkness", "d"),
        "metal": ("metal", "m"),
    }
    for energy_type, (set_code, number) in energy_printings.items():
        aliases = energy_name_aliases[energy_type]
        names = set()
        for alias in aliases:
            names.add(f"{alias} energy")
            names.add(f"basic {alias} energy")
        if normalized_name in names:
            return DeckCard(
                card.quantity,
                f"{energy_type.title()} Energy",
                set_code,
                number,
            )
    return card


def parse_decklist(text: str) -> list[DeckCard]:
    """Parse Limitless-style quantity/name/set/number rows, merging duplicate cards."""
    cards: dict[tuple[str, str], DeckCard] = {}
    invalid_lines: list[str] = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#") or _SECTION_LINE.fullmatch(line):
            continue
        match = _CARD_LINE.fullmatch(line)
        if not match:
            invalid_lines.append(f"Line {line_number}: {line}")
            continue

        quantity = int(match.group(1))
        if not 1 <= quantity <= 99:
            invalid_lines.append(f"Line {line_number}: quantity must be between 1 and 99.")
            continue

        name = match.group(2).strip()
        set_code = normalize_set_code(match.group(3))
        number = match.group(4).upper()
        if number.isdigit():
            number = str(int(number))
        key = (set_code, number.upper())
        existing = cards.get(key)
        if existing:
            total_quantity = existing.quantity + quantity
            if total_quantity > 99:
                invalid_lines.append(f"Line {line_number}: combined quantity for a card exceeds 99.")
                continue
            cards[key] = DeckCard(
                total_quantity,
                existing.name,
                existing.set_code,
                existing.number,
            )
        else:
            cards[key] = DeckCard(quantity, name, set_code, number)

    if invalid_lines:
        details = "\n".join(invalid_lines[:10])
        extra = len(invalid_lines) - 10
        if extra > 0:
            details += f"\n…and {extra} more invalid line(s)."
        raise DeckListError(f"Could not parse every decklist line:\n{details}")
    if not cards:
        raise DeckListError("No card rows found. Paste a decklist with quantity, name, set, and number.")

    return list(cards.values())
