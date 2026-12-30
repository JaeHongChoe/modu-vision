import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import '../styles/curves.css';

/**
 * 회차별 곡선 그림 (SVG). 학습 손실·검증 점수처럼 회차를 가로축으로 둔 선 몇 개를 그린다.
 * - 선은 색과 함께 선 모양(실선·점선)과 점 모양(원·네모·마름모·세모)으로 구별한다.
 * - 그림 너비는 둘레 칸에 맞추고 viewBox를 늘이지 않는다: 글자 크기가 화면 너비에 따라 바뀌지 않는다.
 * - 마우스를 올리거나, 그림을 선택하고 왼쪽·오른쪽 화살표(Home·End, Page Up·Down)를 누르면 그 회차의 값을 읽는다.
 * - 같은 값을 표로도 연다 (읽기 프로그램과 정확한 값 확인용).
 */

export type CurveTone = 'accent' | 'neutral' | 'muted' | 'fail';
export type CurveMarker = 'circle' | 'square' | 'diamond' | 'triangle';

export interface CurveLine {
  key: string;
  label: string;
  /** epochs와 같은 순서의 값. 그 회차에 값이 없으면 null */
  values: (number | null)[];
  tone: CurveTone;
  marker: CurveMarker;
  dashed?: boolean;
  /** 이 선의 값만 다르게 쓴다. 없으면 그림의 format */
  format?: (v: number) => string;
}

export interface CurveChartProps {
  title: string;
  /** 세로축 설명 (단위 포함) */
  unit: string;
  /** 가로축 이름 (회차) */
  xLabel: string;
  /** 기록된 회차 번호 (오름차순) */
  epochs: number[];
  /** 가로축 끝 (전체 회차). 학습 중이면 빈 자리로 남는다 */
  xMax?: number | null;
  lines: CurveLine[];
  /** 세로축 범위를 고정한다 (점수 0~1, 사진 수 0~N) */
  yDomain?: [number, number];
  /** 세로축 눈금을 정수로만 둔다 */
  integer?: boolean;
  format: (v: number) => string;
  tickFormat?: (v: number) => string;
  /** 보관한 회차 표시 */
  kept?: number | null;
  keptLabel?: string;
  noValue: string;
  readout: (epoch: number, parts: string[]) => string;
  sliderLabel: string;
  tableToggle: string;
  tableCaption: string;
}

const HEIGHT = 188;
const M = { top: 18, right: 16, bottom: 36, left: 52 };
const FALLBACK_WIDTH = 560;

/** 보기 좋은 눈금 간격 (1·2·5 × 10^n) */
export function niceStep(span: number, count: number): number {
  if (!(span > 0)) return 1;
  const raw = span / Math.max(1, count);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  const step = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10;
  return step * mag;
}

export function ticks(min: number, max: number, count: number, integer = false): number[] {
  let step = niceStep(max - min, count);
  if (integer) step = Math.max(1, Math.round(step));
  const out: number[] = [];
  const start = Math.ceil(min / step - 1e-9) * step;
  for (let v = start; v <= max + step * 1e-6; v += step) out.push(Number(v.toPrecision(12)));
  return out;
}

/** 값의 범위: 고정 범위가 없으면 0부터 가장 큰 값보다 조금 위까지 */
export function domainOf(lines: CurveLine[], fixed?: [number, number]): [number, number] {
  if (fixed) return fixed;
  const values = lines
    .flatMap((l) => l.values)
    .filter((v): v is number => v !== null && Number.isFinite(v));
  if (!values.length) return [0, 1];
  const lo = Math.min(0, ...values);
  const hi = Math.max(...values);
  if (hi <= lo) return [lo, lo + 1];
  const step = niceStep(hi - lo, 4);
  return [lo, Math.ceil((hi * 1.04) / step) * step];
}

/**
 * 값이 있는 점을 잇는 경로. 값이 없는 회차(null)는 건너뛰고 앞뒤 점을 잇는다:
 * 학습 엔진은 사진이 적으면 몇 회차마다만 검증하므로, 검증하지 않은 회차는 끊긴 자리가 아니다.
 */
export function pathOf(points: ([number, number] | null)[]): string {
  let d = '';
  for (const p of points) {
    if (!p) continue;
    d += `${d ? 'L' : 'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`;
  }
  return d;
}

function Marker({
  shape,
  x,
  y,
  r,
  className,
}: {
  shape: CurveMarker;
  x: number;
  y: number;
  r: number;
  className: string;
}) {
  if (shape === 'square')
    return <rect x={x - r} y={y - r} width={r * 2} height={r * 2} className={className} />;
  if (shape === 'diamond')
    return (
      <path
        d={`M${x} ${y - r * 1.3}L${x + r * 1.3} ${y}L${x} ${y + r * 1.3}L${x - r * 1.3} ${y}Z`}
        className={className}
      />
    );
  if (shape === 'triangle')
    return (
      <path
        d={`M${x} ${y - r * 1.3}L${x + r * 1.2} ${y + r}L${x - r * 1.2} ${y + r}Z`}
        className={className}
      />
    );
  return <circle cx={x} cy={y} r={r} className={className} />;
}

/** 범례 견본: 선 모양과 점 모양 */
export function CurveSwatch({ line }: { line: Pick<CurveLine, 'tone' | 'marker' | 'dashed'> }) {
  return (
    <svg className="cc-swatch" width="24" height="12" viewBox="0 0 24 12" aria-hidden="true">
      <line
        x1={1}
        x2={23}
        y1={6}
        y2={6}
        className={`cc-line cc-${line.tone}${line.dashed ? ' cc-dashed' : ''}`}
      />
      <Marker shape={line.marker} x={12} y={6} r={3} className={`cc-dot cc-${line.tone}`} />
    </svg>
  );
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(FALLBACK_WIDTH);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const w = Math.round(el.getBoundingClientRect().width);
      if (w > 0) setWidth(w);
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

export function CurveChart(props: CurveChartProps) {
  const { epochs, lines, format, noValue } = props;
  const uid = useId().replace(/:/g, '');
  const [box, width] = useWidth();
  const [picked, setPicked] = useState<number | null>(null);
  const n = epochs.length;
  const last = n - 1;
  // 검증하지 않은 회차도 직접 고를 수 있지만 처음에는 최근 측정값을 읽는다.
  const measured = epochs.findLastIndex((_, i) => lines.some((line) => line.values[i] != null));
  const index = picked === null ? (measured < 0 ? last : measured) : Math.min(picked, last);

  const plotW = Math.max(40, width - M.left - M.right);
  const plotH = HEIGHT - M.top - M.bottom;
  const x0 = epochs[0] ?? 1;
  const x1 = Math.max(props.xMax ?? 0, epochs[last] ?? 1, x0 + 1);
  const [y0, y1] = domainOf(lines, props.yDomain);
  const sx = (e: number) => M.left + ((e - x0) / (x1 - x0)) * plotW;
  const sy = (v: number) => M.top + plotH - ((v - y0) / (y1 - y0 || 1)) * plotH;
  const xTicks = ticks(x0, x1, Math.max(2, Math.floor(plotW / 70)), true).filter((t) => t >= x0);
  const yTicks = ticks(y0, y1, 4, props.integer);

  const valueText = (i: number) => {
    const epoch = epochs[i];
    if (epoch === undefined) return '';
    return props.readout(
      epoch,
      lines.map((l) => {
        const v = l.values[i];
        return `${l.label} ${v === null || v === undefined ? noValue : (l.format ?? format)(v)}`;
      }),
    );
  };

  const nearest = (clientX: number, rect: DOMRect) => {
    const e = x0 + ((clientX - rect.left - M.left) / plotW) * (x1 - x0);
    let best = 0;
    for (let i = 1; i < n; i++)
      if (Math.abs((epochs[i] as number) - e) < Math.abs((epochs[best] as number) - e)) best = i;
    return best;
  };
  const onPointer = (ev: PointerEvent<SVGSVGElement>) => {
    if (!n) return;
    setPicked(nearest(ev.clientX, ev.currentTarget.getBoundingClientRect()));
  };
  const onKey = (ev: KeyboardEvent<HTMLDivElement>) => {
    if (!n) return;
    const move: Record<string, number> = {
      ArrowLeft: index - 1,
      ArrowDown: index - 1,
      ArrowRight: index + 1,
      ArrowUp: index + 1,
      PageDown: index - 5,
      PageUp: index + 5,
      Home: 0,
      End: last,
    };
    const next = move[ev.key];
    if (next === undefined) return;
    ev.preventDefault();
    setPicked(Math.max(0, Math.min(last, next)));
  };

  const at = epochs[index];
  const keptX = props.kept != null && props.kept >= x0 && props.kept <= x1 ? sx(props.kept) : null;
  return (
    <figure className="cc" aria-labelledby={`${uid}-t`}>
      <figcaption className="cc-head">
        <span id={`${uid}-t`} className="cc-title">
          {props.title}
        </span>
        <span className="cc-unit">{props.unit}</span>
      </figcaption>
      <ul className="cc-legend">
        {lines.map((l) => (
          <li key={l.key}>
            <CurveSwatch line={l} />
            <span>{l.label}</span>
          </li>
        ))}
        {keptX !== null && props.keptLabel && (
          <li>
            <svg
              className="cc-swatch"
              width="24"
              height="12"
              viewBox="0 0 24 12"
              aria-hidden="true"
            >
              <line x1={12} x2={12} y1={0} y2={12} className="cc-kept" />
            </svg>
            <span>{props.keptLabel}</span>
          </li>
        )}
      </ul>
      <div
        ref={box}
        className="cc-box"
        role="slider"
        tabIndex={n ? 0 : -1}
        aria-label={props.sliderLabel}
        aria-valuemin={epochs[0] ?? 0}
        aria-valuemax={epochs[last] ?? 0}
        aria-valuenow={at ?? 0}
        aria-valuetext={valueText(index)}
        onKeyDown={onKey}
      >
        <svg
          className="cc-svg"
          width={width}
          height={HEIGHT}
          viewBox={`0 0 ${width} ${HEIGHT}`}
          aria-hidden="true"
          onPointerMove={onPointer}
          onPointerDown={onPointer}
          onPointerLeave={() => setPicked(null)}
        >
          {yTicks.map((t) => (
            <g key={`y${t}`}>
              <line x1={M.left} x2={M.left + plotW} y1={sy(t)} y2={sy(t)} className="cc-grid" />
              <text
                x={M.left - 6}
                y={sy(t)}
                className="cc-tick cc-tick-y"
                dominantBaseline="middle"
              >
                {(props.tickFormat ?? format)(t)}
              </text>
            </g>
          ))}
          <line
            x1={M.left}
            x2={M.left + plotW}
            y1={M.top + plotH}
            y2={M.top + plotH}
            className="cc-axis"
          />
          <line x1={M.left} x2={M.left} y1={M.top} y2={M.top + plotH} className="cc-axis" />
          {xTicks.map((t) => (
            <g key={`x${t}`}>
              <line
                x1={sx(t)}
                x2={sx(t)}
                y1={M.top + plotH}
                y2={M.top + plotH + 4}
                className="cc-axis"
              />
              <text x={sx(t)} y={M.top + plotH + 16} className="cc-tick cc-tick-x">
                {t}
              </text>
            </g>
          ))}
          <text x={M.left + plotW / 2} y={HEIGHT - 2} className="cc-tick cc-xlabel">
            {props.xLabel}
          </text>
          {keptX !== null && (
            <line
              x1={keptX}
              x2={keptX}
              y1={M.top}
              y2={M.top + plotH}
              className="cc-kept"
              data-kept={props.kept}
            />
          )}
          {at !== undefined && (
            <line x1={sx(at)} x2={sx(at)} y1={M.top} y2={M.top + plotH} className="cc-cursor" />
          )}
          {lines.map((l) => {
            const pts = epochs.map((e, i) => {
              const v = l.values[i];
              return v === null || v === undefined || !Number.isFinite(v)
                ? null
                : ([sx(e), sy(v)] as [number, number]);
            });
            // 점이 많으면 고른 회차에만 점을 찍는다 (드문 검증 점은 늘 찍는다)
            const showDots = pts.filter(Boolean).length <= 60;
            return (
              <g key={l.key} data-line={l.key}>
                <path
                  d={pathOf(pts)}
                  className={`cc-line cc-${l.tone}${l.dashed ? ' cc-dashed' : ''}`}
                />
                {pts.map((p, i) =>
                  p && (showDots || i === index) ? (
                    <Marker
                      key={i}
                      shape={l.marker}
                      x={p[0]}
                      y={p[1]}
                      r={i === index ? 4 : 2.5}
                      className={`cc-dot cc-${l.tone}${i === index ? ' cc-dot-now' : ''}`}
                    />
                  ) : null,
                )}
              </g>
            );
          })}
          <rect x={M.left} y={M.top} width={plotW} height={plotH} className="cc-hit" />
        </svg>
      </div>
      <p className="cc-readout" data-epoch={at}>
        {n ? valueText(index) : noValue}
      </p>
      <details className="cc-table">
        <summary>{props.tableToggle}</summary>
        <div className="table-wrap">
          <table className="data-table">
            <caption className="sr">{props.tableCaption}</caption>
            <thead>
              <tr>
                <th scope="col" className="num">
                  {props.xLabel}
                </th>
                {lines.map((l) => (
                  <th key={l.key} scope="col" className="num">
                    {l.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {epochs.map((e, i) => (
                <tr key={e} className={e === props.kept ? 'cc-kept-row' : undefined}>
                  <th scope="row" className="num">
                    {e}
                    {e === props.kept && props.keptLabel ? ` (${props.keptLabel})` : ''}
                  </th>
                  {lines.map((l) => {
                    const v = l.values[i];
                    return (
                      <td key={l.key} className="num">
                        {v === null || v === undefined ? noValue : (l.format ?? format)(v)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
