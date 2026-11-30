/** Python currently saved for a file: the review copy when one exists, otherwise the convert draft. */
export function savedPython(
  accepted: Record<string, string>,
  original: Record<string, string>,
  name: string,
) {
  return Object.prototype.hasOwnProperty.call(accepted, name)
    ? accepted[name]
    : original[name];
}

export function pythonMap(
  files: { python_name: string; python: string }[],
): Record<string, string> {
  return Object.fromEntries(
    files.map((file) => [file.python_name, file.python]),
  );
}

export function sameLines(left: number[] = [], right: number[] = []) {
  if (left.length !== right.length) return false;
  const a = [...left].sort((x, y) => x - y);
  const b = [...right].sort((x, y) => x - y);
  return a.every((line, index) => line === b[index]);
}

/** Slice of the rule-based draft that an approved suggestion would replace (1-based lines). */
export function pythonAtLines(source: string, lines: number[] = []) {
  if (!lines.length || !source) return "";
  const rows = source.split(/\r?\n/);
  return [...lines]
    .sort((left, right) => left - right)
    .filter((line) => line >= 1 && line <= rows.length)
    .map((line) => rows[line - 1])
    .join("\n");
}

function anchorLine(source: string, lines: number[] = []) {
  if (!lines.length || !source) return "";
  const rows = source.split(/\r?\n/);
  const first = Math.min(...lines);
  return first >= 1 && first <= rows.length ? rows[first - 1] : "";
}

/** Match the API: align suggestion indent with the first replaced draft line. */
export function reindentSuggestion(suggestion: string, anchor: string) {
  const base = anchor.match(/^\s*/)?.[0] ?? "";
  const parts = suggestion.split(/\r?\n/);
  if (!parts.length) return "";
  const indents = parts
    .filter((line) => line.trim())
    .map((line) => line.length - line.trimStart().length);
  const reference = indents.length ? Math.min(...indents) : 0;
  return parts
    .map((line) => {
      if (!line.trim()) return "";
      const depth = line.length - line.trimStart().length - reference;
      return base + (depth > 0 ? " ".repeat(depth) : "") + line.trimStart();
    })
    .join("\n");
}

export function appliedSuggestion(
  draft: string,
  lines: number[] = [],
  suggestion: string,
) {
  return reindentSuggestion(suggestion, anchorLine(draft, lines));
}
