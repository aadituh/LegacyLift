import { describe, expect, it } from "vitest";
import { concernLines, upsertDecision } from "./review-decisions";
import type { AIReviewResponse } from "@/types/api";

const review = {
  files: [
    {
      source_name: "main.cbl",
      python_name: "main.py",
      concerns: [
        { python_lines: [2, 3], suggestion: "fee", detail: "a" },
        { python_lines: [5], suggestion: "skip", detail: "b" },
      ],
    },
  ],
} as AIReviewResponse;

describe("review decisions", () => {
  it("maps partial line clicks to the full concern span", () => {
    expect(concernLines(review, "main.py", [3])).toEqual([2, 3]);
  });
  it("keeps earlier choices when recording another concern", () => {
    const first = upsertDecision([], review, "main.py", [2, 3], "approve");
    const both = upsertDecision(first, review, "main.py", [5], "approve");
    expect(both).toEqual([
      { python_name: "main.py", python_lines: [2, 3], decision: "approve" },
      { python_name: "main.py", python_lines: [5], decision: "approve" },
    ]);
  });
});
