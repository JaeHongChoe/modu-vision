import { useId, useRef } from 'react';
import { countAxis, tipBeside, useChartCursor, useChartWidth } from './chartAxis';

/**
 * 불량 종류 Pareto 그림 (SVG): 많은 순서의 막대(왼쪽 축, 장)와 누적 비율 선(오른쪽 축, %), 80% 점선.
 * 누적 80%에 닿을 때까지의 막대(주요 종류)는 진하게, 나머지는 옅게 칠한다. 판정색은 쓰지 않는다.
 * ← → 로 막대를 옮기고 Enter로 그 종류의 결정 기록을 연다.
 */

export interface ParetoBar {
  /** 가로축의 짧은 이름 */
  label: string;
  /** 말풍선의 전체 이름 */
  full: string;
  count: number;
  share: number;
  cumulative: number;
}

export interface ParetoChartProps {
  title: string;
  summary: string;
  bars: ParetoBar[];
  /** 진하게 칠할 앞쪽 막대 수 */
  vital: number;
  countText: (n: number) => string;
  rateText: (v: number) => string;
  yLabel: string;
  y2Label: string;
  lines: (bar: ParetoBar) => string[];
  onSelect?: (i: number) => void;
  selectHint?: string;
  height?: number;
}

const segments = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('ko') : undefined;

/** 같은 접두어가 많은 현장 이름은 끝도 남긴다. 줄인 뒤에도 같으면 표의 순서로 구별한다. */
function barTicks(bars: ParetoBar[], limit: number) {
  const shortened = bars.map(({ label }) => {
    const text = label.normalize('NFC').replace(/\s+/gu, ' ');
    const letters = segments
      ? Array.from(segments.segment(text), (s) => s.segment)
      : Array.from(text);
    if (letters.length <= limit) return text;
    const head = Math.floor(limit / 2);
    return letters.slice(0, head).join('') + '…' + letters.slice(head + 1 - limit).join('');
  });
  const ordinal = (i: number) => `${i + 1}번째`;
  const names = shortened.map((tick, i) =>
    shortened.indexOf(tick) === shortened.lastIndexOf(tick) ? tick : ordinal(i),
  );
  return new Set(names).size === names.length ? names : names.map((_, i) => ordinal(i));
}

export function ParetoChart({
  title,
  summary,
  bars,
  vital,
  countText,
  rateText,
  yLabel,
  y2Label,
  lines,
  onSelect,
  selectHint,
  height = 240,
}: ParetoChartProps) {
  const uid = useId().replace(/:/g, '');
  const box = useRef<HTMLDivElement>(null);
  const width = useChartWidth(box, 640);
  const n = bars.length;
  const cursor = useChartCursor(n, onSelect);
  const { ticks, left } = countAxis(Math.max(...bars.map((b) => b.count)), countText);
  const M = { top: 30, right: 52, bottom: 44, left };
  const plotW = Math.max(40, width - M.left - M.right);
  const plotH = height - M.top - M.bottom;
  const step = plotW / Math.max(1, n);
  const bw = Math.max(8, Math.min(step * 0.62, 64));
  const cx = (i: number) => M.left + step * (i + 0.5);
  const top = ticks.at(-1) ?? 1;
  const yOf = (v: number) => M.top + plotH - (v / top) * plotH;
  const pOf = (p: number) => M.top + plotH - p * plotH;
  const points = bars
    .map((b, i) => `${cx(i).toFixed(1)},${pOf(b.cumulative).toFixed(1)}`)
    .join(' ');
  const a = cursor.active;
  const active = a == null ? null : bars[a];
  const tip = active ? lines(active) : [];
  const hintId = `${uid}-hint`;
  const labels = barTicks(bars, Math.max(3, Math.floor(step / 13)));
  return (
    <div className="axis-chart" ref={box}>
      <div
        className="axis-chart-focus"
        tabIndex={n ? 0 : -1}
        role="group"
        aria-roledescription="그림"
        aria-label={`${title}. ${summary}`}
        aria-describedby={hintId}
        onKeyDown={cursor.onKeyDown}
        onBlur={() => cursor.setActive(null)}
      >
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
          <text className="ac-axis-name" x={M.left - 8} y={12} textAnchor="end">
            {yLabel}
          </text>
          <text className="ac-axis-name" x={M.left + plotW + 8} y={12} textAnchor="start">
            {y2Label}
          </text>
          {ticks.map((t) => (
            <g key={t}>
              <line className="ac-grid" x1={M.left} x2={M.left + plotW} y1={yOf(t)} y2={yOf(t)} />
              <text className="ac-tick" x={M.left - 8} y={yOf(t) + 4} textAnchor="end">
                {countText(t)}
              </text>
            </g>
          ))}
          {[0, 0.25, 0.5, 0.75, 1].map((p) => (
            <text
              key={p}
              className="ac-tick"
              x={M.left + plotW + 8}
              y={pOf(p) + 4}
              textAnchor="start"
            >
              {rateText(p)}
            </text>
          ))}
          <line
            className="ac-limit"
            x1={M.left}
            x2={M.left + plotW}
            y1={pOf(0.8)}
            y2={pOf(0.8)}
            data-limit="0.8"
          />
          <line
            className="ac-axis"
            x1={M.left}
            x2={M.left + plotW}
            y1={M.top + plotH + 0.5}
            y2={M.top + plotH + 0.5}
          />
          {bars.map((b, i) => (
            <g key={i}>
              <rect
                x={cx(i) - bw / 2}
                y={yOf(b.count)}
                width={bw}
                height={M.top + plotH - yOf(b.count)}
                className={i < vital ? 'pc-bar vital' : 'pc-bar'}
                data-count={b.count}
              />
              <text className="ac-tick" x={cx(i)} y={M.top + plotH + 16} textAnchor="middle">
                {labels[i]}
              </text>
            </g>
          ))}
          {a != null && (
            <line className="ac-guide" x1={cx(a)} x2={cx(a)} y1={M.top} y2={M.top + plotH} />
          )}
          {n > 1 && <polyline points={points} className="pc-cum" />}
          {bars.map((b, i) => (
            <circle
              key={i}
              cx={cx(i)}
              cy={pOf(b.cumulative)}
              r={i === a ? 4.5 : 3}
              className={i === a ? 'pc-dot active' : 'pc-dot'}
            />
          ))}
          <rect
            className="ac-hit"
            x={M.left}
            y={M.top}
            width={plotW}
            height={plotH + 24}
            {...cursor.pointer}
            style={onSelect ? { cursor: 'pointer' } : undefined}
          />
        </svg>
        {active && a != null && (
          <div className="chart-tip" style={tipBeside(cx(a), width, bw / 2, M)} aria-hidden="true">
            <b>{active.full}</b>
            {tip.map((t) => (
              <span key={t}>{t}</span>
            ))}
          </div>
        )}
      </div>
      <p id={hintId} className="sr">
        {`← → 키로 막대를 옮깁니다.${selectHint ? ` ${selectHint}` : ''}`}
      </p>
      <p className="sr" aria-live="polite">
        {active ? `${active.full}: ${tip.join(', ')}` : ''}
      </p>
    </div>
  );
}
