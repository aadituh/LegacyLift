import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { VerifyResponse } from "@/types/api";
import { VerificationResult } from "./VerificationResult";

const verification: VerifyResponse = {
  project_id: "1",
  run_id: "3",
  passed: false,
  status: "mismatch",
  note: "",
  files: [
    {
      source_name: "BANKMAIN.cbl",
      python_name: "BANKMAIN.py",
      equivalent: false,
      cobol_stdout: "Alice 100\nElena 50\nTotal 150\n",
      python_stdout: "Alice 100\nElena 55\nTotal 150\n",
      error: null,
      diff: "",
    },
  ],
};

it("hides matching output lines until all lines are shown again", () => {
  render(
    <VerificationResult fileName="BANKMAIN.cbl" verification={verification} />,
  );
  expect(screen.getAllByText("Alice 100")).toHaveLength(2);
  expect(screen.getByText("Elena 50")).toBeTruthy();
  expect(screen.getAllByText("Match")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Differences only" }));
  expect(screen.queryByText("Alice 100")).toBeNull();
  expect(screen.getByText("Elena 50")).toBeTruthy();
  expect(screen.getByText("Elena 55")).toBeTruthy();
  expect(screen.queryByText("Match")).toBeNull();
  expect(screen.getByRole("rowheader", { name: "2" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Show all lines" }));
  expect(screen.getAllByText("Alice 100")).toHaveLength(2);
  expect(screen.getAllByText("Match")).toHaveLength(2);
});

it("organizes runner-off instructions cleanly when verification is unavailable", () => {
  const unavailable: VerifyResponse = {
    project_id: "1",
    run_id: "4",
    passed: null,
    status: "not_verified",
    note: "",
    files: [
      {
        source_name: "AUDITRPT.cbl",
        python_name: "AUDITRPT.py",
        equivalent: false,
        cobol_stdout: "",
        python_stdout: "",
        error:
          "Verification is off: set LEGACYLIFT_ENABLE_RUNNER=true where the runner container is available (docker compose up turns it on).",
        diff: "",
      },
    ],
  };
  render(
    <VerificationResult fileName="AUDITRPT.cbl" verification={unavailable} />,
  );
  expect(screen.getByText("GnuCOBOL runner is turned off")).toBeTruthy();
  expect(screen.getByText("docker compose up --build")).toBeTruthy();
  expect(screen.getByText("LEGACYLIFT_ENABLE_RUNNER=true")).toBeTruthy();
  expect(screen.getByText("Technical details")).toBeTruthy();
});

it("does not show a redundant Execution error alert when outputs differ cleanly", () => {
  const diffOnly: VerifyResponse = {
    project_id: "1",
    run_id: "5",
    passed: false,
    status: "mismatch",
    note: "",
    files: [
      {
        source_name: "AUDITRPT.cbl",
        python_name: "AUDITRPT.py",
        equivalent: false,
        cobol_stdout: "BANK AUDIT - OCT CLOSE\nFLAGGED ACCOUNTS: 002\n",
        python_stdout: "\nFLAGGED ACCOUNTS: 002\n",
        error: "The outputs differ.",
        diff: "",
      },
    ],
  };
  render(
    <VerificationResult fileName="AUDITRPT.cbl" verification={diffOnly} />,
  );
  expect(screen.queryByText("Execution error")).toBeNull();
  expect(screen.getByText("BANK AUDIT - OCT CLOSE")).toBeTruthy();
  expect(screen.getByText("Differs")).toBeTruthy();
});
