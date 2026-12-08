"use client";
import { useState } from "react";
import { AlertTriangle, Info, ShieldCheck } from "lucide-react";
import type { VerifyResponse } from "@/types/api";
import { Card } from "@/components/ui/Card";
import { Badge, statusTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Spinner";
import { formatRunStatus, outputLines, verificationStatus } from "@/lib/format";

function VerificationErrorNotice({
  error,
  status,
  compact = false,
}: {
  error: string;
  status: string;
  compact?: boolean;
}) {
  if (status === "not_verified") {
    if (compact) return null;
    const isOff = error.includes("LEGACYLIFT_ENABLE_RUNNER");
    return (
      <div className="verification-callout warning" role="note">
        <div className="verification-callout-title">
          <Info size={16} aria-hidden="true" />
          <strong>
            {isOff
              ? "GnuCOBOL runner is turned off"
              : "GnuCOBOL runner is unavailable"}
          </strong>
        </div>
        {isOff ? (
          <ul className="verification-callout-list">
            <li>
              <strong>Full local stack:</strong> Run{" "}
              <code>docker compose up --build</code> to start the isolated
              runner container automatically.
            </li>
            <li>
              <strong>Custom API setup:</strong> Set{" "}
              <code>LEGACYLIFT_ENABLE_RUNNER=true</code> where the runner
              container is reachable.
            </li>
          </ul>
        ) : (
          <p className="verification-callout-text">{error}</p>
        )}
        <details className="verification-raw-details">
          <summary>Technical details</summary>
          <code>{error}</code>
        </details>
      </div>
    );
  }
  if (status === "mismatch" && error.trim() === "The outputs differ.") {
    return null;
  }
  return (
    <div className="verification-callout danger" role="alert">
      <div className="verification-callout-title">
        <AlertTriangle size={16} aria-hidden="true" />
        <strong>Execution error</strong>
      </div>
      <pre className="verification-error-log">{error}</pre>
    </div>
  );
}

export function VerificationResult({
  fileName,
  verification,
  isVerifying = false,
  calledBy,
  level = 2,
  compactUnavailable = false,
}: {
  fileName: string;
  verification: VerifyResponse | null;
  isVerifying?: boolean;
  calledBy?: string;
  level?: 2 | 3;
  compactUnavailable?: boolean;
}) {
  const [showAll, setShowAll] = useState(false);
  const [differencesOnly, setDifferencesOnly] = useState(false);
  if (!verification && !isVerifying) return null;
  const file = verification?.files.find((f) => f.source_name === fileName);
  const cobol = outputLines(file?.cobol_stdout ?? ""),
    python = outputLines(file?.python_stdout ?? "");
  const count = Math.max(cobol.length, python.length),
    differing = Array.from(
      { length: count },
      (_, i) => cobol[i] !== python[i],
    ).filter(Boolean).length;
  const rowIndexes = Array.from({ length: count }, (_, i) => i).filter(
    (i) => !differencesOnly || cobol[i] !== python[i],
  );
  const status = verification
    ? verificationStatus(file, verification)
    : "not_verified";
  return (
    <Card
      className="verification-result"
      title={`Verification for ${fileName}`}
      level={level}
      actions={<ShieldCheck size={21} aria-hidden="true" />}
    >
      {isVerifying ? (
        <Skeleton label="Verification is running." />
      ) : calledBy && !file ? (
        <p className="notice">
          {fileName} runs inside {calledBy}. Its output is checked with the
          caller.
        </p>
      ) : (
        <>
          <div className="verification-summary">
            <Badge tone={statusTone(status)}>{formatRunStatus(status)}</Badge>
            <span className="muted">
              {status === "not_verified"
                ? "Verification is unavailable. No outputs were compared."
                : status === "verified"
                  ? "COBOL and Python outputs match."
                  : "Outputs differed or a program failed."}
            </span>
          </div>
          {file?.error && (
            <VerificationErrorNotice
              error={file.error}
              status={status}
              compact={compactUnavailable}
            />
          )}
          {count > 0 && (
            <>
              <div className="verification-line-tools">
                <p className="hint">
                  {differing} of {count} output lines differ
                </p>
                {differing > 0 && differing < count && (
                  <Button
                    size="sm"
                    aria-pressed={differencesOnly}
                    onClick={() => setDifferencesOnly((on) => !on)}
                  >
                    {differencesOnly ? "Show all lines" : "Differences only"}
                  </Button>
                )}
              </div>
              <div
                className="output-table-wrap"
                tabIndex={0}
                role="region"
                aria-label={`COBOL and Python output lines for ${fileName}`}
              >
                <table className="output-table">
                  <thead>
                    <tr>
                      <th scope="col">Line</th>
                      <th scope="col">COBOL output</th>
                      <th scope="col">Python output</th>
                      <th scope="col">Comparison</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(showAll ? rowIndexes : rowIndexes.slice(0, 200)).map(
                      (i) => (
                        <tr
                          key={i}
                          className={cobol[i] !== python[i] ? "diff-row" : ""}
                        >
                          <th scope="row">{i + 1}</th>
                          <td>
                            <pre>{cobol[i] ?? ""}</pre>
                          </td>
                          <td>
                            <pre>{python[i] ?? ""}</pre>
                          </td>
                          <td>
                            {cobol[i] !== python[i] ? "Differs" : "Match"}
                          </td>
                        </tr>
                      ),
                    )}
                  </tbody>
                </table>
              </div>
              {rowIndexes.length > 200 && (
                <Button size="sm" onClick={() => setShowAll(!showAll)}>
                  {showAll
                    ? "Show first 200 rows"
                    : `Show all ${rowIndexes.length} rows`}
                </Button>
              )}
            </>
          )}
        </>
      )}
    </Card>
  );
}
