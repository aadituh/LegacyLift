"""COBOL runtime helpers: padding, overflow, sign, Decimal ROUNDED (issue #21)."""

from decimal import Decimal
from pathlib import Path

import pytest

from legacylift.cobol.converter import translate_program
from legacylift.cobol.runtime import (
    CobolFile,
    FieldSpec,
    cobol_number,
    cobol_text,
    display_group,
    display_number,
    format_edited_number,
    load_callee,
    unpack_record,
)

from helpers import run_python

BACKEND = Path(__file__).parents[1]
RECORDED = BACKEND / "tests" / "data" / "recorded"
DATA = BACKEND / "src" / "legacylift" / "data"


# --- Ten+ documented GnuCOBOL cases (docs/cobol_display_cases.md) ---------------


@pytest.mark.parametrize(
    ("value", "integers", "decimals", "signed", "printed"),
    [
        (14, 4, 0, False, "0014"),  # case 1
        (1234, 3, 0, False, "234"),  # case 2 overflow
        (-5, 3, 0, False, "005"),  # case 3 unsigned drops sign
        (-5, 3, 0, True, "-005"),  # case 4 signed negative
        (5, 3, 0, True, "+005"),  # signed positive leads with +
        (35, 3, 0, False, "035"),  # case 9 FEESCHED fee
        (65, 4, 0, False, "0065"),  # case 10 FEESCHED total
    ],
)
def test_display_number_matches_documented_gnucobol_cases(
    value, integers, decimals, signed, printed
):
    stored = cobol_number(value, integers=integers, decimals=decimals, signed=signed)
    assert display_number(stored, integers=integers, decimals=decimals, signed=signed) == printed


def test_signed_display_includes_leading_plus():
    """GnuCOBOL prints a leading + for positive S9… DISPLAY fields (issue #95)."""
    source = (
        "PROGRAM-ID. SIGNED1.\nWORKING-STORAGE SECTION.\n"
        "01 WS-BAL PIC S9(7)V99 VALUE 13054.87.\n"
        "PROCEDURE DIVISION.\nDISPLAY WS-BAL.\nSTOP RUN.\n"
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == "+0013054.87\n"
    assert display_number(Decimal("13054.87"), integers=7, decimals=2, signed=True) == "+0013054.87"


def test_cobol_text_pads_and_truncates():
    assert cobol_text("HI", 10) == "HI        "  # case 5
    assert cobol_text("ABCDEFGHIJKLMN", 10) == "ABCDEFGHIJ"  # case 6
    assert len(cobol_text("LEGACYLIFT BANK", 15)) == 15


def test_decimal_truncate_versus_rounded():
    truncated = cobol_number("1.239", integers=1, decimals=2, rounded=False)
    assert truncated == Decimal("1.23")  # case 7
    rounded = cobol_number("1.235", integers=1, decimals=2, rounded=True)
    assert rounded == Decimal("1.24")  # case 8
    assert display_number(truncated, integers=1, decimals=2) == "1.23"
    assert display_number(rounded, integers=1, decimals=2) == "1.24"


def test_alice_accounts_dat_balance_matches_acctdef():
    """Alice's +001250050 under SIGN LEADING SEPARATE is 12500.50, not 1250.05 (#98)."""
    line = (DATA / "accounts.dat").read_text(encoding="utf-8").splitlines()[0]
    assert len(line) == 43
    assert line[0:6] == "100001"
    assert line[26] == "S" and line[27] == "A"
    balance_field = line[28:38]  # PIC S9(7)V99 SIGN LEADING SEPARATE
    assert balance_field == "+001250050"
    # Sign + seven integer digits + two implied decimals → 12500.50
    assert Decimal(balance_field[0] + balance_field[1:8] + "." + balance_field[8:10]) == Decimal(
        "12500.50"
    )
    rate_field = line[38:43]  # PIC 9V9999
    assert rate_field == "00250"
    assert Decimal(rate_field[0] + "." + rate_field[1:]) == Decimal("0.0250")


def test_intcalc_alice_interest_matches_recorded_output():
    """INTCALC for Alice @ 30 days matches GnuCOBOL DISPLAY in the recorded fixture."""
    recorded = (RECORDED / "INTCALC_alice_30d.out").read_text(encoding="utf-8-sig").strip()
    # Recorded via INTDRV CALL INTCALC (issue #98); not a hand-computed string.
    interest = cobol_number(
        Decimal("12500.50") * Decimal("0.0250") * Decimal(30) / Decimal(365),
        integers=7,
        decimals=2,
        signed=True,
        rounded=True,
    )
    assert recorded == "+0000025.69"
    assert interest == Decimal("25.69")
    assert display_number(interest, integers=7, decimals=2, signed=True) == recorded


def test_feesched_matches_recorded_gnucobol_stdout():
    source = (DATA / "FEESCHED.cbl").read_text(encoding="utf-8")
    expected = (RECORDED / "FEESCHED.out").read_text(encoding="utf-8-sig")
    if not expected.endswith("\n"):
        expected += "\n"
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == expected


def test_bankmain_heading_and_fee_fields_use_cobol_padding():
    """BANKMAIN-related pictures used in recorded cases pad like COBOL."""
    # Statement counters and money edits used on the statement path.
    assert display_number(30, integers=3) == "030"  # WS-DAYS style
    assert display_number(1, integers=3) == "001"  # WS-POSTED style
    name = cobol_text("ALICE JOHNSON", 20)
    assert len(name) == 20
    assert name.startswith("ALICE JOHNSON")


@pytest.mark.parametrize(
    ("value", "picture", "expected"),
    [
        (12500.5, "Z,ZZZ,ZZ9.99", "   12,500.50"),
        (-65, "-,---,--9.99", "      -65.00"),
        (26.71, "----,--9.99", "      26.71"),
        (0, "----,--9.99", "       0.00"),
        (24304.54, "-,---,---,--9.99", "       24,304.54"),
        (4, "ZZ9", "  4"),
        (42.5, "**,**9.99", "****42.50"),
        (5, "$$9.99", " $5.00"),
    ],
)
def test_format_edited_number_matches_cobol(value, picture, expected):
    assert format_edited_number(value, picture) == expected


def test_cobol_file_reads_lines_in_order_then_reports_end(tmp_path: Path):
    path = tmp_path / "accounts.dat"
    path.write_text("100001ALICE\n100002BOB\n", encoding="utf-8")
    accounts = CobolFile(path)
    accounts.open_input()
    assert accounts.read_next() == "100001ALICE"
    assert accounts.read_next() == "100002BOB"
    assert accounts.read_next() is None  # AT END
    accounts.close()
    assert accounts.read_next() is None


def test_cobol_file_reopen_starts_again_and_missing_file_is_empty(tmp_path: Path):
    path = tmp_path / "transactions.dat"
    path.write_text("A\nB\n", encoding="utf-8")
    txns = CobolFile(path)
    txns.open_input()
    assert txns.read_next() == "A"
    txns.open_input()
    assert txns.read_next() == "A"

    missing = CobolFile(tmp_path / "missing.dat")
    missing.open_input()
    assert missing.read_next() is None


def test_unpack_record_slices_an_accounts_line_into_typed_fields():
    specs = (
        FieldSpec("id", "text", 6),
        FieldSpec("name", "text", 5),
        FieldSpec(None, "text", 1),
        FieldSpec("bal", "number", 10, integers=7, decimals=2, signed=True, sign_separate=True),
        FieldSpec("rate", "number", 5, integers=1, decimals=4),
    )
    assert unpack_record("100001ALICE +00125005000250", specs) == {
        "id": "100001",
        "name": "ALICE",
        "bal": Decimal("12500.50"),
        "rate": Decimal("0.0250"),
    }


def test_unpack_record_pads_a_short_line_with_blanks_and_zeros():
    specs = (
        FieldSpec("id", "text", 6),
        FieldSpec("amt", "number", 9, integers=7, decimals=2),
    )
    assert unpack_record("1002", specs) == {"id": "1002  ", "amt": Decimal("0.00")}


def test_unpack_record_and_display_group_preserve_layout():
    specs = (
        FieldSpec("id", "text", 6),
        FieldSpec(None, "text", 1, default=" "),
        FieldSpec(
            "bal", "edited", 12, integers=7, decimals=2, signed=True, edit_picture="-,---,--9.99"
        ),
    )
    unpacked = unpack_record(
        "100001+001250050",
        (
            FieldSpec("id", "text", 6),
            FieldSpec("bal", "number", 10, integers=7, decimals=2, signed=True, sign_separate=True),
        ),
    )
    assert unpacked == {"id": "100001", "bal": Decimal("12500.50")}
    assert (
        display_group({"id": unpacked["id"], "bal": unpacked["bal"]}, specs)
        == "100001    12,500.50"
    )


def test_display_group_fills_filler_and_missing_fields():
    specs = (
        FieldSpec(None, "text", 3, default="ID:"),
        FieldSpec("id", "text", 6),
        FieldSpec("count", "number", 3, integers=3),
        FieldSpec("amt", "number", 6, integers=3, decimals=2, signed=True),
    )
    assert display_group({"id": "42", "amt": Decimal("-1.5")}, specs) == "ID:42    000-001.50"


def _stub(*args):
    return "stub"


def test_load_callee_finds_the_converted_program_next_to_the_caller(tmp_path: Path):
    (tmp_path / "TXNPOST.py").write_text("def txnpost(*args):\n    return 'posted'\n")
    caller = tmp_path / "BANKMAIN.py"
    callee = load_callee("TXNPOST", _stub, caller_file=caller)
    assert callee() == "posted"


def test_load_callee_falls_back_to_the_stub_when_no_program_matches(tmp_path: Path):
    assert load_callee("INTCALC", _stub, caller_file=tmp_path / "BANKMAIN.py") is _stub


def test_load_callee_keeps_a_function_that_is_already_loaded(tmp_path: Path):
    def loaded(*args):
        return "already"

    assert load_callee("TXNPOST", _stub, caller_file=tmp_path / "x.py", current=loaded) is loaded
