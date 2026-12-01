import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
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
          decision: "no replacement",
          suggestion: "",
        },
        {
          file: "MAIN.cbl",
          lines: "COBOL 9; Python 3",
          note: "DISPLAY prints.",
          decision: "supported",
          suggestion: "",
        },
        {
          file: "MAIN.cbl",
          lines: "COBOL 20",
          note: "Fee is kept.",
          decision: "open",
          suggestion: "fee = amount",
        },
        {
          file: "MAIN.cbl",
          lines: "COBOL 4",
          note: "STOP RUN is kept.",
          decision: "declined",
          suggestion: "accounts = open_input()",
        },
      ]}
    />,
  );
  expect(
    screen
      .getAllByRole("heading", { level: 3 })
      .map((heading) => heading.textContent),
  ).toEqual([
    "Verification for MAIN.cbl",
    "Rule notes",
    "Terms",
    "AI findings",
    "AI approvals",
  ]);
  expect(screen.getByRole("heading", { name: "Terms", level: 3 })).toBeTruthy();
  expect(
    screen.getByText(
      "The model could explain this behavior from both the COBOL and the Python.",
    ),
  ).toBeTruthy();
  expect(
    screen.getByRole("heading", { name: "Rule notes", level: 3 }),
  ).toBeTruthy();
  expect(
    screen.getByRole("heading", { name: "AI findings", level: 3 }),
  ).toBeTruthy();
  expect(
    screen.getByRole("heading", { name: "AI approvals", level: 3 }),
  ).toBeTruthy();
  expect(
    screen.getAllByRole("heading", { name: "MAIN.cbl", level: 4 }),
  ).toHaveLength(3);
  expect(
    screen.getByRole("heading", { name: "FEES.cbl", level: 4 }),
  ).toBeTruthy();
  expect(screen.getByText("Line 4: STOP RUN")).toBeTruthy();
  expect(screen.getByText("Line 9: DISPLAY")).toBeTruthy();
  expect(screen.getByText("OPEN stays.")).toBeTruthy();
  expect(screen.getByText("COBOL 12")).toBeTruthy();
  expect(screen.getAllByText("No replacement")).toHaveLength(2);
  expect(screen.getAllByText("Supported")).toHaveLength(2);
  expect(screen.getAllByText("Open")).toHaveLength(2);
  expect(screen.getByText("fee = amount")).toBeTruthy();
  expect(screen.getAllByText("Declined")).toHaveLength(2);
  expect(screen.getByText("accounts = open_input()")).toBeTruthy();
  expect(screen.getByText("Line 8: OPEN INPUT")).toBeTruthy();
});

it("keeps notes and approvals when verification was cleared", () => {
  const onVerify = vi.fn();
  render(
    <AuditReport
      verification={null}
      isVerifying={false}
      dependencies={[]}
      notes={[{ program: "MAIN.cbl", note: "Line 4: STOP RUN" }]}
      onVerify={onVerify}
      findings={[
        {
          file: "MAIN.cbl",
          lines: "COBOL 4",
          note: "STOP RUN is kept.",
          decision: "approved",
          suggestion: "raise SystemExit",
        },
      ]}
    />,
  );
  expect(
    screen.getByText(
      "Run verification again to include the COBOL and Python output.",
    ),
  ).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "Run verification again" }),
  );
  expect(onVerify).toHaveBeenCalledOnce();
  expect(screen.getByText("Line 4: STOP RUN")).toBeTruthy();
  expect(screen.getAllByText("Approved")).toHaveLength(2);
  expect(
    screen.queryByText("Convert this project before viewing the report."),
  ).toBeNull();
});
