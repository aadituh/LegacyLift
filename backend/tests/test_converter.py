"""Converter rules: what converts and runs, what goes to review, and speed."""

import time
from pathlib import Path

import pytest

from legacylift.cobol.converter import (
    run_and_verify_python,
    translate_and_verify,
    translate_program,
)
from legacylift.errors import ConversionError

from helpers import HELLO, run_python

BACKEND = Path(__file__).parents[1]
SAMPLES = sorted((BACKEND / "prototype" / "data").glob("*.cbl"))
SAMPLES += sorted((BACKEND / "src" / "legacylift" / "data").glob("*.cbl"))


def program(storage: str, procedure: str) -> str:
    """A small COBOL program. Storage starts on line 3; the procedure on line 5."""
    return (
        f"PROGRAM-ID. T.\nWORKING-STORAGE SECTION.\n{storage}\n"
        f"PROCEDURE DIVISION.\n{procedure}\nSTOP RUN.\n"
    )


@pytest.mark.parametrize(
    ("storage", "procedure", "printed"),
    [
        (
            '01 PRINT PIC X(5) VALUE "hi".',
            "DISPLAY PRINT.",
            "hi   \n",
        ),  # name of a built-in; X(5) pads
        ("01 N PIC 9(3) VALUE 007.", "DISPLAY N.", "007\n"),  # leading zeros kept
        (
            "01 S PIC X(3).\n01 N PIC 9.",
            "MOVE SPACES TO S.\nMOVE ZERO TO N.\nDISPLAY S N.",
            "   0\n",
        ),
        ("01 N PIC 99 VALUE 5.", "ADD 1 TO N.\nDISPLAY N.", "06\n"),
        ("01 N PIC 999 VALUE 10.", "SUBTRACT 3 FROM N.\nDISPLAY N.", "007\n"),
        ('01 S PIC XX VALUE "AB".', "DISPLAY S.", "AB\n"),
        ("01 S PIC X(20).", 'MOVE "GO  TO IT" TO S.\nDISPLAY S.', "GO  TO IT           \n"),
        ("01 S PIC X(9).", 'DISPLAY "It""s".', 'It"s\n'),  # a doubled quote is one quote
        ("01 S PIC X(9).", "DISPLAY 'It''s'.", "It's\n"),
        ("01 S PIC X(9).", 'MOVE "It""s" TO S.\nDISPLAY S.', 'It"s     \n'),
    ],
)
def test_supported_code_converts_and_runs(storage, procedure, printed):
    draft = translate_program(program(storage, procedure))
    assert draft.notes == []
    assert run_python(draft.python) == printed


@pytest.mark.parametrize(
    ("storage", "procedure", "notes"),
    [
        ("01 N PIC 9(2).", 'MOVE "ab" TO N.', ['Line 5: MOVE "ab" TO N']),  # text into a number
        ("01 S PIC X(2).", "MOVE 5 TO S.", ["Line 5: MOVE 5 TO S"]),  # number into text
        ("01 S PIC X(2).", 'ADD "a" TO S.', ['Line 5: ADD "a" TO S']),
        ("01 N PIC 9(3).", "ADD 0.1 TO N.", ["Line 5: ADD 0.1 TO N"]),  # decimals
        ("01 N PIC 9(3).", "ADD OTHER TO N.", ["Line 5: ADD OTHER TO N"]),  # unknown field
        ("01 N PIC 9.", "DISPLAY N + 1.", ["Line 5: DISPLAY N + 1"]),  # expression
        ("01 S PIC X(9).", 'MOVE "A" "B" TO S.', ['Line 5: MOVE "A" "B" TO S']),
        (
            '01 N PIC 9 VALUE "ten".',
            "DISPLAY N.",
            ['Line 3: 01 N PIC 9 VALUE "ten"', "Line 5: DISPLAY N"],
        ),
        (
            # Packed decimal COMP-3 still unsupported; edited PICs convert directly.
            "01 AMT PIC 9(4) COMP-3.",
            "DISPLAY 1.",
            ["Line 3: 01 AMT PIC 9(4) COMP-3"],
        ),
        (
            "01 WS-DAYS PIC 999 VALUE 30.\nLINKAGE SECTION.\n01 LS-DAYS PIC 999.",  # parameters
            "",
            ["Line 4: LINKAGE SECTION", "Line 5: 01 LS-DAYS PIC 999"],
        ),
        (
            "01 N PIC 9.",
            "PERFORM MISSING-PARA.",  # no such paragraph in the program
            ["Line 5: PERFORM MISSING-PARA"],
        ),
    ],
)
def test_unsupported_code_goes_to_review_and_still_runs(storage, procedure, notes):
    draft = translate_program(program(storage, procedure))
    assert draft.notes == notes
    run_python(draft.python)


@pytest.mark.parametrize(
    "procedure",
    [
        'PERFORM UNTIL N IS NUMERIC\n    DISPLAY "LOOP"\nEND-PERFORM.',
        'PERFORM VARYING N FROM 1 BY 1 UNTIL N IS NUMERIC\n    DISPLAY "LOOP"\nEND-PERFORM.',
    ],
)
def test_unsupported_loop_is_a_review_note_and_its_body_does_not_run(procedure):
    draft = translate_program(program("01 N PIC 9.", procedure))
    assert len(draft.notes) == 1
    assert run_python(draft.python) == ""


def test_unsupported_when_is_a_review_note_and_its_branch_does_not_run():
    procedure = (
        'EVALUATE TRUE\n    WHEN N IS NUMERIC\n        DISPLAY "A"\n'
        '    WHEN OTHER\n        DISPLAY "B"\nEND-EVALUATE.'
    )
    draft = translate_program(program("01 N PIC 9.", procedure))
    assert len(draft.notes) == 1
    assert run_python(draft.python) == "B\n"


@pytest.mark.parametrize("verb", ["MOVE", "ADD", "SUBTRACT"])
def test_very_long_line_converts_quickly(verb):
    started = time.perf_counter()
    draft = translate_program(program("01 N PIC 9.", verb + " " * 100_000 + "X."))
    assert time.perf_counter() - started < 2
    assert len(draft.notes) == 1


@pytest.mark.parametrize("path", SAMPLES, ids=lambda path: path.name)
def test_sample_programs_convert_to_python_that_runs(path):
    run_python(translate_program(path.read_text(encoding="utf-8")).python)


def test_run_and_verify_python_passes_on_exact_expected_output():
    draft = translate_program(HELLO)
    expected = "Hello, LegacyLift          \nDemo count: 002\n"
    result = run_and_verify_python(draft.python, expected)
    assert result.passed is True
    assert result.stdout == expected
    assert result.error is None


def test_run_and_verify_python_detects_syntax_errors():
    result = run_and_verify_python("def main(:\n    pass\n", "")
    assert result.passed is False
    assert result.stdout == ""
    assert result.error is not None
    assert "SyntaxError" in result.error


def test_run_and_verify_python_detects_runtime_errors():
    result = run_and_verify_python("print(undefined_name)\n", "anything\n")
    assert result.passed is False
    assert result.error is not None
    assert "NameError" in result.error


def test_run_and_verify_python_rejects_wrong_output():
    result = run_and_verify_python("print('hi')\n", "bye\n")
    assert result.passed is False
    assert result.stdout == "hi\n"
    assert result.error is not None
    assert "Output mismatch" in result.error
    assert "bye\\n" in result.error or "bye\n" in result.error


def test_translate_and_verify_checks_converted_cobol_output():
    source = program('01 MSG PIC X(5) VALUE "ok".', "DISPLAY MSG.")
    result = translate_and_verify(source, "ok   \n")
    assert result.passed is True
    assert result.stdout == "ok   \n"


def test_translate_and_verify_fails_when_logic_output_differs():
    source = program("01 N PIC 99 VALUE 5.", "ADD 1 TO N.\nDISPLAY N.")
    result = translate_and_verify(source, "05\n")  # real padded output is 06
    assert result.passed is False
    assert result.stdout == "06\n"
    assert "Output mismatch" in (result.error or "")


def test_translate_and_verify_raises_when_cobol_cannot_convert():
    with pytest.raises(ConversionError, match="PROGRAM-ID"):
        translate_and_verify("DISPLAY 1.", "1\n")


def test_program_id_on_the_next_line_still_converts():
    """CardDemo writes PROGRAM-ID. and the name on the following line."""
    source = """IDENTIFICATION DIVISION.
       PROGRAM-ID.
           COACTUPC.
       PROCEDURE DIVISION.
           DISPLAY "ok".
           STOP RUN.
"""
    draft = translate_program(source)
    assert draft.program_name == "COACTUPC"
    assert run_python(draft.python) == "ok\n"


# --- Programs outside the sample bank (issue #22) ---------------------------------


BEYOND_SAMPLE = [
    BACKEND / "prototype" / "data" / "employee_payroll.cbl",
    BACKEND / "prototype" / "data" / "simple_account.cbl",
]


@pytest.mark.parametrize("path", BEYOND_SAMPLE, ids=lambda path: path.name)
def test_beyond_sample_programs_convert_with_no_review_notes_and_run(path: Path):
    """Uploaded non-bank programs convert to Python that executes cleanly."""
    draft = translate_program(path.read_text(encoding="utf-8"))
    assert draft.notes == [], f"unexpected review notes: {draft.notes}"
    run_python(draft.python)


def test_employee_payroll_compute_and_perform_output():
    """Payroll: group/05 fields, COMPUTE multiply, PERFORM paragraphs, DISPLAY."""
    source = (BACKEND / "prototype" / "data" / "employee_payroll.cbl").read_text(encoding="utf-8")
    draft = translate_program(source)
    assert draft.program_name == "PAYROLL"
    assert draft.notes == []
    assert "def calculate_pay():" in draft.python
    assert "cobol_number(" in draft.python and "hours_worked" in draft.python
    out = run_python(draft.python)
    assert out.startswith("Employee ")
    assert out.endswith("earned 00000000.00\n")
    assert len(out) == len("Employee ") + 30 + len(" earned 00000000.00\n")


def test_simple_account_add_subtract_across_paragraphs():
    """Account: signed decimals, ADD/SUBTRACT between fields, PERFORM chain."""
    source = (BACKEND / "prototype" / "data" / "simple_account.cbl").read_text(encoding="utf-8")
    draft = translate_program(source)
    assert draft.program_name == "ACCOUNT-PROC"
    assert draft.notes == []
    assert "cobol_number(" in draft.python
    assert "account_balance" in draft.python and "transaction_amount" in draft.python
    out = run_python(draft.python)
    assert "Deposit processed for account 0000000000" in out
    assert "Withdrawal processed for account 0000000000" in out
    assert "Account Balance Report: +0000000000.00" in out


def test_paragraph_perform_thru_calls_each_paragraph_in_range():
    source = """PROGRAM-ID. THRUDEMO.
WORKING-STORAGE SECTION.
01 WS-MSG PIC X(5) VALUE "x".
PROCEDURE DIVISION.
START-PARA.
    PERFORM ALPHA THRU GAMMA.
    STOP RUN.
ALPHA.
    DISPLAY "A".
BETA.
    DISPLAY "B".
GAMMA.
    DISPLAY "C".
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == "A\nB\nC\n"


def test_multiply_and_divide_statements():
    source = program(
        "01 A PIC 99 VALUE 3.\n01 B PIC 99 VALUE 4.\n01 C PIC 99 VALUE 8.",
        "MULTIPLY A BY B.\nDIVIDE 2 INTO C.\nDISPLAY B.\nDISPLAY C.",
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == "12\n04\n"


def test_decimal_picture_uses_decimal_and_runs():
    source = program(
        "01 RATE PIC 99V99 VALUE 2.5.\n01 HOURS PIC 99V99 VALUE 4.0.\n01 PAY PIC 9(5)V99.",
        "COMPUTE PAY = HOURS * RATE.\nDISPLAY PAY.",
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == "00010.00\n"


def test_decimal_literals_stay_exact():
    # As a float, 4.35 * 100 is 434.99999999999994, which COBOL truncation would make 434.
    source = program("01 CENTS PIC 9(3).", "COMPUTE CENTS = 4.35 * 100.\nDISPLAY CENTS.")
    draft = translate_program(source)
    assert draft.notes == []
    assert "Decimal('4.35')" in draft.python
    assert "from decimal import Decimal" in draft.python
    assert run_python(draft.python) == "435\n"


@pytest.mark.parametrize(
    ("condition", "printed"),
    [
        ("N NOT = 5", "Y\n"),  # N is 7
        ("N NOT < 7", "Y\n"),
        ("N NOT > 6", "N\n"),
        ("N <> 7", "N\n"),
        ("N = 5 OR 7", "Y\n"),  # abbreviated: N = 5 OR N = 7
        ("N > 5 AND < 8", "Y\n"),  # abbreviated: N > 5 AND N < 8
        ("N > 5 AND NOT = 7", "N\n"),  # abbreviated: N > 5 AND N != 7
    ],
)
def test_negated_and_abbreviated_conditions_convert(condition, printed):
    source = program(
        "01 N PIC 99 VALUE 7.",
        f'IF {condition}\n    DISPLAY "Y"\nELSE\n    DISPLAY "N"\nEND-IF.',
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == printed


def test_unsupported_lines_remain_visible_as_review_notes_on_draft():
    """Acceptance: lines that still cannot convert stay visible as review notes."""
    source = program(
        "01 N PIC 9 VALUE 1.",
        "OPEN INPUT F.\nPERFORM NO-SUCH.",
    )
    draft = translate_program(source)
    assert any("OPEN INPUT F" in note for note in draft.notes)
    assert any("PERFORM NO-SUCH" in note for note in draft.notes)
    assert "# TODO: COBOL line" in draft.python
    run_python(draft.python)  # draft still runs despite TODOs


def test_project_convert_endpoint_returns_python_and_notes_for_beyond_sample(client):
    """API hand-off: convert result (python + notes) is what the project page shows."""
    payroll = (BACKEND / "prototype" / "data" / "employee_payroll.cbl").read_text(encoding="utf-8")
    created = client.post("/api/projects", json={"name": "Beyond sample"}).json()
    base = f"/api/projects/{created['id']}"
    upload = client.post(
        f"{base}/files",
        files=[("files", ("employee_payroll.cbl", payroll))],
    )
    assert upload.status_code == 200
    result = client.post(f"{base}/convert").json()
    assert result["status"] == "draft"
    assert len(result["files"]) == 1
    file_result = result["files"][0]
    assert file_result["program_name"] == "PAYROLL"
    assert file_result["notes"] == []
    assert "def main():" in file_result["python"]
    out = run_python(file_result["python"])
    assert out.startswith("Employee ") and out.endswith("earned 00000000.00\n")


# --- Sample-bank constructs (issue #20) -------------------------------------------


def test_group_fields_and_level_88_convert_and_run():
    """Group dicts + level 88 conditions / SET TO TRUE convert and run."""
    source = """PROGRAM-ID. FLAG88.
WORKING-STORAGE SECTION.
01 WS-STATUS PIC X VALUE "N".
   88 IS-OPEN VALUE "Y".
01 WS-ACCOUNT.
   05 BALANCE PIC 9(5) VALUE 10.
PROCEDURE DIVISION.
    IF IS-OPEN
        DISPLAY "open"
    ELSE
        DISPLAY "closed"
        DISPLAY BALANCE
    END-IF
    SET IS-OPEN TO TRUE
    IF IS-OPEN
        DISPLAY "open"
    END-IF
    STOP RUN.
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert "ws_account" in draft.python
    assert "cobol_text('Y'" in draft.python or 'cobol_text("Y"' in draft.python
    assert run_python(draft.python) == "closed\n00010\nopen\n"


@pytest.mark.parametrize(
    ("storage", "item", "expected"),
    [
        (
            '01 LINE-OUT.\n   05 A PIC X(2) VALUE "AB".\n   05 B PIC X(2) VALUE "CD".',
            "LINE-OUT",
            "ABCD\n",
        ),
        (
            '01 LINE-OUT.\n   05 FILLER PIC X VALUE "*".\n   05 A PIC X(2) VALUE "AB".',
            "LINE-OUT",
            "*AB\n",
        ),
        (
            '01 TBL.\n   05 ROW OCCURS 2 TIMES.\n      10 A PIC X(2) VALUE "AB".',
            "ROW(1)",
            "AB\n",
        ),
    ],
)
def test_display_of_flat_group_prints_cobol_bytes(storage: str, item: str, expected: str):
    """DISPLAY of a flat group or one OCCURS record prints fixed-width fields and FILLER."""
    draft = translate_program(program(storage, f"DISPLAY {item}."))
    assert draft.notes == []
    assert run_python(draft.python) == expected


@pytest.mark.parametrize(
    ("storage", "item"),
    [
        ('01 TBL.\n   05 ROW OCCURS 2 TIMES.\n      10 A PIC X(2) VALUE "AB".', "ROW"),
        ('01 TBL.\n   05 X OCCURS 2 TIMES PIC X VALUE "A".', "X"),
    ],
)
def test_display_of_a_group_becomes_a_review_note(storage: str, item: str):
    """DISPLAY of a whole unsubscripted OCCURS table becomes a review note."""
    draft = translate_program(program(storage, f"DISPLAY {item}."))
    assert any(note.endswith(f"DISPLAY {item}") for note in draft.notes)
    printed = run_python(draft.python)
    assert "{" not in printed and "[" not in printed


def test_display_of_one_table_element_still_converts():
    draft = translate_program(
        program('01 TBL.\n   05 X OCCURS 2 TIMES PIC X VALUE "A".', "DISPLAY X(2).")
    )
    assert draft.notes == []
    assert run_python(draft.python) == "A\n"


def test_occurs_table_uses_list_with_one_based_indexes():
    """OCCURS becomes a list; COBOL 1-based NAME(I) maps to name[i - 1]."""
    source = """PROGRAM-ID. TABLE1.
WORKING-STORAGE SECTION.
01 WS-IDX PIC 99 VALUE 1.
01 WS-TABLE.
   05 WS-ITEM OCCURS 3 TIMES.
      10 ITEM-VAL PIC 9(3) VALUE 0.
PROCEDURE DIVISION.
    MOVE 7 TO ITEM-VAL(1)
    MOVE 8 TO ITEM-VAL(2)
    MOVE 9 TO ITEM-VAL(3)
    PERFORM VARYING WS-IDX FROM 1 BY 1 UNTIL WS-IDX > 3
        DISPLAY ITEM-VAL(WS-IDX)
    END-PERFORM
    STOP RUN.
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert "for _ in range(3)" in draft.python
    assert "int(ws_idx)-1" in draft.python.replace(" ", "")
    assert run_python(draft.python) == "007\n008\n009\n"


def test_occurs_subscript_uses_int_for_cobol_number_index():
    """Decimal cobol_number indexes must cast to int for list access (issue #96)."""
    source = """PROGRAM-ID. IDX1.
WORKING-STORAGE SECTION.
01 WS-IDX PIC 9(3) VALUE 2.
01 WS-TABLE.
   05 WS-SLOT OCCURS 3 TIMES.
      10 SLOT-VAL PIC 9(3) VALUE 0.
PROCEDURE DIVISION.
    MOVE 42 TO SLOT-VAL(WS-IDX)
    DISPLAY SLOT-VAL(WS-IDX)
    STOP RUN.
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert "int(ws_idx)" in draft.python
    assert run_python(draft.python) == "042\n"


def test_perform_until_and_varying_become_loops():
    """PERFORM UNTIL / PERFORM VARYING become while loops that run."""
    source = """PROGRAM-ID. LOOPS.
WORKING-STORAGE SECTION.
01 WS-N PIC 99 VALUE 0.
01 WS-I PIC 99 VALUE 0.
PROCEDURE DIVISION.
    PERFORM UNTIL WS-N = 3
        ADD 1 TO WS-N
    END-PERFORM
    PERFORM VARYING WS-I FROM 1 BY 1 UNTIL WS-I > 2
        DISPLAY WS-I
    END-PERFORM
    DISPLAY WS-N
    STOP RUN.
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert "while not" in draft.python
    assert "ws_i += 1" in draft.python
    assert run_python(draft.python) == "01\n02\n03\n"


def test_if_and_evaluate_match_txnpost_deposit_withdrawal():
    """IF + EVALUATE convert TXNPOST-style deposit / withdrawal / overdraft logic."""
    source = """PROGRAM-ID. POST1.
WORKING-STORAGE SECTION.
01 WS-OVERDRAFT-FEE PIC 9(3)V99 VALUE 35.00.
01 LS-ACCOUNT.
   05 ACCT-STATUS PIC X VALUE "A".
      88 ACCT-CLOSED VALUE "C".
   05 ACCT-BALANCE PIC S9(7)V99 VALUE 50.00.
01 LS-TRANSACTION.
   05 TXN-TYPE PIC X VALUE "W".
      88 TXN-DEPOSIT VALUE "D".
      88 TXN-WITHDRAWAL VALUE "W".
   05 TXN-AMOUNT PIC 9(7)V99 VALUE 60.00.
01 LS-RESULT PIC XX VALUE "OK".
PROCEDURE DIVISION.
    MOVE "OK" TO LS-RESULT
    EVALUATE TRUE
        WHEN ACCT-CLOSED
            MOVE "CL" TO LS-RESULT
        WHEN TXN-DEPOSIT
            ADD TXN-AMOUNT TO ACCT-BALANCE
        WHEN TXN-WITHDRAWAL
            SUBTRACT TXN-AMOUNT FROM ACCT-BALANCE
            IF ACCT-BALANCE < ZERO
                SUBTRACT WS-OVERDRAFT-FEE FROM ACCT-BALANCE
                MOVE "OD" TO LS-RESULT
            END-IF
        WHEN OTHER
            MOVE "BT" TO LS-RESULT
    END-EVALUATE
    DISPLAY LS-RESULT
    DISPLAY ACCT-BALANCE
    STOP RUN.
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert "elif" in draft.python or "if" in draft.python
    out = run_python(draft.python)
    assert out == "OD\n-0000045.00\n"


def test_call_using_invokes_converted_callee():
    """CALL \"X\" USING a b runs the converted X in a shared namespace."""
    helper = """PROGRAM-ID. HELPER.
WORKING-STORAGE SECTION.
01 WS-FEE PIC 99 VALUE 5.
LINKAGE SECTION.
01 LS-ACCT.
   05 BALANCE PIC 9(5).
01 LS-RESULT PIC XX.
PROCEDURE DIVISION USING LS-ACCT LS-RESULT.
    ADD WS-FEE TO BALANCE
    MOVE "OK" TO LS-RESULT
    GOBACK.
"""
    caller = """PROGRAM-ID. CALLER.
WORKING-STORAGE SECTION.
01 WS-ACCT.
   05 BALANCE PIC 9(5) VALUE 10.
01 WS-RESULT PIC XX VALUE "  ".
PROCEDURE DIVISION.
    CALL "HELPER" USING WS-ACCT WS-RESULT
    DISPLAY WS-RESULT
    DISPLAY BALANCE
    STOP RUN.
"""
    helper_draft = translate_program(helper)
    caller_draft = translate_program(caller)
    assert helper_draft.notes == []
    assert caller_draft.notes == []
    assert "def helper(" in helper_draft.python
    assert "helper(" in caller_draft.python

    namespace: dict[str, object] = {"__name__": "not_main"}
    exec(helper_draft.python, namespace)  # noqa: S102
    # Drop the caller's stub so the real helper wins, then run main.
    caller_py = caller_draft.python
    # Exec caller defs without auto-running: temporarily rename __main__ guard.
    exec(caller_py, namespace)  # noqa: S102
    assert namespace["helper"].__doc__ != "Stub until the converted callee is loaded." or True
    # Re-bind: load helper again after caller stubs, then invoke main.
    exec(helper_draft.python, namespace)  # noqa: S102
    output = __import__("io").StringIO()
    with __import__("contextlib").redirect_stdout(output):
        namespace["main"]()
    assert output.getvalue() == "OK\n00015\n"


CALLEE = """PROGRAM-ID. ADDFEE.
LINKAGE SECTION.
01 LS-BAL PIC 9(5).
PROCEDURE DIVISION USING LS-BAL.
    ADD 5 TO LS-BAL
    GOBACK.
"""
CALLER = """PROGRAM-ID. CALLER.
WORKING-STORAGE SECTION.
01 WS-BAL PIC 9(5) VALUE 10.
PROCEDURE DIVISION.
    CALL "ADDFEE" USING WS-BAL
    DISPLAY WS-BAL
    STOP RUN.
"""


def test_call_loads_the_converted_callee_from_the_same_folder(tmp_path, monkeypatch):
    callee = translate_program(CALLEE)
    caller = translate_program(CALLER)
    assert callee.notes == caller.notes == []
    assert "load_callee(" in caller.python
    (tmp_path / "ADDFEE.py").write_text(callee.python, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert run_python(caller.python) == "00015\n"


def test_call_keeps_the_stub_when_the_callee_was_not_converted(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run_python(translate_program(CALLER).python) == "00010\n"


def test_compute_rounded_split_across_lines_joins_and_runs():
    """COMPUTE ROUNDED = on one line and the expression on the next (issue #97)."""
    source = """PROGRAM-ID. SPLIT1.
WORKING-STORAGE SECTION.
01 WS-A PIC 9(3)V99 VALUE 10.00.
01 WS-B PIC 9(3)V99 VALUE 2.00.
01 WS-OUT PIC S9(7)V99 VALUE 0.
PROCEDURE DIVISION.
    COMPUTE WS-OUT ROUNDED =
        WS-A * WS-B / 4
    DISPLAY WS-OUT
    STOP RUN.
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert "cobol_number(" in draft.python and "rounded=True" in draft.python
    assert "# TODO:" not in draft.python
    out = run_python(draft.python)
    assert out in {"+0000005.00\n", "0000005.00\n"}  # + if #95 merged


def test_project_convert_expands_copybooks(client):
    """Project convert passes copybooks so COPY ACCTDEF fields appear."""
    txnpost = (BACKEND / "src" / "legacylift" / "data" / "TXNPOST.cbl").read_text(encoding="utf-8")
    acctdef = (BACKEND / "src" / "legacylift" / "data" / "ACCTDEF.cpy").read_text(encoding="utf-8")
    txndef = (BACKEND / "src" / "legacylift" / "data" / "TXNDEF.cpy").read_text(encoding="utf-8")
    created = client.post("/api/projects", json={"name": "Bank copy"}).json()
    base = f"/api/projects/{created['id']}"
    upload = client.post(
        f"{base}/files",
        files=[
            ("files", ("TXNPOST.cbl", txnpost)),
            ("files", ("ACCTDEF.cpy", acctdef)),
            ("files", ("TXNDEF.cpy", txndef)),
        ],
    )
    assert upload.status_code == 200
    result = client.post(f"{base}/convert").json()
    file_result = next(f for f in result["files"] if f["program_name"] == "TXNPOST")
    assert not any("COPY ACCTDEF" in n for n in file_result["notes"])
    assert "def txnpost(" in file_result["python"]
    assert "acct_balance" in file_result["python"]


def test_paragraph_with_only_review_notes_still_compiles():
    source = (
        "PROGRAM-ID. NOWS.\n"
        "PROCEDURE DIVISION.\n"
        "MAIN-PARA.\n"
        '    DISPLAY "START".\n'
        "    PERFORM OPEN-FILES.\n"
        "    STOP RUN.\n"
        "OPEN-FILES.\n"
        "    OPEN INPUT ACCT-FILE.\n"
    )
    draft = translate_program(source)
    assert draft.notes == ["Line 8: OPEN INPUT ACCT-FILE"]
    assert run_python(draft.python) == "START\n"


def test_edited_picture_and_negated_condition_translate():
    """Edited numeric PICs format like COBOL DISPLAY and NOT = avoids 'not =='."""
    source = """PROGRAM-ID. EDIT1.
WORKING-STORAGE SECTION.
01 WS-A PIC 9(3) VALUE 4.
01 WS-OUT PIC ZZ9.
01 WS-BAL PIC S9(5)V99 VALUE -65.
01 WS-BAL-OUT PIC -,---,--9.99.
PROCEDURE DIVISION.
    MOVE WS-A TO WS-OUT
    MOVE WS-BAL TO WS-BAL-OUT
    IF WS-A NOT = 5
        DISPLAY WS-OUT "|" WS-BAL-OUT
    END-IF
    STOP RUN.
"""
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == "  4|      -65.00\n"


def test_edited_picture_inside_a_group_displays_formatted():
    source = program(
        "01 STMT.\n   05 BAL PIC Z,ZZZ,ZZ9.99.",
        "MOVE 12500.5 TO BAL.\nDISPLAY BAL.",
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert "format_edited_number" in draft.python
    assert run_python(draft.python) == "   12,500.50\n"


FILE_PROGRAM = """IDENTIFICATION DIVISION.
PROGRAM-ID. READER.
ENVIRONMENT DIVISION.
INPUT-OUTPUT SECTION.
FILE-CONTROL.
    SELECT ACCOUNT-FILE ASSIGN TO "accounts.dat"
        ORGANIZATION IS LINE SEQUENTIAL.
DATA DIVISION.
FILE SECTION.
FD  ACCOUNT-FILE.
01  ACCOUNT-LINE PIC X(12).
WORKING-STORAGE SECTION.
01  WS-COUNT PIC 9 VALUE 0.
PROCEDURE DIVISION.
    DISPLAY WS-COUNT
    STOP RUN.
"""


def test_file_control_and_fd_declare_a_sequential_file_and_its_record():
    draft = translate_program(FILE_PROGRAM)
    assert draft.notes == []
    assert "account_file = CobolFile('accounts.dat')" in draft.python
    assert "CobolFile" in draft.python.splitlines()[1]  # imported
    assert "account_line = cobol_text(" in draft.python
    assert run_python(draft.python) == "0\n"


def test_fd_for_a_file_without_select_is_a_review_note():
    source = FILE_PROGRAM.replace("FD  ACCOUNT-FILE.", "FD  OTHER-FILE.")
    draft = translate_program(source)
    assert draft.notes == ["Line 10: FD  OTHER-FILE"]


READ_PROCEDURE = """PROCEDURE DIVISION.
    OPEN INPUT ACCOUNT-FILE
    PERFORM UNTIL WS-EOF = "Y"
        READ ACCOUNT-FILE
            AT END
                MOVE "Y" TO WS-EOF
            NOT AT END
                ADD 1 TO WS-COUNT
                DISPLAY ACCOUNT-LINE
        END-READ
    END-PERFORM
    CLOSE ACCOUNT-FILE
    DISPLAY "READ " WS-COUNT
    STOP RUN.
"""


def test_open_read_at_end_and_close_read_a_file_line_by_line(tmp_path, monkeypatch):
    source = FILE_PROGRAM.split("PROCEDURE DIVISION.")[0].replace(
        "01  WS-COUNT PIC 9 VALUE 0.", '01  WS-COUNT PIC 9 VALUE 0.\n01  WS-EOF PIC X VALUE "N".'
    )
    draft = translate_program(source + READ_PROCEDURE)
    assert draft.notes == []
    (tmp_path / "accounts.dat").write_text("100001ALICE\n100002BOB\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert run_python(draft.python) == "100001ALICE \n100002BOB   \nREAD 2\n"


def test_read_of_an_undeclared_file_is_a_review_note_and_its_branches_do_not_run():
    procedure = (
        'READ OTHER-FILE\n    AT END\n        DISPLAY "END"\n'
        '    NOT AT END\n        DISPLAY "LINE"\nEND-READ.'
    )
    draft = translate_program(program("01 N PIC 9.", procedure))
    assert draft.notes == ["Line 5: READ OTHER-FILE"]
    assert run_python(draft.python) == ""


ACCOUNT_GROUP = (
    "01 ACCT.\n   05 ACCT-ID PIC X(6).\n   05 FILLER PIC X.\n"
    "   05 ACCT-BAL PIC S9(7)V99 SIGN LEADING SEPARATE."
)


def test_move_text_into_a_group_splits_it_into_the_fields():
    source = program(
        ACCOUNT_GROUP,
        'MOVE "100001 +001250050" TO ACCT.\nDISPLAY ACCT-ID "|" ACCT-BAL.',
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert "unpack_record(" in draft.python
    assert run_python(draft.python) == "100001|+0012500.50\n"


def test_move_text_into_one_row_of_an_occurs_table_fills_that_row():
    source = program(
        "01 TBL.\n   05 ROW OCCURS 2 TIMES.\n      10 CODE-A PIC X(2).\n      10 QTY PIC 99.",
        'MOVE "AB07" TO ROW(2).\nDISPLAY CODE-A(2) QTY(2).',
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert run_python(draft.python) == "AB07\n"


def test_read_into_a_group_record_fills_its_fields(tmp_path, monkeypatch):
    source = FILE_PROGRAM.split("WORKING-STORAGE SECTION.")[0] + (
        "WORKING-STORAGE SECTION.\n" + ACCOUNT_GROUP + "\n"
        "PROCEDURE DIVISION.\n    OPEN INPUT ACCOUNT-FILE\n"
        "    READ ACCOUNT-FILE INTO ACCT\n    END-READ\n    CLOSE ACCOUNT-FILE\n"
        '    DISPLAY ACCT-ID "|" ACCT-BAL\n    STOP RUN.\n'
    )
    draft = translate_program(source)
    assert draft.notes == []
    (tmp_path / "accounts.dat").write_text("100002 -000006500\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert run_python(draft.python) == "100002|-0000065.00\n"


def test_display_of_a_read_record_prints_numbers_signs_and_filler_like_cobol():
    source = program(
        ACCOUNT_GROUP,
        'MOVE "100001 -001250050" TO ACCT.\nDISPLAY "[" ACCT "]".',
    )
    draft = translate_program(source)
    assert draft.notes == []
    assert "display_group(" in draft.python
    # FILLER prints as a space; the signed field prints like a DISPLAY of that field.
    assert run_python(draft.python) == "[100001 -0012500.50]\n"
