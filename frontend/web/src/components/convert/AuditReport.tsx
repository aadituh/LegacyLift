import type { DependencyLink, VerifyResponse } from "@/types/api";
import type {
  AuditDecision,
  AuditFinding,
  AuditRuleNote,
} from "@/lib/audit-report";
import {
  AUDIT_TERMS,
  calledProgramReports,
  decisionLabel,
  isApproval,
} from "@/lib/audit-report";
import { ShieldCheck } from "lucide-react";
import { VerificationResult } from "./VerificationResult";
import { EmptyState } from "@/components/ui/EmptyState";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Badge, type Tone } from "@/components/ui/Badge";
export function AuditReport({
  verification,
  isVerifying,
  dependencies,
  notes = [],
  findings = [],
  onVerify,
  verifyDisabled = false,
  onDownloadSnapshot,
}: {
  verification: VerifyResponse | null;
  isVerifying: boolean;
  dependencies: DependencyLink[];
  notes?: AuditRuleNote[];
  findings?: AuditFinding[];
  onVerify?: () => void;
  verifyDisabled?: boolean;
  onDownloadSnapshot?: () => void;
}) {
  const called = calledProgramReports(verification, dependencies);
  const canSnapshot =
    Boolean(verification) || notes.length > 0 || findings.length > 0;
  return (
    <section className="audit-report">
      <div className="audit-report-heading">
        <h2>Audit report</h2>
        {onDownloadSnapshot && canSnapshot && (
          <Button size="sm" variant="secondary" onClick={onDownloadSnapshot}>
            Download PDF
          </Button>
        )}
      </div>
      <div className="stack">
        {isVerifying ? (
          <p role="status">Verification is running.</p>
        ) : !verification && !notes.length && !findings.length ? (
          <EmptyState>
            Convert this project before viewing the report.
          </EmptyState>
        ) : (
          <>
            {verification ? (
              <>
                {verification.status === "not_verified" &&
                  verification.files.length > 0 && (
                    <div className="verification-callout warning" role="note">
                      <div className="verification-callout-title">
                        <strong>GnuCOBOL verification is unavailable</strong>
                      </div>
                      <p className="verification-callout-text">
                        {verification.note ||
                          "Run docker compose up --build (or set LEGACYLIFT_ENABLE_RUNNER=true where the runner container is available) to compare COBOL and Python outputs."}
                      </p>
                    </div>
                  )}
                {verification.files.map((file) => (
                  <VerificationResult
                    key={file.source_name}
                    fileName={file.source_name}
                    verification={verification}
                    level={3}
                    compactUnavailable={verification.status === "not_verified"}
                  />
                ))}
                {!verification.files.length && (
                  <p className="notice warning">
                    {verification.note || "No program outputs were compared."}
                  </p>
                )}
                {called.map((item) => (
                  <p className="notice" key={item.program}>
                    {item.program} runs inside {item.caller}.
                  </p>
                ))}
              </>
            ) : (
              <div className="reverify">
                <p className="notice warning">
                  Run verification again to include the COBOL and Python output.
                </p>
                {onVerify && (
                  <Button
                    size="sm"
                    disabled={verifyDisabled}
                    onClick={onVerify}
                  >
                    <ShieldCheck size={16} aria-hidden="true" />
                    Run verification again
                  </Button>
                )}
              </div>
            )}
            <AuditNotes notes={notes} findings={findings} />
          </>
        )}
      </div>
    </section>
  );
}
function AuditNotes({
  notes,
  findings,
}: {
  notes: AuditRuleNote[];
  findings: AuditFinding[];
}) {
  const noteGroups = groupBy(notes, (note) => note.program);
  const reviewNotes = findings.filter((finding) => !isApproval(finding));
  const approvals = findings.filter(isApproval);
  return (
    <div className="audit-sections">
      <Card
        title="Rule notes"
        level={3}
        actions={
          <Badge tone={notes.length ? "warning" : "success"}>
            {notes.length} {notes.length === 1 ? "note" : "notes"}
          </Badge>
        }
      >
        {noteGroups.length ? (
          noteGroups.map((group) => (
            <section key={group.name} className="audit-group">
              <div className="audit-group-heading">
                <h4>{group.name}</h4>
                <span className="count-pill">{group.items.length}</span>
              </div>
              <ul className="audit-list">
                {group.items.map((note, index) => (
                  <li key={`${group.name}-${index}`}>
                    <p>{note.note}</p>
                  </li>
                ))}
              </ul>
            </section>
          ))
        ) : (
          <p className="resolved-note">No rule notes.</p>
        )}
      </Card>
      <Card title="Terms" level={3}>
        <dl className="audit-terms">
          {AUDIT_TERMS.map((term) => (
            <div key={term.decision}>
              <dt>
                <Badge tone={decisionTone(term.decision)}>
                  {decisionLabel(term.decision)}
                </Badge>
              </dt>
              <dd>{term.meaning}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <FindingCard
        title="AI findings"
        empty="No AI findings."
        findings={reviewNotes}
        tone="info"
        noun="finding"
      />
      <FindingCard
        title="AI approvals"
        empty="No AI approvals."
        findings={approvals}
        tone="warning"
        noun="approval"
      />
    </div>
  );
}
function FindingCard({
  title,
  empty,
  findings,
  tone,
  noun,
}: {
  title: string;
  empty: string;
  findings: AuditFinding[];
  tone: Tone;
  noun: string;
}) {
  const groups = groupBy(findings, (finding) => finding.file);
  return (
    <Card
      title={title}
      level={3}
      actions={
        <Badge tone={findings.length ? tone : "neutral"}>
          {findings.length} {findings.length === 1 ? noun : `${noun}s`}
        </Badge>
      }
    >
      {groups.length ? (
        groups.map((group) => (
          <section key={group.name} className="audit-group">
            <div className="audit-group-heading">
              <h4>{group.name}</h4>
              <span className="count-pill">{group.items.length}</span>
            </div>
            <ul className="audit-list">
              {group.items.map((finding, index) => (
                <li key={`${group.name}-${index}`}>
                  <div>
                    <p>{finding.note}</p>
                    {finding.lines ? (
                      <p className="hint">{finding.lines}</p>
                    ) : null}
                    {finding.suggestion ? (
                      <pre className="suggestion-code">
                        {finding.suggestion}
                      </pre>
                    ) : null}
                  </div>
                  <Badge tone={decisionTone(finding.decision)}>
                    {decisionLabel(finding.decision)}
                  </Badge>
                </li>
              ))}
            </ul>
          </section>
        ))
      ) : (
        <p className="resolved-note">{empty}</p>
      )}
    </Card>
  );
}
function groupBy<T>(items: T[], nameOf: (item: T) => string) {
  const groups: { name: string; items: T[] }[] = [];
  for (const item of items) {
    const name = nameOf(item);
    const current = groups.find((group) => group.name === name);
    if (current) current.items.push(item);
    else groups.push({ name, items: [item] });
  }
  return groups;
}
function decisionTone(decision: AuditDecision): Tone {
  if (decision === "approved") return "success";
  if (decision === "declined") return "danger";
  if (decision === "open") return "warning";
  if (decision === "supported") return "info";
  return "neutral";
}
