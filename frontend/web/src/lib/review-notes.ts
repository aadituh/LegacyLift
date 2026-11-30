export const reviewCategories = {
  numbers: {
    title: "Numbers & display formatting",
    guide: "Check decimal precision, signs, and how amounts appear in reports.",
  },
  files: {
    title: "File input & output",
    guide:
      "Connect file paths and record handling, then test with representative data.",
  },
  flow: {
    title: "Program flow & integration",
    guide: "Check branching, routine calls, and how execution starts or ends.",
  },
  other: {
    title: "Other source statements",
    guide:
      "Inspect these statements and confirm their behavior in the Python draft.",
  },
};
export function pythonTodoLine(python: string, converterLine: number) {
  const mark = `# TODO: COBOL line ${converterLine}:`;
  const index = python.split(/\r?\n/).findIndex((line) => line.includes(mark));
  return index < 0 ? null : index + 1;
}
function sameStatement(left: string, right: string) {
  const normalize = (value: string) =>
    value.replace(/\s+/g, " ").replace(/\.$/, "").trim().toUpperCase();
  const statement = normalize(left);
  return statement.length >= 8 && normalize(right).includes(statement);
}
export function suggestionForNote<
  T extends {
    cobol_lines?: number[];
    python_lines?: number[];
    detail?: string;
    suggestion?: string | null;
  },
>(
  noteLine: number | null,
  python: string,
  findings: T[],
  place?: { statement?: string; sourceLine?: number | null },
) {
  if (!noteLine && !place?.statement) return undefined;
  const pyLine = noteLine ? pythonTodoLine(python, noteLine) : null;
  const pyLines = python.split(/\r?\n/);
  const statement = place?.statement ?? "";
  const sourceLine = place?.sourceLine ?? null;
  return findings.find((finding) => {
    if (!finding.suggestion?.trim()) return false;
    const cobol = finding.cobol_lines ?? [];
    const lines = finding.python_lines ?? [];
    const cited = lines.map((number) => pyLines[number - 1] ?? "");
    return (
      (noteLine !== null && cobol.includes(noteLine)) ||
      (sourceLine !== null && cobol.includes(sourceLine)) ||
      (pyLine !== null && lines.includes(pyLine)) ||
      cited.some(
        (text) =>
          (noteLine !== null && text.includes(`COBOL line ${noteLine}:`)) ||
          sameStatement(statement, text),
      ) ||
      (noteLine !== null &&
        new RegExp(`\\bLine\\s+${noteLine}\\b`, "i").test(finding.detail ?? "")) ||
      sameStatement(statement, finding.detail ?? "")
    );
  });
}
export function groupReviewNotes(notes: string[]) {
  return Object.entries(reviewCategories)
    .map(([key, category]) => ({
      ...category,
      notes: notes
        .filter((note) => {
          const type = /\bPIC(?:TURE)?\b|\bDECIMAL\b|\bROUNDED\b/i.test(note)
            ? "numbers"
            : /\b(?:OPEN|READ|WRITE|CLOSE|REWRITE|DELETE|FILE|SELECT|AT END)\b/i.test(
                  note,
                )
              ? "files"
              : /\b(?:CALL|PERFORM|GO TO|GOTO|STOP|GOBACK|EXIT|ENTRY|ALTER|EVALUATE)\b/i.test(
                    note,
                  )
                ? "flow"
                : "other";
          return type === key;
        })
        .map((text) => ({
          text,
          line: Number(text.match(/^Line\s+(\d+)\s*:/i)?.[1]) || null,
        })),
    }))
    .filter((group) => group.notes.length);
}
