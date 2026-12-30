import { useId } from 'react';

/**
 * 작은 날짜별 추세 그림 (SVG). 두 가지 모양만 있다.
 * - bars: 날마다 쌓은 막대. 판정 구성(합격·재검·불합격)에만 판정색을 쓰고, 색과 함께 무늬(채움·빗금·격자)로 구별한다.
 * - rate: 날마다의 비율 선과 허용 범위 점선. 판정이 아니므로 판정색을 쓰지 않고, 범위를 넘은 날은 세모로 표시한다.
 * 글자는 SVG 밖(HTML)에 두어 크기가 바뀌어도 글자가 늘어나지 않는다.
 */

export type VerdictTone = 'pass' | 'review' | 'fail' | 'category' | 'other';
export interface TrendSeries {
  key: string;
  label: string;
  tone: VerdictTone;
}

type Common = {
  /** 점마다의 이름 (예: "12월 2일 (수)"). 마우스를 올리면 보이는 설명에 쓴다. */
  labels: string[];
  /** 읽기 프로그램이 읽는 한 문장 요약 */
  summary: string;
  className?: string;
};
export type TrendChartProps =
  | (Common & {
      kind: 'bars';
      series: TrendSeries[];
      /** values[점][계열] */
      values: number[][];
      unit: string;
    })
  | (Common & {
      kind: 'rate';
      values: (number | null)[];
      limit: number;
      format: (v: number) => string;
    });

const BAR_W = 600;
const BAR_H = 96;
const RATE_W = 200;
const RATE_H = 40;
const PAD = 4;

export function TrendChart(props: TrendChartProps) {
  const uid = useId().replace(/:/g, '');
  return props.kind === 'bars' ? <Bars {...props} uid={uid} /> : <Rate {...props} uid={uid} />;
}

/** 범례·칸 견본에 쓰는 무늬 정의. 축이 있는 그림(TrendAxisChart)도 같은 무늬를 쓴다. */
export function TrendPatterns({ uid }: { uid: string }) {
  return (
    <defs>
      <pattern id={`${uid}-category`} width="5" height="5" patternUnits="userSpaceOnUse">
        <rect width="5" height="5" className="tc-category-bg" />
        <path d="M0 2.5 H5" className="tc-category-line" />
      </pattern>
      <pattern id={`${uid}-review`} width="6" height="6" patternUnits="userSpaceOnUse">
        <rect width="6" height="6" className="tc-review-bg" />
        <path d="M-1 7 L7 -1 M-1 1 L1 -1 M5 7 L7 5" className="tc-review-line" />
      </pattern>
      <pattern id={`${uid}-fail`} width="5" height="5" patternUnits="userSpaceOnUse">
        <rect width="5" height="5" className="tc-fail-bg" />
        <path d="M0 0 L5 5 M5 0 L0 5" className="tc-fail-line" />
      </pattern>
    </defs>
  );
}

export function trendFill(uid: string, tone: VerdictTone): string | undefined {
  return tone === 'pass' || tone === 'other' ? undefined : `url(#${uid}-${tone})`;
}

function Bars({
  uid,
  labels,
  series,
  values,
  unit,
  summary,
  className,
}: Extract<TrendChartProps, { kind: 'bars' }> & { uid: string }) {
  const n = Math.max(1, values.length);
  const totals = values.map((v) => v.reduce((a, b) => a + Math.max(0, b || 0), 0));
  const peak = Math.max(1, ...totals);
  const step = BAR_W / n;
  const bw = Math.max(2, Math.min(step * 0.68, 36));
  const base = BAR_H - 1;
  const usable = BAR_H - PAD - 1;
  return (
    <svg
      className={['trend', 'trend-bars', className].filter(Boolean).join(' ')}
      viewBox={`0 0 ${BAR_W} ${BAR_H}`}
      role="img"
      aria-label={summary}
    >
      <TrendPatterns uid={uid} />
      <line x1={0} x2={BAR_W} y1={base + 0.5} y2={base + 0.5} className="tc-axis" />
      {values.map((v, i) => {
        const x = i * step + (step - bw) / 2;
        let y = base;
        const total = totals[i] ?? 0;
        const parts = series.map((s, k) => `${s.label} ${v[k] ?? 0}${unit}`).join(' · ');
        return (
          <g key={i} data-total={total}>
            <title>{`${labels[i] ?? ''} · ${total}${unit}${total ? ` (${parts})` : ''}`}</title>
            {/* 보이지 않는 칸: 막대가 낮아도 마우스를 올리면 설명이 보인다 */}
            <rect x={i * step} y={0} width={step} height={BAR_H} className="tc-hit" />
            {total === 0 ? (
              <rect x={x} y={base - 1} width={bw} height={1} className="tc-empty" />
            ) : (
              series.map((s, k) => {
                const h = (Math.max(0, v[k] ?? 0) / peak) * usable;
                if (h <= 0) return null;
                y -= h;
                return (
                  <rect
                    key={s.key}
                    x={x}
                    y={y}
                    width={bw}
                    height={h}
                    className={`tc-${s.tone}`}
                    fill={trendFill(uid, s.tone)}
                    data-series={s.key}
                  />
                );
              })
            )}
          </g>
        );
      })}
    </svg>
  );
}

/** 범례의 작은 견본 (막대와 같은 무늬) */
export function TrendSwatch({ tone }: { tone: VerdictTone }) {
  const uid = useId().replace(/:/g, '');
  return (
    <svg className="trend-swatch" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
      <TrendPatterns uid={uid} />
      <rect width="12" height="12" rx="2" className={`tc-${tone}`} fill={trendFill(uid, tone)} />
    </svg>
  );
}

function Rate({
  labels,
  values,
  limit,
  format,
  summary,
  className,
}: Extract<TrendChartProps, { kind: 'rate' }> & { uid: string }) {
  const n = values.length;
  const known = values.filter((v): v is number => v != null && Number.isFinite(v));
  const top = Math.max(limit * 1.6, (known.length ? Math.max(...known) : 0) * 1.15, 1e-6);
  const step = n > 1 ? (RATE_W - PAD * 2) / (n - 1) : 0;
  const xOf = (i: number) => (n > 1 ? PAD + i * step : RATE_W / 2);
  const yOf = (v: number) => RATE_H - PAD - (Math.min(v, top) / top) * (RATE_H - PAD * 2);
  // 값이 없는 날에서 선을 끊는다
  const runs: string[] = [];
  let current: string[] = [];
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) {
      if (current.length) runs.push(current.join(' '));
      current = [];
    } else current.push(`${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`);
  });
  if (current.length) runs.push(current.join(' '));
  const ly = yOf(limit);
  return (
    <svg
      className={['trend', 'trend-rate', className].filter(Boolean).join(' ')}
      viewBox={`0 0 ${RATE_W} ${RATE_H}`}
      role="img"
      aria-label={summary}
    >
      <line x1={0} x2={RATE_W} y1={ly} y2={ly} className="tc-limit" data-limit={limit} />
      {runs.map((points, k) =>
        points.includes(' ') ? <polyline key={k} points={points} className="tc-line" /> : null,
      )}
      {values.map((v, i) => {
        if (v == null || !Number.isFinite(v)) return null;
        const x = xOf(i);
        const y = yOf(v);
        const title = `${labels[i] ?? ''} · ${format(v)}`;
        return v > limit ? (
          <path
            key={i}
            d={`M${x} ${y - 4.5} L${x + 4.5} ${y + 3.5} L${x - 4.5} ${y + 3.5} Z`}
            className="tc-out"
            data-out="true"
          >
            <title>{title}</title>
          </path>
        ) : (
          <circle key={i} cx={x} cy={y} r={2.4} className="tc-dot">
            <title>{title}</title>
          </circle>
        );
      })}
    </svg>
  );
}
