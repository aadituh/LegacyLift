import type { AIReviewResponse, ReviewDecision } from "@/types/api";
import { Sparkles } from "lucide-react";
import { Card } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Spinner";
import { formatLineList } from "@/lib/format";
import { sameLines } from "@/lib/saved-python";
export function AiReviewCard({
  review,
  isReviewing,
  fileName,
  decisions = [],
  disabled = false,
  onDecide,
  onRestoreDraft,
}: {
  review: AIReviewResponse | null;
  isReviewing: boolean;
  fileName?: string;
  decisions?: ReviewDecision[];
  disabled?: boolean;
  onDecide?: (
    pythonName: string,
    lines: number[],
    decision: ReviewDecision["decision"],
  ) => void;
  onRestoreDraft?: () => void;
}) {
  if (!review && !isReviewing) return null;
  const concerns =
    review?.files.reduce((n, f) => n + (f.concerns ?? []).length, 0) ?? 0;
  return (
    <Card
      title="AI review"
      actions={
        <div className="actions">
          {onRestoreDraft && decisions.length > 0 && (
            <Button
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => {
                if (
                  window.confirm(
                    "Restore the rule-based draft? Approved suggestions will be removed from the Python.",
                  )
                )
                  onRestoreDraft();
              }}
            >
              Restore draft
            </Button>
          )}
          <Sparkles size={21} aria-hidden="true" />
        </div>
      }
    >
      <div aria-busy={isReviewing}>
        {isReviewing ? (
          <Skeleton label="AI review is running." />
        ) : (
          <>
            <div className="verification-summary">
              <Badge tone={concerns ? "warning" : "success"}>
                {concerns ? `${concerns} concerns` : "Clear"}
              </Badge>
              {review?.model && <span className="muted">{review.model}</span>}
            </div>
            {review?.routing_note && (
              <p className="hint routing-note">{review.routing_note}</p>
            )}
            <p className="hint">
              Approve a suggestion to put it in the Python beside the COBOL.
              Decline keeps the rule-based line.
            </p>
            {review?.files.map((file) => (
              <details
                className="review-file ai-file-group"
                key={file.source_name}
                open={!fileName || fileName === file.source_name}
              >
                <summary>
                  {file.source_name}
                  <span className="count-pill">
                    {(file.concerns ?? []).length} concerns
                  </span>
                </summary>
                {!(file.concerns ?? []).length ? (
                  <p className="resolved-note">No concerns.</p>
                ) : (
                  <ul>
                    {(file.concerns ?? []).map((f, i) => {
                      const choice = decisions.find(
                        (item) =>
                          item.python_name === file.python_name &&
                          sameLines(item.python_lines, f.python_lines),
                      );
                      return (
                        <li key={i}>
                          <p>{f.detail}</p>
                          <p className="hint">
                            COBOL lines {formatLineList(f.cobol_lines)} ·
                            Python lines {formatLineList(f.python_lines)}
                          </p>
                          {f.suggestion ? (
                            <>
                              <pre className="suggestion-code">
                                {f.suggestion}
                              </pre>
                              <div className="suggestion-actions">
                                <Button
                                  size="sm"
                                  variant={
                                    choice?.decision === "approve"
                                      ? "primary"
                                      : "secondary"
                                  }
                                  disabled={disabled || !onDecide}
                                  aria-pressed={choice?.decision === "approve"}
                                  onClick={() =>
                                    onDecide?.(
                                      file.python_name,
                                      f.python_lines ?? [],
                                      "approve",
                                    )
                                  }
                                >
                                  Approve
                                </Button>
                                <Button
                                  size="sm"
                                  variant={
                                    choice?.decision === "decline"
                                      ? "primary"
                                      : "secondary"
                                  }
                                  disabled={disabled || !onDecide}
                                  aria-pressed={choice?.decision === "decline"}
                                  onClick={() =>
                                    onDecide?.(
                                      file.python_name,
                                      f.python_lines ?? [],
                                      "decline",
                                    )
                                  }
                                >
                                  Decline
                                </Button>
                                {choice && (
                                  <span className="hint">
                                    {choice.decision === "approve"
                                      ? "In the Python"
                                      : "Rule-based line kept"}
                                  </span>
                                )}
                              </div>
                            </>
                          ) : (
                            <p className="hint">No safe replacement.</p>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
                {Boolean((file.matches ?? []).length) && (
                  <details>
                    <summary>
                      Supported behaviors ({(file.matches ?? []).length})
                    </summary>
                    <ul>
                      {(file.matches ?? []).map((f, i) => (
                        <li key={i}>
                          {f.detail}
                          <p className="hint">
                            COBOL lines {formatLineList(f.cobol_lines)} ·
                            Python lines {formatLineList(f.python_lines)}
                          </p>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </details>
            ))}
          </>
        )}
      </div>
    </Card>
  );
}
