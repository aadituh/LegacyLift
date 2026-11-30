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

type SuggestibleFinding = {
  cobol_lines?: number[];
  python_lines?: number[];
  detail?: string;
  suggestion?: string | null;
};

export type NotePlace = {
  line: number | null;
  statement: string;
  sourceLine: number | null;
};

function suggestionMatchScore(
  place: NotePlace,
  python: string,
  finding: SuggestibleFinding,
) {
  if (!finding.suggestion?.trim()) return 0;
  const { line: noteLine, sourceLine } = place;
  const pyLine = noteLine ? pythonTodoLine(python, noteLine) : null;
  const pyLines = python.split(/\r?\n/);
  const cobol = finding.cobol_lines ?? [];
  const lines = finding.python_lines ?? [];

  if (pyLine !== null && lines.includes(pyLine)) return 100;
  if (noteLine !== null && lines.length) {
    for (const number of lines) {
      const text = pyLines[number - 1] ?? "";
      if (text.includes(`# TODO: COBOL line ${noteLine}:`)) return 95;
    }
  }
  if (sourceLine !== null && cobol.includes(sourceLine)) return 85;
  if (noteLine !== null && cobol.includes(noteLine)) return 75;
  if (pyLine !== null && lines.length) {
    const start = Math.min(...lines);
    if (pyLine === start) return 70;
  }
  return 0;
}

/** Attach each AI concern to at most one to-do — the strongest line match. */
export function mapSuggestionsToNotes<T extends SuggestibleFinding>(
  places: NotePlace[],
  python: string,
  findings: T[],
): (T | undefined)[] {
  const assigned: (T | undefined)[] = places.map(() => undefined);
  const bestScore = places.map(() => 0);

  for (const finding of findings) {
    if (!finding.suggestion?.trim()) continue;
    let pick = -1;
    let score = 0;
    for (let i = 0; i < places.length; i++) {
      const next = suggestionMatchScore(places[i], python, finding);
      if (next > score) {
        score = next;
        pick = i;
      }
    }
    if (pick < 0 || score < 50) continue;
    if (score > bestScore[pick]) {
      assigned[pick] = finding;
      bestScore[pick] = score;
    }
  }
  return assigned;
}

export function suggestionForNote<T extends SuggestibleFinding>(
  noteLine: number | null,
  python: string,
  findings: T[],
  place?: { statement?: string; sourceLine?: number | null },
) {
  return mapSuggestionsToNotes(
    [
      {
        line: noteLine,
        statement: place?.statement ?? "",
        sourceLine: place?.sourceLine ?? null,
      },
    ],
    python,
    findings,
  )[0];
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
