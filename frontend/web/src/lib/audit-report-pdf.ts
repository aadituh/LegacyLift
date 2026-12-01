import { jsPDF } from "jspdf";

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

export function buildAuditReportPdf(text: string) {
  const doc = new jsPDF({ unit: "pt", format: "letter", compress: true });
  const margin = 54;
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const lineHeight = 13;
  doc.setFont("courier", "normal");
  doc.setFontSize(9);
  const wrapped = doc.splitTextToSize(pdfSafe(text), pageWidth - margin * 2);
  const lines = (Array.isArray(wrapped) ? wrapped : [wrapped]).flatMap(
    (line) => (Array.isArray(line) ? line : [line]),
  );
  let y = margin;
  for (const line of lines) {
    if (y > pageHeight - margin) {
      doc.addPage();
      y = margin;
    }
    doc.text(String(line), margin, y);
    y += lineHeight;
  }
  return doc.output("blob");
}
