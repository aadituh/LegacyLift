import type { DependencyLink, VerifyResponse } from "@/types/api";
import type {
  AuditDecision,
  AuditFinding,
  AuditRuleNote,
} from "@/lib/audit-report";
import { calledProgramReports } from "@/lib/audit-report";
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
  const findingGroups = groupBy(findings, (finding) => finding.file);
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
      <Card
        title="AI findings"
        level={3}
        actions={
          <Badge tone={findings.length ? "info" : "neutral"}>
            {findings.length} {findings.length === 1 ? "finding" : "findings"}
          </Badge>
        }
      >
        {findingGroups.length ? (
          findingGroups.map((group) => (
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
          <p className="resolved-note">No AI findings.</p>
        )}
      </Card>
    </div>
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
function decisionLabel(decision: AuditDecision) {
  if (decision === "approved") return "Approved";
  if (decision === "declined") return "Declined";
  return "Open";
}
function decisionTone(decision: AuditDecision): Tone {
  if (decision === "approved") return "success";
  if (decision === "declined") return "danger";
  return "warning";
}
