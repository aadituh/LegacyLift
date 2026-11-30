import type { DependencyLink, VerifyResponse } from "@/types/api";
import type {
  AuditDecision,
  AuditFinding,
  AuditRuleNote,
} from "@/lib/audit-report";
import { calledProgramReports, isApproval } from "@/lib/audit-report";
import { VerificationResult } from "./VerificationResult";
import { EmptyState } from "@/components/ui/EmptyState";
import { Card } from "@/components/ui/Card";
import { Badge, type Tone } from "@/components/ui/Badge";
export function AuditReport({
  verification,
  isVerifying,
  dependencies,
  notes = [],
  findings = [],
}: {
  verification: VerifyResponse | null;
  isVerifying: boolean;
  dependencies: DependencyLink[];
  notes?: AuditRuleNote[];
  findings?: AuditFinding[];
}) {
  const called = calledProgramReports(verification, dependencies);
  return (
    <section className="audit-report">
      <h2>Audit report</h2>
      <div className="stack">
        {isVerifying ? (
          <p role="status">Verification is running.</p>
        ) : !verification ? (
          <EmptyState>
            Convert this project before viewing the report.
          </EmptyState>
        ) : (
          <>
            {verification.files.map((file) => (
              <VerificationResult
                key={file.source_name}
                fileName={file.source_name}
                verification={verification}
                level={3}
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
const AUDIT_TERMS: { decision: AuditDecision; meaning: string }[] = [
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
function decisionLabel(decision: AuditDecision) {
  if (decision === "approved") return "Approved";
  if (decision === "declined") return "Declined";
  if (decision === "open") return "Open";
  if (decision === "supported") return "Supported";
  return "No replacement";
}
function decisionTone(decision: AuditDecision): Tone {
  if (decision === "approved") return "success";
  if (decision === "declined") return "danger";
  if (decision === "open") return "warning";
  if (decision === "supported") return "info";
  return "neutral";
}
