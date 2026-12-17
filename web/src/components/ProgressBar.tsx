export function ProgressBar({
  value,
  label,
  valueText,
  style,
  className = 'prog',
}: {
  value: number;
  label: string;
  valueText?: string;
  style?: React.CSSProperties;
  className?: 'prog' | 'loading-bar';
}) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  return (
    <div
      className={className}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={valueText ? pct : Math.round(pct)}
      aria-valuetext={valueText}
      style={style}
    >
      <i style={{ width: `${pct}%` }} />
    </div>
  );
}
