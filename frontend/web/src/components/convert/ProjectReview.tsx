import { ShieldCheck } from "lucide-react";
import type { SourceFile } from "@/types/api";
import type { useConversion } from "@/hooks/useConversion";
import { Button } from "@/components/ui/Button";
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
}: {
  conversion: ReturnType<typeof useConversion>;
  source?: SourceFile;
  files: SourceFile[];
  onJumpLine: (line: number, converterLine?: number | null) => void;
}) {
  const current = c.results[c.selectedIndex];
  const called = calledProgramReports(
    c.verification,
    c.analysis?.dependencies,
  ).find((file) => file.program === source?.name);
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
              onDecide={c.decideSuggestion}
              onJumpLine={onJumpLine}
            />
          </section>
          <div className="review-checks">
            <div id="verification">
              <VerificationResult
                fileName={source?.name ?? ""}
                verification={c.verification}
                isVerifying={c.busy === "verifying"}
                calledBy={called?.caller}
              />
            </div>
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
        onDecide={c.decideSuggestion}
        onRestoreDraft={
          current ? () => c.restoreDraft(current.python_name) : undefined
        }
        onRestoreAllDrafts={c.restoreAllDrafts}
      />
    </div>
  );
}
