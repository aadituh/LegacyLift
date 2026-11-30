import { formatLineList } from "@/lib/format";
import { appliedSuggestion, pythonAtLines } from "@/lib/saved-python";

export function SuggestionBlocks({
  draft,
  lines = [],
  suggestion,
}: {
  draft: string;
  lines?: number[];
  suggestion: string;
}) {
  const replaced = pythonAtLines(draft, lines);
  return (
    <>
      {replaced ? (
        <>
          <p className="hint">
            Rule-based Python lines {formatLineList(lines)}
          </p>
          <pre className="suggestion-code suggestion-replaced">{replaced}</pre>
        </>
      ) : (
        lines.length > 0 && (
          <p className="hint">
            Python lines {formatLineList(lines)} (snippet unavailable)
          </p>
        )
      )}
      <p className="hint">
        Suggested replacement (indented like the rule-based lines)
      </p>
      <pre className="suggestion-code">
        {appliedSuggestion(draft, lines, suggestion)}
      </pre>
    </>
  );
}
