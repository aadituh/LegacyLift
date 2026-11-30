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
