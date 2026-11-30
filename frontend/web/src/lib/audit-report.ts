import type {
  AIReviewResponse,
  ConvertedFile,
  DependencyLink,
  VerifyResponse,
} from "@/types/api";
import { formatLineList, outputLines, verificationStatus } from "./format";
export type CalledProgram = { program: string; caller: string };
export type AuditRuleNote = { program: string; note: string };
export type AuditDecision = "approved" | "declined" | "open";
export type AuditFinding = {
  file: string;
  lines: string;
  note: string;
  decision: AuditDecision;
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
): AuditFinding[] {
  if (!review) return [];
  return review.files.flatMap((file) =>
    [...(file.matches ?? []), ...(file.concerns ?? [])].map((finding) => ({
      file: file.source_name,
      lines: findingLines(finding.cobol_lines, finding.python_lines),
      note: finding.detail,
      decision: "open" as const,
    })),
  );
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
  rows.push(["section", "program", "lines", "note", "decision"]);
  for (const note of notes)
    rows.push(["rule note", note.program, "", note.note, ""]);
  for (const finding of findings)
    rows.push([
      "ai finding",
      finding.file,
      finding.lines,
      finding.note,
      finding.decision,
    ]);
  return (
    "\uFEFF" +
    rows.map((row) => row.map(csvCell).join(",")).join("\r\n") +
    "\r\n"
  );
}
