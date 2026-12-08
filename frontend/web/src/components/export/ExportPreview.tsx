"use client";
import { useState } from "react";
import type {
  AIReviewResponse,
  ConvertedFile,
  ReviewDecision,
  SourceFile,
  AnalyzeResponse,
  VerifyResponse,
} from "@/types/api";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import { TextPreview } from "@/components/ui/TextPreview";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { AuditReport } from "@/components/convert/AuditReport";
import {
  buildAuditReportCsv,
  buildAuditReportSnapshot,
  calledProgramReports,
  findingsFromReview,
  ruleNotesFromDrafts,
} from "@/lib/audit-report";
import { buildAuditReportPdf } from "@/lib/audit-report-pdf";
import { ExternalLink } from "lucide-react";

export type ExportPreviewTab = "python" | "source" | "report" | "csv" | "pdf";

function parseCsvRows(csvText: string): string[][] {
  const clean = csvText.replace(/^\uFEFF/, "");
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let inQuotes = false;
  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    if (inQuotes) {
      if (ch === '"') {
        if (clean[i + 1] === '"') {
          cell += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(cell);
      cell = "";
    } else if (ch === "\r" || ch === "\n") {
      if (ch === "\r" && clean[i + 1] === "\n") i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else {
      cell += ch;
    }
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

function CsvTablesPreview({ csvText }: { csvText: string }) {
  const [showRaw, setShowRaw] = useState(false);
  const rows = parseCsvRows(csvText);
  const splitIdx = rows.findIndex((r) => r.length === 1 && r[0] === "");
  const verifySection = splitIdx >= 0 ? rows.slice(0, splitIdx) : rows;
  const auditSection = splitIdx >= 0 ? rows.slice(splitIdx + 1) : [];

  return (
    <div className="csv-preview-wrap">
      <div className="csv-preview-toolbar">
        <span className="hint">
          Structured view of <code>audit-report.csv</code>
        </span>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => setShowRaw((prev) => !prev)}
        >
          {showRaw ? "Table view" : "Raw CSV"}
        </Button>
      </div>
      {showRaw ? (
        <TextPreview name="audit-report.csv" text={csvText} />
      ) : (
        <div className="csv-tables-stack">
          {verifySection.length > 0 && (
            <div className="csv-table-section">
              <h3>Verification output rows</h3>
              <div className="output-table-wrap">
                <table className="output-table csv-table">
                  <thead>
                    <tr>
                      {verifySection[0].map((head, idx) => (
                        <th key={idx} scope="col">
                          {head}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {verifySection.slice(1).map((r, rIdx) => (
                      <tr key={rIdx}>
                        {r.map((val, cIdx) => (
                          <td key={cIdx}>
                            {cIdx === 1 && val ? (
                              <Badge
                                tone={
                                  val === "verified"
                                    ? "success"
                                    : val === "mismatch"
                                      ? "danger"
                                      : "warning"
                                }
                              >
                                {val}
                              </Badge>
                            ) : (
                              <pre>{val}</pre>
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          {auditSection.length > 0 && (
            <div className="csv-table-section">
              <h3>Rule notes &amp; AI audit rows</h3>
              {auditSection.length <= 1 ? (
                <p className="hint">No rule notes or AI review findings.</p>
              ) : (
                <div className="output-table-wrap">
                  <table className="output-table csv-table">
                    <thead>
                      <tr>
                        {auditSection[0].map((head, idx) => (
                          <th key={idx} scope="col">
                            {head}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {auditSection.slice(1).map((r, rIdx) => (
                        <tr key={rIdx}>
                          {r.map((val, cIdx) => (
                            <td key={cIdx}>
                              <pre>{val}</pre>
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function PdfDocumentPreview({ snapshotText }: { snapshotText: string }) {
  function openPdfTab() {
    const blob = buildAuditReportPdf(snapshotText);
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank", "noopener,noreferrer");
  }

  const lines = snapshotText.split(/\r?\n/);
  const headings = new Set([
    "Verification",
    "Rule notes",
    "Terms",
    "AI findings",
    "AI approvals",
  ]);
  return (
    <div className="pdf-preview-wrap">
      <div className="csv-preview-toolbar">
        <span className="hint">
          Selectable PDF layout preview of <code>audit-report.pdf</code>
        </span>
        <Button size="sm" variant="secondary" onClick={openPdfTab}>
          <ExternalLink size={15} aria-hidden="true" />
          Open generated PDF
        </Button>
      </div>
      <div
        className="pdf-sheet"
        role="region"
        aria-label="PDF audit report preview"
      >
        <div className="pdf-sheet-banner">
          <strong>LegacyLift — Audit Report</strong>
          <span>
            COBOL-to-Python verification, rule notes, and human review record
          </span>
        </div>
        <div className="pdf-sheet-body">
          {lines.map((line, idx) => {
            const trimmed = line.trim();
            if (idx === 0 && trimmed === "Audit report") return null;
            if (!trimmed) return <div key={idx} className="pdf-spacer" />;
            if (headings.has(trimmed))
              return (
                <h3 key={idx} className="pdf-section-heading">
                  {trimmed}
                </h3>
              );
            if (
              /^[A-Za-z0-9_.-]+\.(cbl|cob)\s+[—-]\s+(verified|mismatch|not_verified)$/i.test(
                trimmed,
              )
            )
              return (
                <p key={idx} className="pdf-program-heading">
                  {trimmed}
                </p>
              );
            if (/^\d+\.\s+(Match|Differs)$/.test(trimmed))
              return (
                <p
                  key={idx}
                  className={`pdf-verdict ${trimmed.endsWith("Match") ? "match" : "differs"}`}
                >
                  {trimmed}
                </p>
              );
            if (line.startsWith("   COBOL:") || line.startsWith("   Python:"))
              return (
                <pre key={idx} className="pdf-code-line">
                  {line}
                </pre>
              );
            return (
              <p key={idx} className="pdf-body-line">
                {line}
              </p>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function ExportPreview({
  file,
  source,
  verification,
  analysis,
  notes,
  review,
  decisions = [],
  activeView,
  onChangeView,
}: {
  file: ConvertedFile;
  source?: SourceFile;
  verification: VerifyResponse | null;
  analysis: AnalyzeResponse | null;
  notes: ReturnType<typeof ruleNotesFromDrafts>;
  review: AIReviewResponse | null;
  decisions?: ReviewDecision[];
  activeView?: ExportPreviewTab;
  onChangeView?: (view: ExportPreviewTab) => void;
}) {
  const findings = findingsFromReview(review, decisions);
  const [internalView, setInternalView] = useState<ExportPreviewTab>("python");
  const view = activeView ?? internalView;
  const setView = onChangeView ?? setInternalView;

  const called = calledProgramReports(verification, analysis?.dependencies);
  const csvText = verification
    ? buildAuditReportCsv(verification, called, notes, findings)
    : null;
  const snapshotText = buildAuditReportSnapshot(
    verification,
    called,
    notes,
    findings,
  );
  const report = (
    <AuditReport
      verification={verification}
      isVerifying={false}
      dependencies={analysis?.dependencies ?? []}
      notes={notes}
      findings={findings}
    />
  );
  return (
    <section id="export-preview" className="export-preview">
      <Card
        title="Preview before downloading"
        actions={
          <SegmentedControl<ExportPreviewTab>
            label="Export preview"
            value={view}
            onChange={setView}
            options={[
              { value: "python", label: "Python" },
              { value: "source", label: "Original COBOL" },
              { value: "report", label: "Audit report" },
              { value: "csv", label: "CSV" },
              { value: "pdf", label: "PDF" },
            ]}
          />
        }
      >
        <p className="hint preview-hint">
          {view === "python"
            ? "This is the exact Python text included in the download. Local edits are included."
            : view === "source"
              ? "The original source is kept unchanged for reference."
              : view === "csv"
                ? "Structured preview of audit-report.csv for spreadsheet review."
                : view === "pdf"
                  ? "Formatted document preview of audit-report.pdf."
                  : "The report describes the saved generated draft. Local Python edits have not been verified."}
        </p>
        {view === "report" ? (
          <>
            {report}
            {csvText && (
              <details>
                <summary>Preview audit-report.csv</summary>
                <TextPreview name="audit-report.csv" text={csvText} />
              </details>
            )}
          </>
        ) : view === "csv" ? (
          csvText ? (
            <CsvTablesPreview csvText={csvText} />
          ) : (
            <p className="notice warning">
              Run verification first on Convert to populate the output
              comparison rows in <code>audit-report.csv</code>.
            </p>
          )
        ) : view === "pdf" ? (
          <PdfDocumentPreview snapshotText={snapshotText} />
        ) : (
          <TextPreview
            key={file.python_name + view}
            name={
              view === "python"
                ? file.python_name
                : (source?.name ?? file.source_name)
            }
            text={
              view === "python"
                ? file.python
                : (source?.content ?? "Source file is unavailable.")
            }
          />
        )}
      </Card>
    </section>
  );
}
