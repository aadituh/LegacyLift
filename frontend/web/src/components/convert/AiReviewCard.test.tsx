import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { AIReviewResponse } from "@/types/api";
import { AiReviewCard } from "./AiReviewCard";

const review: AIReviewResponse = {
  project_id: "1",
  run_id: "4",
  status: "concerns",
  model: "gemini-3.5-flash-lite",
  provider: "gemini",
  routing_note: "",
  files: [
    {
      source_name: "BANK.cbl",
      python_name: "BANK.py",
      matches: [],
      concerns: [],
    },
    {
      source_name: "FEE.cbl",
      python_name: "FEE.py",
      matches: [],
      concerns: [],
    },
  ],
};

it("offers restore only for the file that was reviewed", () => {
  const decisions = [
    {
      python_name: "BANK.py",
      python_lines: [1],
      decision: "approve" as const,
    },
  ];
  const { rerender } = render(
    <AiReviewCard
      review={review}
      isReviewing={false}
      fileName="BANK.cbl"
      decisions={decisions}
      onRestoreDraft={() => undefined}
      onRestoreAllDrafts={() => undefined}
    />,
  );
  expect(
    screen.getByRole("heading", { name: "AI review All files" }),
  ).toBeTruthy();
  expect(screen.getByText("All files")).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Restore selected draft" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Restore all drafts" }),
  ).toBeTruthy();
  rerender(
    <AiReviewCard
      review={review}
      isReviewing={false}
      fileName="FEE.cbl"
      decisions={decisions}
      onRestoreDraft={() => undefined}
      onRestoreAllDrafts={() => undefined}
    />,
  );
  expect(
    screen.queryByRole("button", { name: "Restore selected draft" }),
  ).toBeNull();
  expect(
    screen.getByRole("button", { name: "Restore all drafts" }),
  ).toBeTruthy();
});

it("shows how many concerns are already approved", () => {
  render(
    <AiReviewCard
      review={{
        ...review,
        files: [
          {
            ...review.files[0],
            concerns: [
              {
                detail: "Fee is rounded.",
                python_lines: [1],
                suggestion: "round(fee)",
              },
              { detail: "Date is unchecked.", suggestion: "check(date)" },
            ],
          },
          review.files[1],
        ],
      }}
      isReviewing={false}
      fileName="BANK.cbl"
      decisions={[
        { python_name: "BANK.py", python_lines: [1], decision: "approve" },
      ]}
    />,
  );
  expect(screen.getByText("2 concerns · 1 approved")).toBeTruthy();
});

it("expands and collapses every file in the AI review", () => {
  render(
    <AiReviewCard
      review={{
        ...review,
        files: review.files.map((file) =>
          file.source_name === "BANK.cbl"
            ? {
                ...file,
                matches: [{ detail: "Prints the total.", cobol_lines: [1] }],
              }
            : file,
        ),
      }}
      isReviewing={false}
      fileName="BANK.cbl"
      decisions={[]}
    />,
  );
  const fee = screen.getByText("FEE.cbl").closest("details");
  const supported = screen
    .getByText("Supported behaviors (1)")
    .closest("details");
  expect(fee?.hasAttribute("open")).toBe(false);
  expect(supported?.hasAttribute("open")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
  expect(
    screen.getByText("FEE.cbl").closest("details")?.hasAttribute("open"),
  ).toBe(true);
  expect(
    screen
      .getByText("Supported behaviors (1)")
      .closest("details")
      ?.hasAttribute("open"),
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
  expect(
    screen.getByText("BANK.cbl").closest("details")?.hasAttribute("open"),
  ).toBe(false);
  expect(
    screen.getByText("FEE.cbl").closest("details")?.hasAttribute("open"),
  ).toBe(false);
  expect(
    screen
      .getByText("Supported behaviors (1)")
      .closest("details")
      ?.hasAttribute("open"),
  ).toBe(false);
});

it("disables Approve once already approved so re-clicking cannot loop", () => {
  const onDecide = vi.fn();
  render(
    <AiReviewCard
      review={{
        ...review,
        files: [
          {
            ...review.files[0],
            concerns: [
              {
                detail: "Missing title concatenation.",
                python_lines: [14],
                suggestion: "ws_title = cobol_text(ws_a + ' - ' + ws_b, 25)",
              },
            ],
          },
        ],
      }}
      isReviewing={false}
      fileName="BANK.cbl"
      decisions={[
        { python_name: "BANK.py", python_lines: [14], decision: "approve" },
      ]}
      onDecide={onDecide}
    />,
  );
  const approveBtn = screen.getByRole("button", {
    name: "Approve",
  }) as HTMLButtonElement;
  const declineBtn = screen.getByRole("button", {
    name: "Decline",
  }) as HTMLButtonElement;
  expect(approveBtn.disabled).toBe(true);
  expect(declineBtn.disabled).toBe(false);
  fireEvent.click(approveBtn);
  expect(onDecide).not.toHaveBeenCalled();
});
