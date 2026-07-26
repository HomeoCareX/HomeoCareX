/** Branded loading indicator — used for page loads and AI wait states. */
export function BrandLoader({ message = "Loading…", sub, compact = false }: {
  message?: string; sub?: string; compact?: boolean;
}) {
  return (
    <div className={`brand-loader ${compact ? "compact" : ""}`}>
      <div className="brand-loader-mark">
        <span className="brand-loader-ring" />
        <span className="brand-loader-core">H</span>
      </div>
      <div>
        <div className="brand-loader-text">{message}</div>
        {sub && <div className="brand-loader-sub">{sub}</div>}
      </div>
    </div>
  );
}
