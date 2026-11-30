"use client";
import { useMemo, useRef, useState } from "react";
import { AlertTriangle } from "lucide-react";
import type { SourceFile } from "@/types/api";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { TextPreview } from "@/components/ui/TextPreview";
import { groupReviewNotes } from "@/lib/review-notes";
import {
  buildSourceLocations,
  type SourceLocation,
} from "@/lib/source-locations";
export function ReviewNotes({
  notes,
  source,
  files,
  onJumpLine,
}: {
  notes: string[];
  source?: SourceFile;
  files: SourceFile[];
  onJumpLine: (line: number, converterLine?: number | null) => void;
}) {
  const locate = useMemo(
    () => (source ? buildSourceLocations(source, files) : () => null),
    [source, files],
  );
  const [preview, setPreview] = useState<SourceLocation | null>(null);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const dialog = useRef<HTMLDialogElement>(null);
  const groups = useMemo(() => groupReviewNotes(notes), [notes]);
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
              {groups.map((group) => (
                <details
                  key={group.title}
                  className="review-group"
                  open={Boolean(openGroups[group.title])}
                  onToggle={(event) => {
                    const isOpen = event.currentTarget.open;
                    setOpenGroups((prev) => ({
                      ...prev,
                      [group.title]: isOpen,
                    }));
                  }}
                >
                  <summary>
                    <AlertTriangle size={17} aria-hidden="true" /> {group.title}{" "}
                    <span className="count-pill">{group.notes.length}</span>
                  </summary>
                  <p className="hint">{group.guide}</p>
                  <ul>
                    {group.notes.map((note, i) => {
                      const location = locate(note.text);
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
                        </li>
                      );
                    })}
                  </ul>
                </details>
              ))}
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
