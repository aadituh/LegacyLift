"use client";
import { useState } from "react";
import Link from "next/link";
import { ArrowRightLeft, Sparkles, Info } from "lucide-react";
import { useBatchConversion } from "@/hooks/useBatchConversion";
import { PageHeader } from "@/components/ui/PageHeader";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { FileInputButton } from "@/components/ui/FileInputButton";
import { ProgressStatus } from "@/components/layout/ProgressStatus";
import { FileTabs } from "@/components/convert/FileTabs";
import { CodePanel } from "@/components/convert/CodePanel";
import { ConversionProgress } from "@/components/convert/ConversionProgress";
import { ReviewNotes } from "@/components/convert/ReviewNotes";
import { DownloadList } from "@/components/export/DownloadList";
import { pythonTodoLine } from "@/lib/review-notes";
export function BatchScreen() {
  const b = useBatchConversion(),
    current = b.batchResults[b.batchIndex];
  const busy = Boolean(b.busy);
  const [focusLine, setFocusLine] = useState<{
    line: number;
    pythonLine: number | null;
    tick: number;
    index: number;
  } | null>(null);
  const batchFile = b.batchFiles[b.batchIndex];
  const batchSource =
    batchFile && b.batchSources[b.batchIndex] !== undefined
      ? {
          id: `batch-${b.batchIndex}`,
          name: batchFile.name,
          kind: "program" as const,
          content: b.batchSources[b.batchIndex],
        }
      : undefined;
  return (
    <>
      <PageHeader
        title="A quick lift for your code."
        description="Convert a few standalone programs. No project needed."
        eyebrow="TOOLS / BATCH CONVERSION"
        actions={
          <Link href="/upload" className="text-link">
            Working with dependencies? Use a project →
          </Link>
        }
      />
      <ProgressStatus />
      <Card
        title="Choose your COBOL files"
        eyebrow="SMALL FILES. NEW POSSIBILITIES."
      >
        <p className="muted">
          These files are converted on their own and are not added to a project.
          Batch: up to 5 UTF-8 .cbl/.cob files, 200 KB each.
        </p>
        <div className="batch-actions">
          <FileInputButton
            label="Choose COBOL files"
            accept=".cbl,.cob"
            disabled={busy}
            onFiles={b.choose}
          />
          <Button onClick={b.loadSample} disabled={busy}>
            <Sparkles size={17} aria-hidden="true" />
            Load small sample
          </Button>
          <Button
            variant="primary"
            onClick={b.convert}
            disabled={busy || !b.ready || !b.batchFiles.length}
            isPending={b.busy === "batch-converting"}
          >
            <ArrowRightLeft size={17} aria-hidden="true" />
            {b.busy === "batch-converting" ? "Converting…" : "Convert files"}
          </Button>
        </div>
        {!b.ready && (
          <p className="hint">
            Connect the API to convert. You can still choose files or load the
            sample.
          </p>
        )}
      </Card>
      {b.busy === "batch-converting" && <ConversionProgress />}
      <div className={b.batchFiles.length ? "convert-files" : undefined}>
        {b.batchFiles.length > 0 && (
          <FileTabs
            labels={b.batchFiles.map((f) => ({ name: f.name }))}
            selectedIndex={b.batchIndex}
            onSelect={b.select}
          />
        )}
        <div className="convert-file-main">
          <CodePanel
            sourceName={batchFile?.name}
            cobol={b.batchSources[b.batchIndex]}
            python={current?.python}
            pythonName={current?.python_name}
            status={current ? "Draft" : undefined}
            edited={Boolean(
              current &&
              current.python !== b.batchOriginal[current.python_name],
            )}
            onEditPython={b.editPython}
            onRevertPython={b.revertPython}
            focusLine={focusLine?.index === b.batchIndex ? focusLine : null}
            pythonFocusLine={
              focusLine?.index === b.batchIndex && focusLine.pythonLine
                ? { line: focusLine.pythonLine, tick: focusLine.tick }
                : null
            }
            emptyCobolText="Choose COBOL files or load a sample."
          />
          {current?.notes.length ? (
            <ReviewNotes
              notes={current.notes}
              source={batchSource}
              files={batchSource ? [batchSource] : []}
              onJumpLine={(line, converterLine) => {
                setFocusLine((prev) => ({
                  line,
                  pythonLine:
                    converterLine && current.python
                      ? pythonTodoLine(current.python, converterLine)
                      : null,
                  tick: (prev?.tick ?? 0) + 1,
                  index: b.batchIndex,
                }));
              }}
            />
          ) : null}
          <DownloadList
            files={b.batchResults}
            selectedIndex={b.batchIndex}
            showReport={false}
            onDownloadPython={b.downloadPython}
          />
        </div>
      </div>
      <p className="notice">
        <Info size={18} aria-hidden="true" />
        <span>
          Verify — projects only. Batch files and local edits stay in this tab
          and are cleared on refresh.
        </span>
      </p>
    </>
  );
}
