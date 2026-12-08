import {
  FileCode2,
  Download,
  FileArchive,
  FileSpreadsheet,
  FileText,
} from "lucide-react";
import type { ConvertedFile, VerifyResponse } from "@/types/api";
import { saveBlob } from "@/lib/download";
import { zipTextFiles } from "@/lib/zip";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
export function DownloadList({
  files,
  selectedIndex = 0,
  verification,
  showReport = true,
  activePreview,
  onDownloadPython,
  onDownloadReport,
  onDownloadSnapshot,
  onPreview,
  onPreviewCsv,
  onPreviewPdf,
}: {
  files: ConvertedFile[];
  selectedIndex?: number;
  verification?: VerifyResponse | null;
  showReport?: boolean;
  activePreview?: string;
  onDownloadPython: (index: number) => void;
  onDownloadReport?: () => void;
  onDownloadSnapshot?: () => void;
  onPreview?: (index: number) => void;
  onPreviewCsv?: () => void;
  onPreviewPdf?: () => void;
}) {
  function downloadAll() {
    saveBlob(
      zipTextFiles(
        files.map((file) => ({ name: file.python_name, text: file.python })),
      ),
      "python-drafts.zip",
    );
  }
  const showingReport = activePreview === "csv" || activePreview === "pdf";
  return (
    <Card title="Downloads" actions={<Download size={21} aria-hidden="true" />}>
      {!files.length ? (
        <EmptyState>
          Convert a program first. The Python files will show up here.
        </EmptyState>
      ) : (
        <ul className="download-list">
          {files.map((file, i) => (
            <li
              className={
                !showingReport && selectedIndex === i ? "selected" : ""
              }
              key={file.python_name}
            >
              <span className="file-icon program">
                <FileCode2 size={22} aria-hidden="true" />
              </span>
              <div>
                <h3>{file.python_name}</h3>
                <p className="hint">Python draft · from {file.source_name}</p>
              </div>
              {onPreview && (
                <Button size="sm" onClick={() => onPreview(i)}>
                  Preview<span className="sr-only"> {file.python_name}</span>
                </Button>
              )}
              <Button size="sm" onClick={() => onDownloadPython(i)}>
                <Download size={16} aria-hidden="true" />
                Download .py<span className="sr-only"> {file.python_name}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
      {files.length > 1 && (
        <div className="download-all">
          <span className="file-icon program">
            <FileArchive size={22} aria-hidden="true" />
          </span>
          <div>
            <h3>python-drafts.zip</h3>
            <p className="hint">
              Every Python file on this page, including local edits.
            </p>
          </div>
          <Button size="sm" onClick={downloadAll}>
            <Download size={16} aria-hidden="true" />
            Download .zip<span className="sr-only"> of every Python file</span>
          </Button>
        </div>
      )}
      {showReport && (
        <div
          className={`report-download ${activePreview === "csv" ? "selected" : ""}`}
        >
          <span className="file-icon data">
            <FileSpreadsheet size={22} aria-hidden="true" />
          </span>
          <div>
            <h3>audit-report.csv</h3>
            <p className="hint">
              {verification
                ? "Saved draft verification · output comparison"
                : "Verify the project first to include output comparison."}
            </p>
          </div>
          {onPreviewCsv && (
            <Button size="sm" onClick={onPreviewCsv}>
              Preview<span className="sr-only"> audit-report.csv</span>
            </Button>
          )}
          <Button size="sm" onClick={onDownloadReport} disabled={!verification}>
            <Download size={16} aria-hidden="true" />
            Download .csv
          </Button>
        </div>
      )}
      {showReport && onDownloadSnapshot && (
        <div
          className={`report-download ${activePreview === "pdf" ? "selected" : ""}`}
        >
          <span className="file-icon data">
            <FileText size={22} aria-hidden="true" />
          </span>
          <div>
            <h3>audit-report.pdf</h3>
            <p className="hint">
              Full audit report. Text can be selected, and every comparison line
              is included.
            </p>
          </div>
          {onPreviewPdf && (
            <Button size="sm" onClick={onPreviewPdf}>
              Preview<span className="sr-only"> audit-report.pdf</span>
            </Button>
          )}
          <Button size="sm" onClick={onDownloadSnapshot}>
            <Download size={16} aria-hidden="true" />
            Download .pdf
          </Button>
        </div>
      )}
    </Card>
  );
}
