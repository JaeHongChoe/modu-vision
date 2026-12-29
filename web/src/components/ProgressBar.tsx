export function ProgressBar({
  value,
  label,
  valueText,
  style,
  className = 'prog',
}: {
  value?: number | null;
  label: string;
  valueText?: string;
  style?: React.CSSProperties;
  className?: 'prog' | 'loading-bar';
}) {
  const pct =
    value == null || !Number.isFinite(value) ? undefined : Math.max(0, Math.min(1, value)) * 100;
  return (
    <div
      className={className}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={pct === undefined || valueText ? pct : Math.round(pct)}
      aria-valuetext={pct === undefined ? undefined : valueText}
      style={style}
    >
      <i style={pct === undefined ? undefined : { width: `${pct}%` }} />
    </div>
  );
}
