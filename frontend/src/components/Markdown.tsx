// Minimal markdown renderer — headings, bold/italic, bullet + numbered lists and
// tables. Reports (§3.9.4) are table-heavy, so tables matter here; adding a
// markdown library for this would outweigh the ~90 lines it takes.

export function Markdown({ text }: { text?: string | null }) {
  if (!text) return <p className="muted">—</p>;
  const lines = text.split("\n");
  const blocks: React.ReactNode[] = [];

  for (let i = 0; i < lines.length; i++) {
    const trimmed = lines[i].trim();
    if (!trimmed) continue;

    // A table is a pipe row followed by a |---|---| separator row.
    if (trimmed.startsWith("|") && /^\|[\s:|-]+\|$/.test((lines[i + 1] ?? "").trim())) {
      const header = splitRow(trimmed);
      const rows: string[][] = [];
      let j = i + 2;
      for (; j < lines.length && lines[j].trim().startsWith("|"); j++) {
        rows.push(splitRow(lines[j].trim()));
      }
      blocks.push(
        <div className="table-scroll" key={i}>
          <table className="md-table">
            <thead>
              <tr>{header.map((h, k) => <th key={k}>{inline(h)}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r, k) => (
                <tr key={k}>{r.map((cell, c) => <td key={c}>{inline(cell)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      i = j - 1;
      continue;
    }

    const heading = trimmed.match(/^(#{1,4})\s+(.*)/);
    if (heading) {
      const level = heading[1].length;
      blocks.push(
        <div key={i} className={`md-heading md-h${level}`}>{inline(heading[2])}</div>
      );
      continue;
    }
    if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
      blocks.push(<div key={i} className="md-bullet">• {inline(trimmed.slice(2))}</div>);
      continue;
    }
    const numbered = trimmed.match(/^(\d+)\.\s+(.*)/);
    if (numbered) {
      blocks.push(
        <div key={i} className="md-bullet">{numbered[1]}. {inline(numbered[2])}</div>
      );
      continue;
    }
    blocks.push(<p key={i} style={{ margin: "6px 0", lineHeight: 1.6 }}>{inline(trimmed)}</p>);
  }
  return <div className="md">{blocks}</div>;
}

function splitRow(line: string): string[] {
  return line.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
}

// Handles **bold** and _italic_ in one pass.
export function inline(s: string): React.ReactNode {
  const parts = s.split(/(\*\*[^*]+\*\*|_[^_]+_)/g).filter(Boolean);
  return parts.map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**")) return <b key={i}>{p.slice(2, -2)}</b>;
    if (p.startsWith("_") && p.endsWith("_")) {
      return <i key={i} className="muted">{p.slice(1, -1)}</i>;
    }
    return <span key={i}>{p}</span>;
  });
}
