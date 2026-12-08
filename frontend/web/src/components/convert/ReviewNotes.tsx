"use client";
import { useMemo, useRef, useState } from "react";
import { AlertTriangle } from "lucide-react";
import type { LineFinding, ReviewDecision, SourceFile } from "@/types/api";
import { Badge } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { TextPreview } from "@/components/ui/TextPreview";
import { formatLineList } from "@/lib/format";
import { groupReviewNotes, mapSuggestionsToNotes } from "@/lib/review-notes";
import { sameLines } from "@/lib/saved-python";
import { SuggestionBlocks } from "./SuggestionBlocks";
import {
  buildSourceLocations,
  type SourceLocation,
} from "@/lib/source-locations";
export function ReviewNotes({
  notes,
  source,
  files,
  onJumpLine,
  python = "",
  findings = [],
  pythonName = "",
  decisions = [],
  disabled = false,
  isDeciding = false,
  onDecide,
  onJumpPythonLine,
}: {
  notes: string[];
  source?: SourceFile;
  files: SourceFile[];
  onJumpLine: (line: number, converterLine?: number | null) => void;
  python?: string;
  findings?: LineFinding[];
  pythonName?: string;
  decisions?: ReviewDecision[];
  disabled?: boolean;
  isDeciding?: boolean;
  onDecide?: (
    pythonName: string,
    lines: number[],
    decision: ReviewDecision["decision"],
  ) => void;
  onJumpPythonLine?: (pythonLines: number[]) => void;
}) {
  const locate = useMemo(
    () => (source ? buildSourceLocations(source, files) : () => null),
    [source, files],
  );
  const [preview, setPreview] = useState<SourceLocation | null>(null);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const dialog = useRef<HTMLDialogElement>(null);
  const groups = useMemo(() => groupReviewNotes(notes), [notes]);
  const notePlaces = useMemo(
    () =>
      groups.flatMap((group) =>
        group.notes.map((note) => {
          const location = locate(note.text);
          return {
            line: note.line,
            statement: note.text.replace(/^Line\s+\d+\s*:\s*/i, ""),
            sourceLine:
              location && location.file.id === source?.id
                ? location.line
                : null,
          };
        }),
      ),
    [groups, locate, source?.id],
  );
  const suggestions = useMemo(
    () => mapSuggestionsToNotes(notePlaces, python, findings),
    [notePlaces, python, findings],
  );
  const allOpen =
    groups.length > 0 && groups.every((group) => openGroups[group.title]);
  return (
    <>
      <Card
        title="Lines to review"
        actions={
          <div className="actions">
            {groups.length > 1 && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  setOpenGroups(
                    Object.fromEntries(
                      groups.map((group) => [group.title, !allOpen]),
                    ),
                  )
                }
              >
                {allOpen ? "Collapse all" : "Expand all"}
              </Button>
            )}
            <span className="badge badge-warning">{notes.length} flagged</span>
          </div>
        }
      >
        {!notes.length ? (
          <p className="resolved-note">
            No unsupported lines were flagged. Review the generated code before
            use.
          </p>
        ) : (
          <>
            <p className="hint">
              These statements need human review. Converter line numbers include
              expanded copybooks; source links take you to the original file.
            </p>
            <div className="review-groups">
              {groups.map((group, groupIndex) => {
                const placeOffset = groups
                  .slice(0, groupIndex)
                  .reduce((n, g) => n + g.notes.length, 0);
                const suggested = group.notes.some(
                  (_, i) => suggestions[placeOffset + i],
                );
                return (
                  <details
                    key={group.title}
                    className="review-group"
                    open={openGroups[group.title] ?? suggested}
                    onToggle={(event) => {
                      const isOpen = event.currentTarget.open;
                      setOpenGroups((prev) => ({
                        ...prev,
                        [group.title]: isOpen,
                      }));
                    }}
                  >
                    <summary>
                      <AlertTriangle size={17} aria-hidden="true" />{" "}
                      {group.title}{" "}
                      <span className="count-pill">{group.notes.length}</span>
                    </summary>
                    <p className="hint">{group.guide}</p>
                    <ul>
                      {group.notes.map((note, i) => {
                        const location = locate(note.text);
                        const finding = suggestions[placeOffset + i];
                        const choice = finding
                          ? decisions.find(
                              (item) =>
                                item.python_name === pythonName &&
                                sameLines(
                                  item.python_lines,
                                  finding.python_lines,
                                ),
                            )
                          : undefined;
                        return (
                          <li key={i}>
                            <div className="review-note-main">
                              <code>
                                {note.text.replace(/^Line\s+\d+\s*:\s*/i, "")}
                              </code>
                              <span className="hint">
                                {note.line
                                  ? `Converter line ${note.line}`
                                  : "Converter diagnostic"}
                              </span>
                            </div>
                            {location ? (
                              <Button
                                size="sm"
                                onClick={() => {
                                  if (location.file.id === source?.id)
                                    onJumpLine(location.line, note.line);
                                  else {
                                    setPreview(location);
                                    dialog.current?.showModal();
                                  }
                                }}
                              >
                                {location.file.id === source?.id
                                  ? `View source line ${location.line}`
                                  : `View ${location.file.name}, line ${location.line}`}
                              </Button>
                            ) : (
                              <span className="hint">
                                Locate this statement in the source; an exact
                                original location is unavailable.
                              </span>
                            )}
                            {finding?.suggestion && (
                              <div className="review-note-suggestion">
                                <SuggestionBlocks
                                  draft={python}
                                  lines={finding.python_lines}
                                  suggestion={finding.suggestion}
                                />
                                {onDecide && (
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
                                        choice?.decision === "approve"
                                      }
                                      isPending={isDeciding}
                                      aria-pressed={
                                        choice?.decision === "approve"
                                      }
                                      onClick={() =>
                                        onDecide(
                                          pythonName,
                                          finding.python_lines ?? [],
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
                                        choice?.decision === "decline"
                                      }
                                      aria-pressed={
                                        choice?.decision === "decline"
                                      }
                                      onClick={() =>
                                        onDecide(
                                          pythonName,
                                          finding.python_lines ?? [],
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
                                      (finding.python_lines?.length ?? 0) >
                                        0 && (
                                        <Button
                                          size="sm"
                                          variant="ghost"
                                          onClick={() =>
                                            onJumpPythonLine(
                                              finding.python_lines ?? [],
                                            )
                                          }
                                        >
                                          Show line{" "}
                                          {formatLineList(finding.python_lines)}
                                        </Button>
                                      )}
                                  </div>
                                )}
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </details>
                );
              })}
            </div>
          </>
        )}
      </Card>
      <dialog
        ref={dialog}
        className="file-dialog"
        aria-label="Review source preview"
      >
        <div className="dialog-heading">
          <h2>Original source location</h2>
          <Button onClick={() => dialog.current?.close()}>Close preview</Button>
        </div>
        {preview && (
          <TextPreview
            key={preview.file.id + ":" + preview.line}
            name={preview.file.name}
            text={preview.file.content}
            focusLine={preview.line}
          />
        )}
      </dialog>
    </>
  );
}
