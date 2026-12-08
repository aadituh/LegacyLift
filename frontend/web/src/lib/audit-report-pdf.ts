import { jsPDF } from "jspdf";

const SECTION_HEADINGS = new Set([
  "Verification",
  "Rule notes",
  "Terms",
  "AI findings",
  "AI approvals",
]);

function pdfSafe(text: string) {
  return text
    .replaceAll("\u2018", "'")
    .replaceAll("\u2019", "'")
    .replaceAll("\u201c", '"')
    .replaceAll("\u201d", '"')
    .replaceAll("\u2014", "-")
    .replaceAll("\u2013", "-")
    .replaceAll("\u00a0", " ")
    .replace(/[^\n\r\t\x20-\xff]/g, "?");
}

function drawHeaderBanner(doc: jsPDF, pageWidth: number) {
  doc.setFillColor(23, 61, 100);
  doc.rect(0, 0, pageWidth, 64, "F");
  doc.setFillColor(45, 212, 191);
  doc.rect(0, 62, pageWidth, 2.5, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(16);
  doc.setTextColor(255, 255, 255);
  doc.text("LegacyLift - Audit Report", 48, 30);
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9.5);
  doc.setTextColor(200, 222, 244);
  doc.text(
    "COBOL-to-Python verification, rule notes, and human review record",
    48,
    47,
  );
}

export function buildAuditReportPdf(text: string) {
  const doc = new jsPDF({ unit: "pt", format: "letter", compress: true });
  const margin = 48;
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const maxWidth = pageWidth - margin * 2;
  const bottomLimit = pageHeight - 46;

  drawHeaderBanner(doc, pageWidth);
  let y = 86;

  function ensureSpace(needed: number) {
    if (y + needed > bottomLimit) {
      doc.addPage();
      y = margin;
    }
  }

  const rawLines = pdfSafe(text).split(/\r?\n/);
  let inSuggestion = false;
  for (let i = 0; i < rawLines.length; i++) {
    const line = rawLines[i];
    const trimmed = line.trim();
    if (i === 0 && trimmed === "Audit report") continue;
    if (!trimmed) {
      inSuggestion = false;
      y += 5;
      continue;
    }

    if (SECTION_HEADINGS.has(trimmed)) {
      inSuggestion = false;
      ensureSpace(28);
      y += 6;
      doc.setFont("helvetica", "bold");
      doc.setFontSize(12);
      doc.setTextColor(18, 46, 74);
      doc.text(trimmed, margin, y);
      y += 5;
      doc.setDrawColor(203, 213, 225);
      doc.setLineWidth(0.75);
      doc.line(margin, y, pageWidth - margin, y);
      y += 12;
      continue;
    }

    const isProgramStatus =
      /^[A-Za-z0-9_.-]+\.(cbl|cob)\s+-\s+(verified|mismatch|not_verified)$/i.test(
        trimmed,
      );
    const isLineVerdict = /^\d+\.\s+(Match|Differs)$/.test(trimmed);
    const isCodeLine =
      line.startsWith("   COBOL:") ||
      line.startsWith("   Python:") ||
      inSuggestion;
    const isDecisionBadge =
      /^\[(Approved|Declined|Open|Supported|No replacement)\]/.test(trimmed);

    if (trimmed === "Suggested Python:") {
      inSuggestion = true;
      ensureSpace(16);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(9);
      doc.setTextColor(15, 118, 110);
      doc.text(trimmed, margin + 8, y);
      y += 13;
      continue;
    }

    if (isProgramStatus) {
      ensureSpace(18);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(10.5);
      if (trimmed.endsWith("verified") && !trimmed.endsWith("not_verified"))
        doc.setTextColor(22, 101, 52);
      else if (trimmed.endsWith("mismatch")) doc.setTextColor(153, 27, 27);
      else doc.setTextColor(71, 85, 105);
      doc.text(trimmed, margin, y);
      y += 15;
      continue;
    }

    if (isLineVerdict) {
      ensureSpace(15);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(9);
      if (trimmed.endsWith("Match")) doc.setTextColor(22, 101, 52);
      else doc.setTextColor(153, 27, 27);
      doc.text(trimmed, margin + 4, y);
      y += 13;
      continue;
    }

    if (isDecisionBadge) {
      ensureSpace(15);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(9);
      if (trimmed.startsWith("[Approved]")) doc.setTextColor(22, 101, 52);
      else if (trimmed.startsWith("[Declined]")) doc.setTextColor(153, 27, 27);
      else doc.setTextColor(15, 118, 110);
      const wrapped = doc.splitTextToSize(trimmed, maxWidth - 8);
      for (const part of wrapped) {
        ensureSpace(13);
        doc.text(String(part), margin + 4, y);
        y += 13;
      }
      continue;
    }

    if (isCodeLine) {
      doc.setFont("courier", "normal");
      doc.setFontSize(8.5);
      doc.setTextColor(30, 41, 59);
      const indent = inSuggestion ? margin + 12 : margin + 8;
      const wrapped = doc.splitTextToSize(line.trimStart(), maxWidth - 16);
      for (const part of wrapped) {
        ensureSpace(12);
        doc.text(String(part), indent, y);
        y += 12;
      }
      continue;
    }

    doc.setFont("helvetica", "normal");
    doc.setFontSize(9.5);
    doc.setTextColor(51, 65, 85);
    const wrapped = doc.splitTextToSize(trimmed, maxWidth - 6);
    for (const part of wrapped) {
      ensureSpace(13);
      doc.text(String(part), margin + 4, y);
      y += 13;
    }
  }

  const totalPages = doc.getNumberOfPages();
  for (let p = 1; p <= totalPages; p++) {
    doc.setPage(p);
    doc.setDrawColor(226, 232, 240);
    doc.setLineWidth(0.5);
    doc.line(margin, pageHeight - 34, pageWidth - margin, pageHeight - 34);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.setTextColor(100, 116, 139);
    doc.text(
      "LegacyLift · COBOL Modernization Audit Record",
      margin,
      pageHeight - 22,
    );
    doc.text(
      `Page ${p} of ${totalPages}`,
      pageWidth - margin,
      pageHeight - 22,
      {
        align: "right",
      },
    );
  }

  return doc.output("blob");
}
