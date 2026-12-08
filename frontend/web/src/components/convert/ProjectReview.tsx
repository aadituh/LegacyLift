import { useState } from "react";
import { CheckCircle2, Code2, ShieldCheck } from "lucide-react";
import type { ReviewDecision, SourceFile } from "@/types/api";
import type { useConversion } from "@/hooks/useConversion";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { formatLineList } from "@/lib/format";
import { DependencyCard } from "./DependencyCard";
import { VerificationResult } from "./VerificationResult";
import { AiReviewCard } from "./AiReviewCard";
import { ReviewNotes } from "./ReviewNotes";
import { calledProgramReports } from "@/lib/audit-report";
export function ProjectReview({
  conversion: c,
  source,
  files,
  onJumpLine,
  onJumpPythonLine,
}: {
  conversion: ReturnType<typeof useConversion>;
  source?: SourceFile;
  files: SourceFile[];
  onJumpLine: (line: number, converterLine?: number | null) => void;
  onJumpPythonLine?: (sourceName: string, pythonLines: number[]) => void;
}) {
  const [lastApplied, setLastApplied] = useState<{
    sourceName: string;
    pythonName: string;
    lines: number[];
  } | null>(null);
  const current = c.results[c.selectedIndex];
  const called = calledProgramReports(
    c.verification,
    c.analysis?.dependencies,
  ).find((file) => file.program === source?.name);
  async function handleDecide(
    pythonName: string,
    lines: number[],
    decision: ReviewDecision["decision"],
  ) {
    const ok = await c.decideSuggestion(pythonName, lines, decision);
    if (!ok) return;
    if (decision === "approve") {
      const targetSource =
        c.results.find((item) => item.python_name === pythonName)
          ?.source_name ??
        source?.name ??
        "";
      if (targetSource && lines.length) {
        setLastApplied({ sourceName: targetSource, pythonName, lines });
        onJumpPythonLine?.(targetSource, lines);
      }
    } else if (lastApplied?.pythonName === pythonName) {
      setLastApplied(null);
    }
  }
  const hasApprovals = c.decisions.some((d) => d.decision === "approve");
  const reviewConcerns = (c.review?.files ?? []).reduce(
    (sum, item) => sum + (item.concerns ?? []).length,
    0,
  );
  const needsReverify =
    hasApprovals && !c.verification && c.busy !== "verifying";
  return (
    <div className="project-review-flow">
      <DependencyCard
        key={source?.name ?? "none"}
        fileName={source?.name ?? ""}
        analysis={c.analysis}
        files={files}
        onJumpLine={onJumpLine}
        onSelectProgram={(programName) => {
          const index = c.results.length
            ? c.results.findIndex((item) => item.source_name === programName)
            : files
                .filter((file) => file.kind === "program")
                .findIndex((file) => file.name === programName);
          if (index >= 0) c.select(index);
        }}
      />
      {(c.review || hasApprovals) && (
        <div
          className="review-workflow-bar"
          role="region"
          aria-label="Review and verify workflow"
        >
          <div className="workflow-steps">
            <span className={`workflow-pill ${c.review ? "done" : ""}`}>
              <CheckCircle2 size={15} aria-hidden="true" />
              1. AI review{" "}
              {reviewConcerns
                ? `(${reviewConcerns} concern${reviewConcerns === 1 ? "" : "s"})`
                : "(clear)"}
            </span>
            <span
              className={`workflow-pill ${hasApprovals ? "done" : "current"}`}
            >
              <CheckCircle2 size={15} aria-hidden="true" />
              2. Human decision {hasApprovals ? "(applied)" : "(pending)"}
            </span>
            <span
              className={`workflow-pill ${
                c.verification?.status === "verified"
                  ? "done"
                  : needsReverify
                    ? "current"
                    : ""
              }`}
            >
              <ShieldCheck size={15} aria-hidden="true" />
              3. Verify fix{" "}
              {c.verification?.status === "verified"
                ? "(verified)"
                : needsReverify
                  ? "(ready)"
                  : ""}
            </span>
          </div>
          <div className="actions">
            {lastApplied && onJumpPythonLine && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() =>
                  onJumpPythonLine(lastApplied.sourceName, lastApplied.lines)
                }
              >
                <Code2 size={15} aria-hidden="true" />
                Jump to {lastApplied.pythonName} line{" "}
                {formatLineList(lastApplied.lines)}
              </Button>
            )}
            {needsReverify && (
              <Button
                size="sm"
                variant="primary"
                disabled={!c.ready || Boolean(c.busy)}
                isPending={c.busy === "verifying"}
                onClick={c.verify}
              >
                <ShieldCheck size={15} aria-hidden="true" />
                Verify reviewed Python
              </Button>
            )}
          </div>
        </div>
      )}
      {current && (
        <div className="review-decision-row">
          <section id="review-findings" className="review-findings">
            <ReviewNotes
              key={source?.name ?? current.python_name}
              notes={current.notes}
              source={source}
              files={files}
              python={c.originalPython[current.python_name] ?? current.python}
              pythonName={current.python_name}
              findings={
                c.review?.files.find(
                  (file) =>
                    file.python_name === current.python_name ||
                    file.source_name === source?.name,
                )?.concerns
              }
              decisions={c.decisions}
              disabled={!c.ready || Boolean(c.busy)}
              isDeciding={c.busy === "deciding"}
              onDecide={handleDecide}
              onJumpLine={onJumpLine}
              onJumpPythonLine={
                onJumpPythonLine && source
                  ? (lines) => onJumpPythonLine(source.name, lines)
                  : undefined
              }
            />
          </section>
          <div className="review-checks">
            <div id="verification">
              {needsReverify ? (
                <Card
                  className="verification-result"
                  title={`Verification for ${source?.name ?? current.source_name}`}
                  actions={<ShieldCheck size={21} aria-hidden="true" />}
                >
                  <div className="verification-summary">
                    <Badge tone="warning">Re-verify needed</Badge>
                    <span className="muted">
                      Approved fix applied to {current.python_name}. Run
                      verification to confirm the updated Python matches COBOL.
                    </span>
                  </div>
                  <div className="reverify">
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={!c.ready || Boolean(c.busy)}
                      onClick={c.verify}
                    >
                      <ShieldCheck size={16} aria-hidden="true" />
                      Verify reviewed Python
                    </Button>
                  </div>
                </Card>
              ) : (
                <VerificationResult
                  fileName={source?.name ?? ""}
                  verification={c.verification}
                  isVerifying={c.busy === "verifying"}
                  calledBy={called?.caller}
                />
              )}
            </div>
            {!needsReverify && (
              <div className="reverify">
                <p className="hint">
                  {c.decisions.length
                    ? "Verification runs the reviewed Python using your project’s test data."
                    : "Verification compares the saved generated draft using your project’s test data."}
                </p>
                <Button
                  size="sm"
                  disabled={!c.ready || Boolean(c.busy)}
                  onClick={c.verify}
                >
                  <ShieldCheck size={16} aria-hidden="true" />
                  Run verification again
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
      <AiReviewCard
        review={c.review}
        isReviewing={c.busy === "reviewing"}
        fileName={source?.name}
        draftPython={c.originalPython}
        decisions={c.decisions}
        disabled={!c.ready || Boolean(c.busy)}
        isDeciding={c.busy === "deciding"}
        onDecide={handleDecide}
        onJumpPythonLine={onJumpPythonLine}
        onRestoreDraft={
          current ? () => c.restoreDraft(current.python_name) : undefined
        }
        onRestoreAllDrafts={c.restoreAllDrafts}
      />
    </div>
  );
}
