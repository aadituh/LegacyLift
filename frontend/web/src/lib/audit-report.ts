import type {
  AIReviewResponse,
  ConvertedFile,
  DependencyLink,
  ReviewDecision,
  VerifyResponse,
} from "@/types/api";
import { formatLineList, outputLines, verificationStatus } from "./format";
import { sameLines } from "./saved-python";
export type CalledProgram = { program: string; caller: string };
export type AuditRuleNote = { program: string; note: string };
export type AuditDecision =
  "approved" | "declined" | "open" | "supported" | "no replacement";
export type AuditFinding = {
  file: string;
  lines: string;
  note: string;
  decision: AuditDecision;
  suggestion: string;
};
export function ruleNotesFromDrafts(
  files: Pick<ConvertedFile, "source_name" | "notes">[],
): AuditRuleNote[] {
  return files.flatMap((file) =>
    file.notes.map((note) => ({ program: file.source_name, note })),
  );
}
export function findingsFromReview(
  review: AIReviewResponse | null,
  decisions: ReviewDecision[] = [],
): AuditFinding[] {
  if (!review) return [];
  return review.files.flatMap((file) => [
    ...(file.matches ?? []).map((finding) =>
      auditFinding(file.source_name, finding, "supported"),
    ),
    ...(file.concerns ?? []).map((finding) => {
      const suggestion = finding.suggestion?.trim() ?? "";
      return auditFinding(
        file.source_name,
        finding,
        suggestion
          ? savedDecision(decisions, file.python_name, finding.python_lines)
          : "no replacement",
        suggestion,
      );
    }),
  ]);
}
function auditFinding(
  file: string,
  finding: { cobol_lines?: number[]; python_lines?: number[]; detail: string },
  decision: AuditDecision,
  suggestion = "",
): AuditFinding {
  return {
    file,
    lines: findingLines(finding.cobol_lines, finding.python_lines),
    note: finding.detail,
    decision,
    suggestion,
  };
}
export const AUDIT_TERMS: { decision: AuditDecision; meaning: string }[] = [
  {
    decision: "supported",
    meaning:
      "The model could explain this behavior from both the COBOL and the Python.",
  },
  {
    decision: "no replacement",
    meaning: "The model could not name safe Python for this concern.",
  },
  {
    decision: "open",
    meaning: "This suggestion has not been approved or declined.",
  },
  {
    decision: "approved",
    meaning: "This suggestion was applied to the Python.",
  },
  {
    decision: "declined",
    meaning: "The rule-based line was kept.",
  },
];
export function decisionLabel(decision: AuditDecision) {
  if (decision === "approved") return "Approved";
  if (decision === "declined") return "Declined";
  if (decision === "open") return "Open";
  if (decision === "supported") return "Supported";
  return "No replacement";
}
export function isApproval(finding: AuditFinding) {
  return (
    finding.decision === "open" ||
    finding.decision === "approved" ||
    finding.decision === "declined"
  );
}
function findingRow(section: string, finding: AuditFinding) {
  return [
    section,
    finding.file,
    finding.lines,
    finding.note,
    finding.decision,
    finding.suggestion,
  ];
}
function savedDecision(
  decisions: ReviewDecision[],
  pythonName: string,
  lines: number[] = [],
): AuditDecision {
  const choice = decisions.find(
    (item) =>
      item.python_name === pythonName && sameLines(item.python_lines, lines),
  );
  if (choice?.decision === "approve") return "approved";
  if (choice?.decision === "decline") return "declined";
  return "open";
}
function findingLines(cobol: number[] = [], python: number[] = []) {
  const parts = [
    cobol.length ? `COBOL ${formatLineList(cobol)}` : "",
    python.length ? `Python ${formatLineList(python)}` : "",
  ].filter(Boolean);
  return parts.join("; ");
}
export function calledProgramReports(
  verification: VerifyResponse | null,
  dependencies: DependencyLink[] = [],
): CalledProgram[] {
  if (!verification || verification.status === "not_verified") return [];
  const seen = new Set(verification.files.map((f) => f.source_name));
  return dependencies.flatMap((link) => {
    if (link.kind !== "call" || seen.has(link.target)) return [];
    seen.add(link.target);
    return [
      {
        program: link.target,
        caller: link.source.split(":")[0].replace(/\.(cbl|cob)$/i, ""),
      },
    ];
  });
}
export function csvCell(value: unknown) {
  const text = value == null ? "" : String(value);
  // Quoting alone does not stop Excel evaluating formula-like text.
  const safe = /^\s*[=+\-@]/.test(text) ? `'${text}` : text;
  return /[",\r\n]/.test(safe) || safe !== text
    ? `"${safe.replaceAll('"', '""')}"`
    : safe;
}
export function buildAuditReportCsv(
  verification: VerifyResponse,
  calledPrograms: CalledProgram[] = [],
  notes: AuditRuleNote[] = [],
  findings: AuditFinding[] = [],
) {
  const rows: unknown[][] = [
    ["program", "status", "error", "line", "cobol", "python"],
  ];
  for (const item of calledPrograms)
    rows.push([item.program, `runs inside ${item.caller}`, "", "", "", ""]);
  for (const file of verification.files) {
    const cobol = outputLines(file.cobol_stdout ?? ""),
      python = outputLines(file.python_stdout ?? "");
    const count = Math.max(cobol.length, python.length);
    for (let i = 0; i < Math.max(1, count); i++)
      rows.push([
        file.source_name,
        verificationStatus(file, verification),
        i ? "" : (file.error ?? ""),
        count ? i + 1 : "",
        cobol[i] ?? "",
        python[i] ?? "",
      ]);
  }
  rows.push([]);
  rows.push(["section", "program", "lines", "note", "decision", "suggestion"]);
  for (const note of notes)
    rows.push(["rule note", note.program, "", note.note, "", ""]);
  for (const finding of findings.filter((item) => !isApproval(item)))
    rows.push(findingRow("ai finding", finding));
  for (const finding of findings.filter(isApproval))
    rows.push(findingRow("ai approval", finding));
  return (
    "\uFEFF" +
    rows.map((row) => row.map(csvCell).join(",")).join("\r\n") +
    "\r\n"
  );
}
function block(title: string, body: string[]) {
  return [title, body.length ? body.join("\n") : "None.", ""].join("\n");
}
function groupedFindings(findings: AuditFinding[]) {
  const groups = new Map<string, AuditFinding[]>();
  for (const finding of findings) {
    const items = groups.get(finding.file) ?? [];
    items.push(finding);
    groups.set(finding.file, items);
  }
  if (!groups.size) return ["None."];
  return [...groups.entries()].flatMap(([file, items]) => [
    file,
    ...items.flatMap((finding) => {
      const lines = [
        `[${decisionLabel(finding.decision)}] ${finding.lines}`.trim(),
        finding.note,
      ];
      if (finding.suggestion)
        lines.push("Suggested Python:", finding.suggestion);
      return lines;
    }),
    "",
  ]);
}
export function buildAuditReportSnapshot(
  verification: VerifyResponse | null,
  calledPrograms: CalledProgram[] = [],
  notes: AuditRuleNote[] = [],
  findings: AuditFinding[] = [],
) {
  const verificationLines = verification
    ? [
        ...calledPrograms.map(
          (item) => `${item.program} runs inside ${item.caller}.`,
        ),
        ...verification.files.flatMap((file) => {
          const cobol = outputLines(file.cobol_stdout ?? "");
          const python = outputLines(file.python_stdout ?? "");
          const count = Math.max(cobol.length, python.length);
          const compared = count
            ? Array.from({ length: count }, (_, index) => {
                const left = cobol[index] ?? "";
                const right = python[index] ?? "";
                return `${index + 1}. ${left === right ? "Match" : "Differs"}\n   COBOL: ${left}\n   Python: ${right}`;
              })
            : ["(none)"];
          return [
            `${file.source_name} — ${verificationStatus(file, verification)}`,
            ...(file.error ? [`Error: ${file.error}`] : []),
            ...compared,
            "",
          ];
        }),
        ...(verification.files.length
          ? []
          : [verification.note || "No program outputs were compared."]),
      ]
    : ["Run verification again to include the COBOL and Python output."];
  const noteLines = notes.length
    ? notes.map((note) => `${note.program}: ${note.note}`)
    : ["None."];
  return [
    "Audit report",
    "",
    block("Verification", verificationLines),
    block("Rule notes", noteLines),
    block(
      "Terms",
      AUDIT_TERMS.map(
        (term) => `${decisionLabel(term.decision)}: ${term.meaning}`,
      ),
    ),
    block(
      "AI findings",
      groupedFindings(findings.filter((finding) => !isApproval(finding))),
    ),
    block("AI approvals", groupedFindings(findings.filter(isApproval))),
  ].join("\n");
}
