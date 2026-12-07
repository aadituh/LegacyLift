"""COBOL-like storage and DISPLAY helpers for generated Python (issue #21).

GnuCOBOL / standard DISPLAY rules this module mirrors
----------------------------------------------------
These ten cases are the team's written record of real COBOL behaviour
(compare with recorded fixtures under ``tests/data/recorded/`` and issue #36):

1. ``PIC 9(4)`` holding 14 **DISPLAY**s as ``0014`` (leading zeros).
2. ``PIC 9(3)`` holding 1234 **stores/displays** ``234`` (leftmost digits drop).
3. ``PIC 9(3)`` receiving ``-5`` **stores/displays** ``005`` (unsigned drops sign).
4. ``PIC S9(3)`` receiving ``-5`` **DISPLAY**s ``-005``; positive signed
   values get a leading ``+`` (e.g. ``+005``).
5. ``PIC X(10)`` holding ``"HI"`` **DISPLAY**s ``HI        `` (space pad on the right).
6. ``PIC X(10)`` holding ``"ABCDEFGHIJKLMN"`` **DISPLAY**s ``ABCDEFGHIJ`` (cut on the right).
7. ``PIC 9V99`` stores with two fractional places; ``1.239`` without ``ROUNDED``
   becomes ``1.23`` (extra digits cut / truncated toward zero).
8. ``PIC 9V99`` with ``ROUNDED`` and ``1.235`` becomes ``1.24`` (half up / away from 0).
9. ``PIC 9(3)`` ``VALUE 35`` **DISPLAY**s ``035`` (FEESCHED overdraft fee).
10. ``PIC 9(4)`` total ``65`` **DISPLAY**s ``0065`` (FEESCHED all-fees line).

INTCALC interest (Alice / ``INTCALC_alice_30d.out``): Alice's
``accounts.dat`` balance is ``+001250050`` under ``PIC S9(7)V99 SIGN
LEADING SEPARATE`` → ``12500.50`` (not ``1250.05``). With rate
``0.0250``, ``30`` days, and a ``365``-day year, ``COMPUTE … ROUNDED`` to
``S9(7)V99`` yields ``25.69``; plain ``DISPLAY`` prints ``+0000025.69``
(recorded via ``tests/data/cobol/INTDRV.cbl`` calling ``INTCALC`` — issue #98).

Generated drafts import::

    from legacylift.cobol.runtime import cobol_number, cobol_text, display_number
"""

from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, NamedTuple

_TEXT_PIC = re.compile(r"^X(?:\((\d+)\))?$|^X+$", re.IGNORECASE)
_NINE = re.compile(r"9(?:\((\d+)\))?")
_REPEAT = re.compile(r"([9ZX*$+-])\s*\((\d+)\)", re.IGNORECASE)
_EDITED_PIC = re.compile(r"^(?=.*[Z*.,$+-])[9Z*$+,-]+(?:\.[9Z*$+-]+)?$", re.IGNORECASE)


class NumericPicture(NamedTuple):
    """Parsed numeric PIC: digit counts and sign."""

    integers: int
    decimals: int
    signed: bool


def analyze_numeric_picture(picture: str) -> NumericPicture | None:
    """Parse ``9(n)``, ``S9(7)V99``, ``9V9999``, etc. Return ``None`` if not numeric."""
    pic = re.sub(r"\s+", "", picture.upper())
    signed = pic.startswith("S")
    if signed:
        pic = pic[1:]
    if not pic or pic[0] != "9":
        return None
    if "V" in pic:
        left, right = pic.split("V", 1)
    else:
        left, right = pic, ""
    return NumericPicture(_count_nines(left), _count_nines(right), signed)


def analyze_text_length(picture: str) -> int | None:
    """Return length for ``PIC X`` / ``XX`` / ``X(n)``, else ``None``."""
    pic = re.sub(r"\s+", "", picture.upper())
    match = _TEXT_PIC.fullmatch(pic)
    if match is None:
        return None
    if match.group(1):
        return int(match.group(1))
    return pic.count("X")


def _count_nines(chunk: str) -> int:
    total = 0
    for match in _NINE.finditer(chunk):
        total += int(match.group(1)) if match.group(1) else 1
    return total


def cobol_text(value: object, length: int) -> str:
    """Fit a value into ``PIC X(length)``: pad right with spaces or truncate.

    Args:
        value: Any value; converted with ``str``.
        length: Picture length (must be >= 0).

    Returns:
        A string of exactly ``length`` characters.
    """
    if length < 0:
        raise ValueError("text length must be non-negative")
    text = "" if value is None else str(value)
    if len(text) >= length:
        return text[:length]
    return text.ljust(length)


def cobol_number(
    value: object,
    *,
    integers: int,
    decimals: int = 0,
    signed: bool = False,
    rounded: bool = False,
) -> Decimal:
    """Fit a value into a numeric PIC (overflow, unsigned sign drop, scale).

    Args:
        value: Number-like value (``int``, ``float``, ``str``, ``Decimal``).
        integers: Count of ``9`` digits left of the implied decimal.
        decimals: Count of ``9`` digits right of ``V`` (0 for whole numbers).
        signed: ``True`` for ``S9…`` pictures; unsigned drops a leading minus.
        rounded: ``True`` for ``ROUNDED`` (half away from zero); otherwise
            truncate toward zero.

    Returns:
        A ``Decimal`` quantized to ``decimals`` places and reduced modulo
        ``10**integers`` on the integer side (left digits discarded on overflow).
    """
    if integers < 0 or decimals < 0:
        raise ValueError("digit counts must be non-negative")
    number = Decimal(str(value))
    if not signed and number < 0:
        number = -number

    quant = Decimal(1).scaleb(-decimals) if decimals else Decimal(1)
    mode = ROUND_HALF_UP if rounded else ROUND_DOWN
    number = number.quantize(quant, rounding=mode)

    # Split integer / fractional; overflow keeps the rightmost ``integers`` digits.
    sign = Decimal(-1) if number < 0 else Decimal(1)
    magnitude = abs(number)
    integer_part = int(magnitude.to_integral_value(rounding=ROUND_DOWN))
    frac = magnitude - integer_part
    modulus = 10**integers if integers > 0 else 1
    integer_part %= modulus
    result = sign * (Decimal(integer_part) + frac)
    return result.quantize(quant, rounding=ROUND_DOWN)


def display_number(
    value: object,
    *,
    integers: int,
    decimals: int = 0,
    signed: bool = False,
) -> str:
    """Format a stored number the way COBOL ``DISPLAY`` prints a numeric PIC.

    Whole numbers are zero-padded to ``integers`` digits. Decimals include a
    decimal point and exactly ``decimals`` fractional digits. Signed fields
    (``S9…``) always get a leading ``+`` or ``-`` (GnuCOBOL 3.x plain DISPLAY).
    """
    number = cobol_number(value, integers=integers, decimals=decimals, signed=signed)
    negative = number < 0
    magnitude = abs(number)
    if decimals == 0:
        body = f"{int(magnitude):0{max(integers, 1)}d}"
    else:
        # e.g. integers=1, decimals=2, value 1.5 → "1.50"
        as_str = f"{magnitude:.{decimals}f}"
        whole, frac = as_str.split(".")
        body = f"{int(whole):0{max(integers, 1)}d}.{frac}"
    if not signed:
        return body
    return f"-{body}" if negative else f"+{body}"


@dataclass(frozen=True)
class FieldSpec:
    """Fixed-layout descriptor for one elementary field inside a COBOL group or record.

    Attributes:
        name: Python key for named elementary fields, or ``None`` for ``FILLER``.
        kind: One of ``"text"``, ``"number"``, or ``"edited"``.
        width: Byte/character width in flat records or formatted output.
        integers: Integer digit count for ``number`` fields.
        decimals: Fractional digit count for ``number``/``edited`` fields.
        signed: Whether the numeric field has ``S`` or a sign symbol.
        sign_separate: Whether the record stores a leading ``+``/``-`` byte.
        edit_picture: Original COBOL edited picture string for ``edited`` fields.
        default: Initial literal for ``FILLER`` slots when displaying a group.
    """

    name: str | None
    kind: str
    width: int
    integers: int = 0
    decimals: int = 0
    signed: bool = False
    sign_separate: bool = False
    edit_picture: str = ""
    default: str = ""


class CobolFile:
    """Sequential line reader matching COBOL ``OPEN INPUT`` / ``READ`` / ``CLOSE``."""

    def __init__(self, path: str | Path) -> None:
        """Bind a sequential file handle to ``path`` relative to the working folder."""
        self.path = Path(path)
        self._lines: list[str] = []
        self._index = 0

    def open_input(self) -> None:
        """Open the file from the beginning and load its lines."""
        if not self.path.is_file():
            self._lines = []
        else:
            self._lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        self._index = 0

    def read_next(self) -> str | None:
        """Return the next sequential line, or ``None`` when at EOF."""
        if self._index >= len(self._lines):
            return None
        line = self._lines[self._index]
        self._index += 1
        return line

    def close(self) -> None:
        """Release buffered lines and reset the file position."""
        self._lines = []
        self._index = 0


def _expand_picture(picture: str) -> str:
    """Expand repeat counts such as ``9(7)`` or ``-(4)`` into explicit characters."""
    text = picture.strip()
    while True:
        expanded = _REPEAT.sub(lambda match: match.group(1).upper() * int(match.group(2)), text)
        if expanded == text:
            return expanded
        text = expanded


def _floating_symbol(int_mask: str) -> str | None:
    """Return the floating insertion symbol in ``int_mask`` if one is used."""
    for sym in ("-", "+", "$"):
        if int_mask.count(sym) >= 2:
            return sym
    return None


def edited_picture_width(picture: str) -> int:
    """Return the character display width of an edited numeric ``PIC``."""
    return len(_expand_picture(picture))


def analyze_edited_picture(picture: str) -> tuple[int, int, bool] | None:
    """Return ``(integers, decimals, signed)`` for a supported edited numeric PIC.

    Returns ``None`` if ``picture`` is not an edited numeric mask handled by
    ``format_edited_number``.

    Example:
        >>> analyze_edited_picture("Z,ZZZ,ZZ9.99")
        (7, 2, False)
        >>> analyze_edited_picture("-,---,--9.99")
        (7, 2, True)
    """
    expanded = _expand_picture(picture)
    if not expanded or not _EDITED_PIC.fullmatch(expanded):
        return None
    int_mask, _, frac_mask = expanded.partition(".")
    float_sym = _floating_symbol(int_mask)
    int_digits = sum(1 for ch in int_mask if ch in "9Z*")
    if float_sym is not None:
        int_digits += int_mask.count(float_sym)
    decimals = sum(1 for ch in frac_mask if ch in "9Z*")
    if int_digits == 0 and decimals == 0:
        return None
    signed = "-" in expanded or "+" in expanded
    return max(int_digits, 1), decimals, signed


def format_edited_number(value: object, picture: str) -> str:
    """Format a number according to a COBOL edited numeric ``PIC`` mask.

    Supports zero suppression (``Z``), check protection (``*``), comma
    grouping, decimal point, and fixed or floating ``-``, ``+``, and ``$``.

    Example:
        >>> format_edited_number(12500.5, "Z,ZZZ,ZZ9.99")
        '   12,500.50'
        >>> format_edited_number(-65, "-,---,--9.99")
        '      -65.00'
    """
    expanded = _expand_picture(picture)
    int_mask, dot, frac_mask = expanded.partition(".")
    info = analyze_edited_picture(picture)
    if info is None:
        raise ValueError(f"Unsupported edited PIC: {picture!r}")
    integers, decimals, signed = info

    number = cobol_number(value, integers=integers, decimals=decimals, signed=signed)
    negative = number < 0
    magnitude = abs(number)
    mag_str = f"{magnitude:.{decimals}f}" if decimals > 0 else str(int(magnitude))
    int_str, _, frac_str = mag_str.partition(".")
    int_digits = [] if int_str == "0" else list(int_str)

    float_sym = _floating_symbol(int_mask)
    fill_char = "*" if "*" in int_mask else " "
    out_int = [" "] * len(int_mask)

    prefix_needed = False
    prefix_char = ""
    if float_sym == "-":
        prefix_needed = negative
        prefix_char = "-"
    elif float_sym == "+":
        prefix_needed = True
        prefix_char = "-" if negative else "+"
    elif float_sym == "$":
        prefix_needed = True
        prefix_char = "$"
    prefix_placed = not prefix_needed

    for idx in range(len(int_mask) - 1, -1, -1):
        ch = int_mask[idx]
        if ch == "9":
            out_int[idx] = int_digits.pop() if int_digits else "0"
        elif ch in "Z*":
            out_int[idx] = int_digits.pop() if int_digits else fill_char
        elif ch == float_sym:
            # Reserve the leftmost slot for a pending negative/currency prefix when needed.
            if int_digits and (prefix_placed or idx > 0):
                out_int[idx] = int_digits.pop()
            elif not prefix_placed:
                out_int[idx] = prefix_char
                prefix_placed = True
            else:
                out_int[idx] = fill_char
        elif ch == ",":
            has_digits_left = bool(int_digits) or ("9" in int_mask[:idx])
            out_int[idx] = "," if has_digits_left else fill_char
        elif ch == "-":
            out_int[idx] = "-" if negative else " "
        elif ch == "+":
            out_int[idx] = "-" if negative else "+"
        else:
            out_int[idx] = ch

    if not dot:
        return "".join(out_int)

    frac_idx = 0
    out_frac: list[str] = []
    blank_zero = magnitude == 0
    for ch in frac_mask:
        if ch in "9Z*":
            digit = frac_str[frac_idx] if frac_idx < len(frac_str) else "0"
            frac_idx += 1
            if ch in "Z*" and blank_zero:
                out_frac.append("*" if ch == "*" else " ")
            else:
                out_frac.append(digit)
        else:
            out_frac.append(ch)
    return f"{''.join(out_int)}.{''.join(out_frac)}"


def unpack_record(raw: object, specs: tuple[FieldSpec, ...]) -> dict[str, Any]:
    """Slice a flat COBOL record buffer into typed fields according to ``specs``."""
    text = raw if isinstance(raw, str) else str(raw or "")
    total_width = sum(spec.width for spec in specs)
    padded = text.ljust(total_width)
    result: dict[str, Any] = {}
    pos = 0
    for spec in specs:
        chunk = padded[pos : pos + spec.width]
        pos += spec.width
        if spec.name is None:
            continue
        if spec.kind == "text":
            result[spec.name] = cobol_text(chunk, spec.width)
        elif spec.kind == "number":
            result[spec.name] = _parse_record_number(chunk, spec)
        else:
            cleaned = chunk.replace(",", "").strip() or "0"
            result[spec.name] = cobol_number(
                cleaned, integers=max(spec.integers, 1), decimals=spec.decimals, signed=spec.signed
            )
    return result


def _parse_record_number(chunk: str, spec: FieldSpec) -> Decimal:
    """Parse one fixed-width numeric slice from a sequential COBOL record."""
    stripped = chunk.strip()
    if not stripped:
        return cobol_number(0, integers=spec.integers, decimals=spec.decimals, signed=spec.signed)
    if spec.sign_separate:
        sign_char = chunk[0] if chunk and chunk[0] in "+-" else "+"
        digits = chunk[1:].strip() or "0"
    else:
        sign_char = "-" if stripped.startswith("-") else "+"
        digits = stripped.lstrip("+-") or "0"
    if "." not in digits and spec.decimals > 0:
        padded = digits.zfill(spec.integers + spec.decimals)
        whole = padded[: len(padded) - spec.decimals]
        frac = padded[len(padded) - spec.decimals :]
        digits = f"{whole}.{frac}"
    raw_value = f"-{digits}" if sign_char == "-" else digits
    return cobol_number(
        raw_value, integers=spec.integers, decimals=spec.decimals, signed=spec.signed
    )


def display_group(group: dict[str, Any], specs: tuple[FieldSpec, ...]) -> str:
    """Format a flat COBOL group record for ``DISPLAY`` using ``specs``."""
    parts: list[str] = []
    for spec in specs:
        if spec.name is None:
            parts.append(cobol_text(spec.default, spec.width))
        elif spec.kind == "text":
            parts.append(cobol_text(group.get(spec.name, spec.default), spec.width))
        elif spec.kind == "edited":
            parts.append(format_edited_number(group.get(spec.name, 0), spec.edit_picture))
        else:
            parts.append(
                display_number(
                    group.get(spec.name, 0),
                    integers=spec.integers,
                    decimals=spec.decimals,
                    signed=spec.signed,
                )
            )
    return "".join(parts)


def load_callee(
    name: str,
    fallback: Any,
    caller_file: str | Path | None = None,
    current: Any = None,
) -> Any:
    """Load a sibling converted callee module matching ``name``, or return ``fallback``."""
    if callable(current):
        return current
    folders: list[Path] = []
    if caller_file:
        folders.append(Path(caller_file).resolve().parent)
    folders.append(Path.cwd())
    target_lower = name.lower()
    seen: set[Path] = set()
    for folder in folders:
        resolved = folder.resolve()
        if resolved in seen or not resolved.is_dir():
            continue
        seen.add(resolved)
        candidates = sorted(
            (
                entry
                for entry in resolved.iterdir()
                if entry.is_file() and entry.stem.lower() == target_lower
            ),
            key=lambda p: (p.suffix != ".py", p.name),
        )
        for path in candidates:
            spec = importlib.util.spec_from_file_location(f"legacylift_callee_{target_lower}", path)
            if spec is None or spec.loader is None:
                continue
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            callee = getattr(module, name, None) or getattr(module, target_lower, None)
            if callable(callee):
                return callee
    return fallback
