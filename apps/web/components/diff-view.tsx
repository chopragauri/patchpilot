type Side = { text: string; kind: "context" | "add" | "del" | "empty" };

export function DiffView({ diff }: { diff: string }) {
  const rows = parseDiff(diff);
  if (!diff.trim()) {
    return <p className="text-muted">No diff yet.</p>;
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-line">
      <table className="w-full border-collapse font-mono text-xs">
        <caption className="sr-only">Side by side diff</caption>
        <thead>
          <tr className="bg-card text-left text-muted">
            <th className="px-3 py-2 font-medium">Before</th>
            <th className="px-3 py-2 font-medium">After</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-t border-line align-top">
              <Cell side={row.left} />
              <Cell side={row.right} />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Cell({ side }: { side: Side }) {
  const tone =
    side.kind === "add" ? "bg-pine/10" : side.kind === "del" ? "bg-rust/10" : side.kind === "empty" ? "bg-card" : "";
  return <td className={`whitespace-pre-wrap px-3 py-1 ${tone}`}>{side.text || " "}</td>;
}

function parseDiff(diff: string): { left: Side; right: Side }[] {
  const rows: { left: Side; right: Side }[] = [];
  for (const line of diff.split("\n")) {
    if (line.startsWith("diff ") || line.startsWith("index ") || line.startsWith("--- ") || line.startsWith("+++ ") || line.startsWith("@@")) {
      rows.push({ left: { text: line, kind: "context" }, right: { text: line, kind: "context" } });
    } else if (line.startsWith("+")) {
      rows.push({ left: { text: "", kind: "empty" }, right: { text: line.slice(1), kind: "add" } });
    } else if (line.startsWith("-")) {
      rows.push({ left: { text: line.slice(1), kind: "del" }, right: { text: "", kind: "empty" } });
    } else {
      const text = line.startsWith(" ") ? line.slice(1) : line;
      rows.push({ left: { text, kind: "context" }, right: { text, kind: "context" } });
    }
  }
  return rows;
}
