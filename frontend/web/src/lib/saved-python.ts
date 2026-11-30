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
  return Object.fromEntries(files.map((file) => [file.python_name, file.python]));
}

export function sameLines(left: number[] = [], right: number[] = []) {
  if (left.length !== right.length) return false;
  const a = [...left].sort((x, y) => x - y);
  const b = [...right].sort((x, y) => x - y);
  return a.every((line, index) => line === b[index]);
}
