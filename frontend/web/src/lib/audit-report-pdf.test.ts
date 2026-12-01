import { expect, it } from "vitest";
import { buildAuditReportPdf } from "./audit-report-pdf";

it("builds a selectable text PDF", async () => {
  const blob = buildAuditReportPdf(
    "Audit report\n\n1. Match\n   COBOL: hello\n   Python: hello",
  );
  const text = new TextDecoder().decode(
    new Uint8Array(await blob.arrayBuffer()),
  );
  expect(text.startsWith("%PDF-")).toBe(true);
  expect(blob.type).toBe("application/pdf");
  expect(blob.size).toBeLessThan(80_000);
});
