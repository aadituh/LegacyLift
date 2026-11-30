import { describe, expect, it } from "vitest";
import {
  groupReviewNotes,
  mapSuggestionsToNotes,
  pythonTodoLine,
  suggestionForNote,
} from "./review-notes";
describe("source review guidance", () => {
  it("groups formatting and file handling without dropping unknown statements", () => {
    const notes = [
      "Line 73: 05 TOTAL PIC Z,ZZ9.99",
      "Line 102: OPEN INPUT ACCOUNT-FILE",
      "Line 105: AT END",
      "Line 12: GO TO EXIT-PROGRAM",
      "An unfamiliar diagnostic",
    ];
    const groups = groupReviewNotes(notes);
    expect(groups.map((g) => [g.title, g.notes.length])).toEqual([
      ["Numbers & display formatting", 1],
      ["File input & output", 2],
      ["Program flow & integration", 1],
      ["Other source statements", 1],
    ]);
    expect(
      groups
        .flatMap((g) => g.notes)
        .map((n) => n.text)
        .sort(),
    ).toEqual([...notes].sort());
    expect(groups[0].notes[0].line).toBe(73);
    expect(groups[3].notes[0].line).toBeNull();
  });
  it("finds the Python comment for a converter line", () => {
    const python = [
      "def main():",
      "    # TODO: COBOL line 12: OPEN INPUT ACCOUNT-FILE",
      "    return",
      "    # TODO: COBOL line 120: DISPLAY TOTAL",
    ].join("\n");
    expect(pythonTodoLine(python, 12)).toBe(2);
    expect(pythonTodoLine(python, 120)).toBe(4);
    expect(pythonTodoLine(python, 13)).toBeNull();
  });
  it("attaches an AI suggestion by COBOL line or by the Python TODO line", () => {
    const python = "    # TODO: COBOL line 12: OPEN INPUT ACCOUNT-FILE";
    const findings = [
      {
        cobol_lines: [12],
        python_lines: [2],
        suggestion: "accounts = open_input()",
      },
      { cobol_lines: [40], python_lines: [9], suggestion: "   " },
    ];
    expect(suggestionForNote(12, python, findings)?.suggestion).toBe(
      "accounts = open_input()",
    );
    expect(suggestionForNote(40, python, findings)).toBeUndefined();
    expect(
      suggestionForNote(12, python, [
        { cobol_lines: [], python_lines: [1], suggestion: "open_input()" },
      ])?.suggestion,
    ).toBe("open_input()");
  });
  it("attaches a suggestion when the AI used the source line or the statement", () => {
    const python = "    # TODO: COBOL line 90: OPEN INPUT ACCOUNT-FILE";
    const findings = [
      {
        cobol_lines: [80],
        python_lines: [] as number[],
        detail: "The file open is unproven.",
        suggestion: "accounts = open_input()",
      },
      {
        cobol_lines: [] as number[],
        python_lines: [] as number[],
        detail: "READ ACCOUNT-FILE may not stop at end of file.",
        suggestion: "read_account()",
      },
    ];
    expect(
      suggestionForNote(90, python, findings, { sourceLine: 80 })?.suggestion,
    ).toBe("accounts = open_input()");
    expect(
      suggestionForNote(120, "", findings, {
        statement: "READ ACCOUNT-FILE",
      }),
    ).toBeUndefined();
  });
  it("shows each concern on one to-do instead of every loose match", () => {
    const python = [
      "    # TODO: COBOL line 102: OPEN INPUT ACCOUNT-FILE",
      "    # TODO: COBOL line 104: READ ACCOUNT-FILE",
      "    # TODO: COBOL line 105: AT END",
    ].join("\n");
    const places = [
      { line: 102, statement: "OPEN INPUT ACCOUNT-FILE", sourceLine: 80 },
      { line: 104, statement: "READ ACCOUNT-FILE", sourceLine: 82 },
      { line: 105, statement: "AT END", sourceLine: 83 },
    ];
    const findings = [
      {
        cobol_lines: [80, 82, 83],
        python_lines: [1, 2, 3],
        suggestion: "with open('accounts.dat') as f:\n    ...",
      },
    ];
    const mapped = mapSuggestionsToNotes(places, python, findings);
    expect(mapped.filter(Boolean)).toHaveLength(1);
    expect(mapped[0]?.suggestion).toContain("accounts.dat");
  });
  it("does not infer a source location from numbers inside a diagnostic", () => {
    expect(
      groupReviewNotes(["Unexpected value 123"])[0].notes[0].line,
    ).toBeNull();
    expect(groupReviewNotes([])).toEqual([]);
  });
});
