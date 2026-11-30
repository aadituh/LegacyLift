import type { AIReviewResponse, ReviewDecision } from "@/types/api";
import { sameLines } from "@/lib/saved-python";

export function concernLines(
  review: AIReviewResponse | null,
  pythonName: string,
  lines: number[],
) {
  const file = review?.files.find((f) => f.python_name === pythonName);
  if (!file) return lines;
  const exact = file.concerns?.find((c) =>
    sameLines(c.python_lines ?? [], lines),
  );
  if (exact?.python_lines?.length) return exact.python_lines;
  const wanted = [...lines].sort((left, right) => left - right);
  const partial = file.concerns?.find((c) => {
    const span = [...(c.python_lines ?? [])].sort(
      (left, right) => left - right,
    );
    return span.length > 0 && wanted.every((line) => span.includes(line));
  });
  return partial?.python_lines?.length ? partial.python_lines : lines;
}

export function upsertDecision(
  current: ReviewDecision[],
  review: AIReviewResponse | null,
  pythonName: string,
  lines: number[],
  decision: ReviewDecision["decision"],
): Pick<ReviewDecision, "python_name" | "python_lines" | "decision">[] {
  const canonical = concernLines(review, pythonName, lines);
  const kept = current.filter((item) => {
    if (item.python_name !== pythonName) return true;
    const existing = concernLines(review, pythonName, item.python_lines ?? []);
    return !sameLines(existing, canonical);
  });
  return [
    ...kept,
    { python_name: pythonName, python_lines: canonical, decision },
  ];
}
