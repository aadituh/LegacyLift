import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { VerifyResponse } from "@/types/api";
import { AuditReport } from "./AuditReport";

const verification: VerifyResponse = {
  project_id: "1",
  run_id: "3",
  passed: true,
  status: "verified",
  note: "",
  files: [
    {
      source_name: "MAIN.cbl",
      python_name: "MAIN.py",
      equivalent: true,
      cobol_stdout: "hello\n",
      python_stdout: "hello\n",
      error: null,
      diff: "",
    },
  ],
};

it("groups rule notes and AI findings by program", () => {
  render(
    <AuditReport
      verification={verification}
      isVerifying={false}
      dependencies={[]}
      notes={[
        { program: "MAIN.cbl", note: "Line 4: STOP RUN" },
        { program: "FEES.cbl", note: "Line 8: OPEN INPUT" },
        { program: "MAIN.cbl", note: "Line 9: DISPLAY" },
      ]}
      findings={[
        {
          file: "MAIN.cbl",
          lines: "COBOL 12",
          note: "OPEN stays.",
          decision: "open",
        },
        {
          file: "MAIN.cbl",
          lines: "COBOL 4",
          note: "STOP RUN is kept.",
          decision: "declined",
        },
      ]}
    />,
  );
  expect(
    screen.getByRole("heading", { name: "Rule notes", level: 3 }),
  ).toBeTruthy();
  expect(
    screen.getByRole("heading", { name: "AI findings", level: 3 }),
  ).toBeTruthy();
  expect(
    screen.getAllByRole("heading", { name: "MAIN.cbl", level: 4 }),
  ).toHaveLength(2);
  expect(
    screen.getByRole("heading", { name: "FEES.cbl", level: 4 }),
  ).toBeTruthy();
  expect(screen.getByText("Line 4: STOP RUN")).toBeTruthy();
  expect(screen.getByText("Line 9: DISPLAY")).toBeTruthy();
  expect(screen.getByText("OPEN stays.")).toBeTruthy();
  expect(screen.getByText("COBOL 12")).toBeTruthy();
  expect(screen.getByText("Open")).toBeTruthy();
  expect(screen.getByText("Declined")).toBeTruthy();
  expect(screen.getByText("Line 8: OPEN INPUT")).toBeTruthy();
});
