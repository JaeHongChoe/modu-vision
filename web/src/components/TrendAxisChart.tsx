import { useId, useRef } from 'react';
import { TrendPatterns, trendFill, type VerdictTone } from './TrendChart';
import {
  countAxis,
  niceTicks,
  tickIndices,
  tipBeside,
  useChartCursor,
  useChartWidth,
} from './chartAxis';

/**
 * 축이 있는 날짜별 그림 (SVG). 두 모양이 있다.
 * - line: 비율 선 (수율, 재검률). 판정이 아니므로 판정색을 쓰지 않는다. 기준선은 점선.
 * - stacked: 날마다 쌓은 막대 (합격·재검·불합격). 판정색과 무늬(TrendChart와 같은 무늬)를 함께 쓴다.
 * 세로축에 단위가 붙은 눈금과 축 이름, 가로축에 날짜를 적는다.
 * 그림에 초점을 두고 ← → 로 점을 옮기면 말풍선과 읽기 프로그램 안내가 함께 바뀐다. Enter로 그 날의 기록을 연다.
 */

const ACTIVE_RADIUS = 4.5;

export interface AxisSeries {
  key: string;
  label: string;
  /** line은 'line', stacked는 판정색 */
  tone: 'line' | VerdictTone;
}

export interface TrendAxisChartProps {
  kind: 'line' | 'stacked';
  /** 읽기 프로그램이 읽는 그림 이름과 한 문장 요약 */
  title: string;
  summary: string;
  /** 점마다의 긴 이름 (말풍선 머리) */
  labels: string[];
  /** 점마다의 짧은 이름 (가로축) */
  ticks: string[];
  series: AxisSeries[];
  /** values[점][계열]. null은 값이 없는 점 (선을 끊는다) */
  values: (number | null)[][];
  /** 값의 글자. 눈금 간격이 더 촘촘하면 눈금 형식을 따로 지정할 수 있다. */
  format: (v: number) => string;
  formatTick?: (v: number) => string;
  /** 세로축 이름 (단위 포함), 가로축 이름 */
  yLabel: string;
  xLabel: string;
  /** zero는 0부터, rate는 100%까지 확대한다. full은 0~100%로 고정한다. */
  domain?: 'zero' | 'rate' | 'full';
  zoomLabel?: (from: string, to: string) => string;
  /** 기준선 (점선) */
  limit?: { value: number; label: string };
  /** 말풍선 아래에 붙는 한 줄 */
  detail?: (i: number) => string | null;
  onSelect?: (i: number) => void;
  /** 고를 수 있을 때 안내 문장 (예: "Enter로 그날의 결정 기록을 엽니다") */
  selectHint?: string;
  height?: number;
}

export function TrendAxisChart(props: TrendAxisChartProps) {
  const {
    kind,
    title,
    summary,
    labels,
    ticks,
    series,
    values,
    format,
    formatTick = format,
    yLabel,
    xLabel,
    domain = 'zero',
    zoomLabel,
    limit,
    detail,
    onSelect,
    selectHint,
    height = 220,
  } = props;
  const uid = useId().replace(/:/g, '');
  const box = useRef<HTMLDivElement>(null);
  const width = useChartWidth(box, 640);
  const n = values.length;
  const cursor = useChartCursor(n, onSelect);
  const stackTotals = values.map((v) => v.reduce<number>((a, b) => a + Math.max(0, b ?? 0), 0));
  const known = values.flat().filter((v): v is number => v != null && Number.isFinite(v));
  let lo = 0;
  let hi: number;
  if (kind === 'stacked') hi = Math.max(1, ...stackTotals);
  else if (domain === 'full') hi = 1;
  else if (domain === 'rate') {
    const min = Math.min(...known, limit?.value ?? 1, 1);
    hi = 1;
    lo = known.length ? Math.max(0, min - Math.max(0.01, (1 - min) * 0.25)) : 0;
  } else hi = Math.max(limit ? limit.value * 1.25 : 0, ...known, 0.01);
  const { ticks: yTicks, left } =
    kind === 'stacked'
      ? countAxis(hi, formatTick)
      : { ticks: niceTicks(lo, hi, 5).filter((t) => domain !== 'rate' || t <= 1 + 1e-9), left: 56 };
  // 주 시작일은 두 자리 연도까지 표시한다. 끝 눈금도 해당 점 가운데에 오도록 반 너비를 남긴다.
  const M = { top: 30, right: 38, bottom: 40, left };
  const plotW = Math.max(40, width - M.left - M.right);
  const plotH = height - M.top - M.bottom;
  const step = plotW / Math.max(1, n);
  const cx = (i: number) => M.left + step * (i + 0.5);
  const y0 = yTicks[0] ?? lo;
  const y1 = Math.max(yTicks.at(-1) ?? hi, y0 + 1e-9);
  const zoom =
    kind === 'line' && (y0 > 0 || y1 < 1) ? zoomLabel?.(formatTick(y0), formatTick(y1)) : undefined;
  const yOf = (v: number) =>
    M.top + plotH - ((Math.min(Math.max(v, y0), y1) - y0) / (y1 - y0)) * plotH;
  const xTicks = tickIndices(n, Math.max(2, Math.floor(plotW / 72)));
  const bw = Math.max(2, Math.min(step * 0.7, 28));

  const a = cursor.active;
  const tipLines =
    a == null
      ? []
      : [
          ...(kind === 'stacked' ? [`합계 ${format(stackTotals[a] ?? 0)}`] : []),
          ...series.map((s, k) => {
            const v = values[a]?.[k];
            return `${s.label} ${v == null ? '값 없음' : format(v)}`;
          }),
          ...(detail ? [detail(a)].filter((t): t is string => Boolean(t)) : []),
        ];
  const spoken = a == null ? '' : `${labels[a] ?? ''}: ${tipLines.join(', ')}`;
  const hintId = `${uid}-hint`;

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
          {kind === 'stacked' && <TrendPatterns uid={uid} />}
          <text className="ac-axis-name" x={0} y={12} textAnchor="start">
            {yLabel}
            {zoom && ` · ${zoom}`}
          </text>
          {yTicks.map((t) => (
            <g key={t}>
              <line className="ac-grid" x1={M.left} x2={M.left + plotW} y1={yOf(t)} y2={yOf(t)} />
              <text className="ac-tick" x={M.left - 8} y={yOf(t) + 4} textAnchor="end">
                {formatTick(t)}
              </text>
            </g>
          ))}
          <line
            className="ac-axis"
            x1={M.left}
            x2={M.left + plotW}
            y1={M.top + plotH + 0.5}
            y2={M.top + plotH + 0.5}
          />
          {xTicks.map((i) => (
            <text key={i} className="ac-tick" x={cx(i)} y={M.top + plotH + 20} textAnchor="middle">
              {ticks[i]}
            </text>
          ))}
          <text className="ac-axis-name" x={M.left + plotW} y={height - 4} textAnchor="end">
            {xLabel}
          </text>
          {limit && (
            <g>
              <line
                className="ac-limit"
                x1={M.left}
                x2={M.left + plotW}
                y1={yOf(limit.value)}
                y2={yOf(limit.value)}
                data-limit={limit.value}
              />
              <text
                className="ac-limit-text"
                x={M.left + plotW}
                y={yOf(limit.value) - 4}
                textAnchor="end"
              >
                {limit.label}
              </text>
            </g>
          )}
          {a != null && (
            <line className="ac-guide" x1={cx(a)} x2={cx(a)} y1={M.top} y2={M.top + plotH} />
          )}
          {kind === 'stacked'
            ? values.map((v, i) => {
                let y = M.top + plotH;
                return (
                  <g key={i} data-total={stackTotals[i]}>
                    {series.map((s, k) => {
                      const value = Math.max(0, v[k] ?? 0);
                      if (!value) return null;
                      const h = (value / (y1 - y0)) * plotH;
                      y -= h;
                      const tone = s.tone === 'line' ? 'pass' : s.tone;
                      return (
                        <rect
                          key={s.key}
                          x={cx(i) - bw / 2}
                          y={y}
                          width={bw}
                          height={h}
                          className={`tc-${tone}`}
                          fill={trendFill(uid, tone)}
                          data-series={s.key}
                        />
                      );
                    })}
                  </g>
                );
              })
            : series.map((s, k) => (
                <Line
                  key={s.key}
                  values={values.map((v) => v[k] ?? null)}
                  cx={cx}
                  yOf={yOf}
                  active={a}
                />
              ))}
          <rect
            className="ac-hit"
            x={M.left}
            y={M.top}
            width={plotW}
            height={plotH}
            {...cursor.pointer}
            style={onSelect ? { cursor: 'pointer' } : undefined}
          />
        </svg>
        {a != null && (
          <div
            className="chart-tip"
            style={tipBeside(cx(a), width, kind === 'stacked' ? bw / 2 : ACTIVE_RADIUS, M)}
            aria-hidden="true"
          >
            <b>{labels[a]}</b>
            {tipLines.map((t) => (
              <span key={t}>{t}</span>
            ))}
          </div>
        )}
      </div>
      <p id={hintId} className="sr">
        {zoom && `${zoom}. `}
        {`← → 키로 점을 옮깁니다.${selectHint ? ` ${selectHint}` : ''}`}
      </p>
      <p className="sr" aria-live="polite">
        {spoken}
      </p>
    </div>
  );
}

function Line({
  values,
  cx,
  yOf,
  active,
}: {
  values: (number | null)[];
  cx: (i: number) => number;
  yOf: (v: number) => number;
  active: number | null;
}) {
  const runs: string[] = [];
  let current: string[] = [];
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) {
      if (current.length) runs.push(current.join(' '));
      current = [];
    } else current.push(`${cx(i).toFixed(1)},${yOf(v).toFixed(1)}`);
  });
  if (current.length) runs.push(current.join(' '));
  const dots = values.length <= 60;
  // 날짜가 많아도 선이 닿지 않는 점은 표시해야 검사한 날이 빠지지 않는다.
  const isolated = (i: number) =>
    !Number.isFinite(values[i - 1]) && !Number.isFinite(values[i + 1]);
  return (
    <g>
      {runs.map((points, k) =>
        points.includes(' ') ? <polyline key={k} points={points} className="ac-line" /> : null,
      )}
      {values.map((v, i) =>
        v == null || !Number.isFinite(v) ? null : dots || i === active || isolated(i) ? (
          <circle
            key={i}
            cx={cx(i)}
            cy={yOf(v)}
            r={i === active ? ACTIVE_RADIUS : 2.6}
            className={i === active ? 'ac-dot active' : 'ac-dot'}
          />
        ) : null,
      )}
    </g>
  );
}
