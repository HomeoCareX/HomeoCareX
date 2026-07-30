// Inline-SVG charts for the growth dashboard (§3.9.5). Deliberately dependency
// free: three small chart shapes don't justify pulling in a charting library,
// and inline SVG inherits the app's CSS variables for theming.

const PAD = { top: 14, right: 14, bottom: 26, left: 34 };

export interface Point {
  label: string;
  value: number;
  /** Optional marker (e.g. a report date) drawn on the x-axis. */
  marker?: boolean;
}

// Not a React hook — plain geometry. Named without the `use` prefix so it can
// sit after the early return above.
function scaleFor(points: Point[], height: number, width: number, maxOverride?: number) {
  const raw = Math.max(maxOverride ?? 0, ...points.map((p) => p.value), 1);
  // Snap a small integer range up to an even number so the mid gridline lands on
  // a whole value — a max of 5 otherwise drew its middle tick at 2.5 but printed
  // the rounded "3" next to it.
  const max = raw <= 20 && Number.isInteger(raw) ? raw + (raw % 2) : raw;
  const innerW = width - PAD.left - PAD.right;
  const innerH = height - PAD.top - PAD.bottom;
  const x = (i: number) =>
    PAD.left + (points.length === 1 ? innerW / 2 : (i / (points.length - 1)) * innerW);
  const y = (v: number) => PAD.top + innerH - (v / max) * innerH;
  return { max, x, y, innerW, innerH };
}

function Axis({ max, width, height }: { max: number; width: number; height: number }) {
  const ticks = [0, max / 2, max];
  return (
    <g>
      {ticks.map((t, i) => {
        const yy = PAD.top + (height - PAD.top - PAD.bottom) * (1 - t / max);
        return (
          <g key={i}>
            <line x1={PAD.left} x2={width - PAD.right} y1={yy} y2={yy}
                  stroke="var(--line)" strokeWidth={1} />
            <text x={PAD.left - 6} y={yy + 4} textAnchor="end"
                  fontSize={10} fill="var(--muted)">{Math.round(t)}</text>
          </g>
        );
      })}
    </g>
  );
}

function XLabels({ points, x, height }: { points: Point[]; x: (i: number) => number; height: number }) {
  // Thin the labels out so they never overlap on a narrow card.
  const step = Math.ceil(points.length / 7);
  return (
    <g>
      {points.map((p, i) =>
        i % step === 0 || i === points.length - 1 ? (
          <text key={i} x={x(i)} y={height - 8} textAnchor="middle"
                fontSize={10} fill="var(--muted)">{p.label}</text>
        ) : null
      )}
    </g>
  );
}

export function LineChart({
  points, height = 180, color = "var(--brand)", suffix = "", maxOverride,
}: {
  points: Point[]; height?: number; color?: string; suffix?: string; maxOverride?: number;
}) {
  const width = 560;
  if (!points.length) return <div className="empty">Not enough data yet.</div>;
  const { max, x, y } = scaleFor(points, height, width, maxOverride);
  const d = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join(" ");
  const area = `${d} L${x(points.length - 1)},${height - PAD.bottom} L${x(0)},${height - PAD.bottom} Z`;

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="chart" role="img">
      <Axis max={max} width={width} height={height} />
      <path d={area} fill={color} opacity={0.1} />
      <path d={d} fill="none" stroke={color} strokeWidth={2.5}
            strokeLinejoin="round" strokeLinecap="round" />
      {points.map((p, i) => (
        <g key={i}>
          {p.marker && (
            <line x1={x(i)} x2={x(i)} y1={PAD.top} y2={height - PAD.bottom}
                  stroke="var(--warn)" strokeWidth={1} strokeDasharray="3 3" />
          )}
          <circle cx={x(i)} cy={y(p.value)} r={3.5} fill={color} />
          <title>{`${p.label}: ${p.value}${suffix}`}</title>
        </g>
      ))}
      <XLabels points={points} x={x} height={height} />
    </svg>
  );
}

export function BarChart({
  points, height = 180, color = "var(--brand)", suffix = "",
}: {
  points: Point[]; height?: number; color?: string; suffix?: string;
}) {
  const width = 560;
  if (!points.length) return <div className="empty">Not enough data yet.</div>;
  const { max, y, innerW } = scaleFor(points, height, width);
  // Bars sit in bands, not on the line-chart's point positions: centring a bar
  // on x(0)/x(n-1) pushed half of the first and last bar outside the axes, over
  // the y-tick labels and past the right edge.
  const band = innerW / points.length;
  const barW = Math.max(4, Math.min(34, band - 8));
  const bx = (i: number) => PAD.left + band * i + (band - barW) / 2;

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="chart" role="img">
      <Axis max={max} width={width} height={height} />
      {points.map((p, i) => (
        <g key={i}>
          <rect x={bx(i)} y={y(p.value)} width={barW}
                height={Math.max(0, height - PAD.bottom - y(p.value))}
                rx={3} fill={color} />
          <title>{`${p.label}: ${p.value}${suffix}`}</title>
        </g>
      ))}
      <XLabels points={points} x={(i) => bx(i) + barW / 2} height={height} />
    </svg>
  );
}

/** Five skill scores as horizontal 0–10 meters. */
export function ScoreBars({ scores }: { scores?: Record<string, number> | null }) {
  const order = ["opening", "listening", "empathy", "objection_handling", "closing"];
  const present = order.filter((k) => scores?.[k] != null);
  if (!present.length) return <p className="muted">No scored calls yet.</p>;
  return (
    <div className="score-bars">
      {present.map((k) => (
        <div className="score-bar" key={k}>
          <span className="score-label">{k.replace(/_/g, " ")}</span>
          <span className="score-track">
            <span className="score-fill" style={{ width: `${(scores![k] / 10) * 100}%` }} />
          </span>
          <span className="score-value">{scores![k]}</span>
        </div>
      ))}
    </div>
  );
}
