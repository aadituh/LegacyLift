"use client";
import { useEffect, useRef, useState } from "react";
import type { AIReviewResponse, ReviewDecision } from "@/types/api";
import { Sparkles } from "lucide-react";
import { Card } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Spinner";
import { formatLineList } from "@/lib/format";
import { sameLines } from "@/lib/saved-python";
import { SuggestionBlocks } from "./SuggestionBlocks";
export function AiReviewCard({
  review,
  isReviewing,
  fileName,
  draftPython = {},
  decisions = [],
  disabled = false,
  isDeciding = false,
  onDecide,
  onJumpPythonLine,
  onRestoreDraft,
  onRestoreAllDrafts,
}: {
  review: AIReviewResponse | null;
  isReviewing: boolean;
  fileName?: string;
  draftPython?: Record<string, string>;
  decisions?: ReviewDecision[];
  disabled?: boolean;
  isDeciding?: boolean;
  onDecide?: (
    pythonName: string,
    lines: number[],
    decision: ReviewDecision["decision"],
  ) => void;
  onJumpPythonLine?: (sourceName: string, pythonLines: number[]) => void;
  onRestoreDraft?: () => void;
  onRestoreAllDrafts?: () => void;
}) {
  const listRef = useRef<HTMLDivElement>(null);
  const applying = useRef(false);
  const fileNameRef = useRef(fileName);
  const [allOpen, setAllOpen] = useState(false);
  useEffect(() => {
    fileNameRef.current = fileName;
  }, [fileName]);
  useEffect(() => {
    const list = listRef.current;
    if (!list) return;
    const selected = fileNameRef.current;
    applying.current = true;
    list.querySelectorAll<HTMLDetailsElement>("details").forEach((group) => {
      const top = group.classList.contains("ai-file-group");
      group.open = top && (!selected || group.dataset.file === selected);
    });
    applying.current = false;
    setAllOpen(false);
  }, [review?.run_id]);
  useEffect(() => {
    const list = listRef.current;
    if (!list || !fileName) return;
    const selected = [
      ...list.querySelectorAll<HTMLDetailsElement>(
        ":scope > details.ai-file-group",
      ),
    ].find((group) => group.dataset.file === fileName);
    if (selected && !selected.open) selected.open = true;
  }, [fileName]);
  if (!review && !isReviewing) return null;
  const files = review?.files ?? [];
  const concerns = files.reduce((n, f) => n + (f.concerns ?? []).length, 0);
  const openPython = files.find(
    (file) => file.source_name === fileName,
  )?.python_name;
  const canRestoreSelected =
    !!openPython && decisions.some((item) => item.python_name === openPython);
  const canRestoreAll = decisions.length > 0;
  const approved = files.reduce(
    (count, file) =>
      count +
      (file.concerns ?? []).filter((concern) =>
        decisions.some(
          (item) =>
            item.decision === "approve" &&
            item.python_name === file.python_name &&
            sameLines(item.python_lines, concern.python_lines),
        ),
      ).length,
    0,
  );
  const concernLabel = concerns
    ? `${concerns} ${concerns === 1 ? "concern" : "concerns"}${
        approved ? ` · ${approved} approved` : ""
      }`
    : "Clear";
  function setEveryDetails(open: boolean) {
    applying.current = true;
    listRef.current?.querySelectorAll("details").forEach((group) => {
      group.open = open;
    });
    applying.current = false;
    setAllOpen(open);
  }
  return (
    <Card
      className="ai-review-card"
      title={
        <span className="card-title-row">
          {"AI review "}
          <Badge>All files</Badge>
        </span>
      }
      actions={
        <div className="actions">
          {files.length > 1 && !isReviewing && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setEveryDetails(!allOpen)}
            >
              {allOpen ? "Collapse all" : "Expand all"}
            </Button>
          )}
          {!isReviewing && (
            <Badge tone={concerns ? "warning" : "success"}>
              {concernLabel}
            </Badge>
          )}
          {onRestoreDraft && canRestoreSelected && (
            <Button
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => {
                if (
                  window.confirm(
                    "Restore the rule-based draft for the selected file? Approved suggestions in this file will be removed.",
                  )
                )
                  onRestoreDraft();
              }}
            >
              Restore selected draft
            </Button>
          )}
          {onRestoreAllDrafts && canRestoreAll && (
            <Button
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => {
                if (
                  window.confirm(
                    "Restore the rule-based drafts for every file? Approved suggestions in every file will be removed.",
                  )
                )
                  onRestoreAllDrafts();
              }}
            >
              Restore all drafts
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
            {review?.model && (
              <div className="verification-summary">
                <span className="muted">{review.model}</span>
              </div>
            )}
            {review?.routing_note && (
              <p className="hint routing-note">{review.routing_note}</p>
            )}
            <p className="hint">
              Approve a suggestion to put it in the Python beside the COBOL.
              Decline keeps the rule-based line.
            </p>
            <div ref={listRef}>
              {files.map((file) => (
                <details
                  className="review-file ai-file-group"
                  key={file.source_name}
                  data-file={file.source_name}
                  onToggle={() => {
                    if (applying.current) return;
                    const groups = [
                      ...(listRef.current?.querySelectorAll<HTMLDetailsElement>(
                        ":scope > details.ai-file-group",
                      ) ?? []),
                    ];
                    setAllOpen(
                      groups.length > 0 && groups.every((group) => group.open),
                    );
                  }}
                >
                  <summary>
                    <span>{file.source_name}</span>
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
                                <SuggestionBlocks
                                  draft={draftPython[file.python_name] ?? ""}
                                  lines={f.python_lines}
                                  suggestion={f.suggestion}
                                />
                                <div className="suggestion-actions">
                                  <Button
                                    size="sm"
                                    variant={
                                      choice?.decision === "approve"
                                        ? "primary"
                                        : "secondary"
                                    }
                                    disabled={
                                      disabled ||
                                      !onDecide ||
                                      choice?.decision === "approve"
                                    }
                                    isPending={isDeciding}
                                    aria-pressed={
                                      choice?.decision === "approve"
                                    }
                                    onClick={() =>
                                      onDecide?.(
                                        file.python_name,
                                        f.python_lines ?? [],
                                        "approve",
                                      )
                                    }
                                  >
                                    {isDeciding ? "Applying…" : "Approve"}
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    disabled={
                                      disabled ||
                                      !onDecide ||
                                      choice?.decision === "decline"
                                    }
                                    aria-pressed={
                                      choice?.decision === "decline"
                                    }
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
                                    <Badge
                                      tone={
                                        choice.decision === "approve"
                                          ? "success"
                                          : "info"
                                      }
                                    >
                                      {choice.decision === "approve"
                                        ? "In the Python"
                                        : "Rule-based line kept"}
                                    </Badge>
                                  )}
                                  {choice?.decision === "approve" &&
                                    onJumpPythonLine &&
                                    (f.python_lines?.length ?? 0) > 0 && (
                                      <Button
                                        size="sm"
                                        variant="ghost"
                                        onClick={() =>
                                          onJumpPythonLine(
                                            file.source_name,
                                            f.python_lines ?? [],
                                          )
                                        }
                                      >
                                        Show line{" "}
                                        {formatLineList(f.python_lines)}
                                      </Button>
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
            </div>
          </>
        )}
      </div>
    </Card>
  );
}
