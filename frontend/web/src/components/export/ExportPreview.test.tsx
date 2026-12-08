import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ExportPreview } from "./ExportPreview";

const baseProps = {
  file: {
    program_name: "AUDITRPT",
    python: "print('BANK AUDIT - OCT CLOSE')\n",
    notes: [],
    source_name: "AUDITRPT.cbl",
    python_name: "AUDITRPT.py",
  },
  source: {
    id: "src-1",
    name: "AUDITRPT.cbl",
    kind: "program" as const,
    content: "       PROGRAM-ID. AUDITRPT.\n",
  },
  verification: {
    project_id: "1",
    run_id: "9",
    passed: true,
    status: "verified" as const,
    note: "",
    files: [
      {
        source_name: "AUDITRPT.cbl",
        python_name: "AUDITRPT.py",
        equivalent: true,
        cobol_stdout: "BANK AUDIT - OCT CLOSE\n",
        python_stdout: "BANK AUDIT - OCT CLOSE\n",
        error: null,
        diff: "",
      },
    ],
  },
  analysis: null,
  notes: [],
  review: null,
  decisions: [],
};

it("renders structured CSV preview with raw toggle and clean PDF document preview", () => {
  render(<ExportPreview {...baseProps} />);

  fireEvent.click(screen.getByRole("button", { name: "CSV" }));
  expect(screen.getByText("Verification output rows")).toBeTruthy();
  expect(screen.getByText("Rule notes & AI audit rows")).toBeTruthy();
  expect(screen.getByText("verified")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Raw CSV" }));
  expect(screen.getByLabelText("Preview of audit-report.csv")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "PDF" }));
  expect(screen.getByLabelText("PDF audit report preview")).toBeTruthy();
  expect(screen.getByText("LegacyLift — Audit Report")).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Open generated PDF" }),
  ).toBeTruthy();
});
