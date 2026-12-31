import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { PreviewPhoto } from '../api/evaluationCharts';
import { BIN_COUNT, type HistogramBin, type Outcome } from '../domain/thresholdPreview';
import {
  domainFraction,
  FULL_DOMAIN,
  percentText,
  tickDecimals,
  ticks,
  type ScoreDomain,
} from '../domain/scoreAxis';
import { evalCharts as M } from '../messages.evalcharts';
import { result2 as R2 } from '../messages.result2';
import '../styles/evalcharts.css';

/**
 * 점수 분포 (직접 그리는 SVG). 줄마다 구간(domain, 기본 0~1)을 50칸으로 나눠 막대를 쌓는다:
 * 아래부터 실제 양품, 잡은 불량, 놓친 불량. 구간을 확대하면 구간 아래의 사진은 왼쪽 "구간 아래" 칸에 모인다.
 * 바탕색은 그 줄의 판정 구간(합격·재검·불합격)이고, 굵은 세로선이 지금 고른 기준값이다.
 * 색만으로 구별하지 않는다: 잡은 불량은 빗금, 놓친 불량은 진한 채움과 위의 세모 표시.
 * 마우스를 올리거나 키보드로 칸을 고르면 설명이 보이고, 누르거나 Enter로 그 칸의 사진을 연다.
 * 그림의 크기를 재어 viewBox를 픽셀과 같게 두므로 글자가 늘어나지 않는다.
 */

export interface HistogramLaneView {
  key: string;
  label: string;
  bins: HistogramBin[];
  none: HistogramBin;
  /** 정확히 100%인 사진 */
  exact?: HistogramBin;
  /** 확대한 구간 아래의 사진 */
  below?: HistogramBin;
  zones: { from: number; to: number; outcome: Outcome }[];
}

export interface ScoreHistogramProps {
  lanes: HistogramLaneView[];
  /** 지금 고른 기준값 (0~1) */
  threshold: number;
  /** 그리는 점수 구간. 기본 0~1 */
  domain?: ScoreDomain;
  /** 저장된 기준값. 고른 값과 다르면 점선으로 그린다 */
  saved: number | null;
  xLabel: string;
  noneLabel: string;
  /** 점수 없는 칸을 늘 보일지 (검출의 박스 없음) */
  showNone: boolean;
  /** 자동 합격 보류 중: 합격 구간에 빗금을 덧그리고 이름을 바꾼다 */
  held: boolean;
  summary: string;
  onThreshold?: (value: number) => void;
  onOpen: (photos: PreviewPhoto[], title: string) => void;
  /** 점수 축의 자리(px). 그 아래의 기준 막대를 같은 폭으로 맞춘다 */
  onAxis?: (axis: { left: number; width: number }) => void;
}

// 줄 제목, 저장한 기준, 손잡이가 서로 겹치지 않도록 고정된 자리를 둔다.
const LANE_H = 150;
const LANE_GAP = 30;
const TOP = 57;
const BOTTOM = 42;
const LEFT = 52;
const RIGHT = 14;
const NONE_W = 60;
const NONE_GAP = 22;
const BELOW_W = 70;
const EXACT_W = 100;

type Focus = { lane: number; bin: number }; // bin -1 = 점수 없음, -2 = 구간 아래

const EMPTY: HistogramBin = { good: [], caught: [], missed: [] };

const total = (b: HistogramBin) => b.good.length + b.caught.length + b.missed.length;
const photosOf = (b: HistogramBin) => [...b.missed, ...b.caught, ...b.good];

function niceMax(n: number): number {
  if (n <= 4) return Math.max(1, n);
  const pow = 10 ** Math.floor(Math.log10(n));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * pow >= n) return m * pow;
  return 10 * pow;
}

export function ScoreHistogram({
  lanes,
  threshold,
  domain = FULL_DOMAIN,
  saved,
  xLabel,
  noneLabel,
  showNone,
  held,
  summary,
  onThreshold,
  onOpen,
  onAxis,
}: ScoreHistogramProps) {
  const uid = useId().replace(/:/g, '');
  const box = useRef<HTMLDivElement>(null);
  const tip = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(720);
  const [hover, setHover] = useState<Focus | null>(null);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [focused, setFocused] = useState(false);
  const [dragging, setDragging] = useState(false);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setWidth(Math.max(320, Math.round(el.clientWidth)));
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const hasNone = showNone || lanes.some((l) => total(l.none) > 0);
  const zoomed = domain.from > 0 || domain.to < 1;
  const belowLeft = LEFT + (hasNone ? NONE_W + NONE_GAP : 0);
  const plotLeft = belowLeft + (zoomed ? BELOW_W + NONE_GAP : 0);
  const hasExact = lanes.some((l) => l.exact);
  const plotW = Math.max(100, width - plotLeft - RIGHT - (hasExact ? EXACT_W + NONE_GAP : 0));
  const exactLeft = plotLeft + plotW + NONE_GAP;
  useLayoutEffect(() => onAxis?.({ left: plotLeft, width: plotW }), [onAxis, plotLeft, plotW]);
  const height = TOP + lanes.length * LANE_H + (lanes.length - 1) * LANE_GAP + BOTTOM;
  const x = (v: number) => plotLeft + domainFraction(domain, v) * plotW;
  const savedAtRight = saved !== null && x(saved) > plotLeft + plotW - 90;
  const decimals = tickDecimals(domain);
  const binPct = (i: number) => domain.from + ((domain.to - domain.from) * i) / BIN_COUNT;
  const laneTop = (i: number) => TOP + i * (LANE_H + LANE_GAP);
  const peak = useMemo(
    () =>
      niceMax(
        Math.max(
          1,
          ...lanes.flatMap((l) => [
            total(l.none),
            total(l.below ?? EMPTY),
            total(l.exact ?? EMPTY),
            ...l.bins.map(total),
          ]),
        ),
      ),
    [lanes],
  );
  const binW = plotW / BIN_COUNT;
  // 큰 숫자가 옆 칸을 가리면 세로로 쓴다. 기준을 끌어도 막대 눈금은 움직이지 않는다.
  const tooWide = (count: number) => count >= 10 && String(count).length * 8 + 2 > binW;
  const labelHeight = tooWide(peak) ? Math.max(14, String(peak).length * 8) : 14;
  const barHeight = LANE_H - 36 - labelHeight;

  const bin = (f: Focus) => {
    const lane = lanes[f.lane];
    if (!lane) return null;
    if (f.bin === BIN_COUNT) return lane.exact;
    return f.bin === -1 ? lane.none : f.bin === -2 ? (lane.below ?? EMPTY) : lane.bins[f.bin];
  };
  const belowText = R2.chart.belowRange(percentText(domain.from, decimals));
  const rangeOf = (f: Focus) => {
    if (f.bin === -1) return noneLabel;
    if (f.bin === -2) return belowText;
    if (f.bin === BIN_COUNT) return M.endpoint;
    const from = percentText(binPct(f.bin), zoomed ? decimals + 1 : 0);
    if (hasExact && f.bin === BIN_COUNT - 1) return M.upperBin(from);
    return R2.chart.binRange(from, percentText(binPct(f.bin + 1), zoomed ? decimals + 1 : 0));
  };
  const titleOf = (f: Focus) => `${lanes[f.lane]?.label ?? ''} · ${rangeOf(f)}`;
  const linesOf = (b: HistogramBin) => {
    const out: { text: string; missed?: boolean }[] = [];
    if (b.good.length) out.push({ text: M.binLines.good(b.good.length) });
    if (b.caught.length) out.push({ text: M.binLines.caught(b.caught.length) });
    if (b.missed.length) out.push({ text: M.binLines.missed(b.missed.length), missed: true });
    if (!out.length) out.push({ text: M.binLines.empty });
    return out;
  };
  const open = (f: Focus) => {
    const b = bin(f);
    if (b && total(b) > 0) onOpen(photosOf(b), titleOf(f));
  };

  // 키보드: 비어 있지 않은 칸만 옮겨 다닌다
  const filled = (lane: number) => {
    const l = lanes[lane];
    if (!l) return [];
    const ids = l.bins.flatMap((b, i) => (total(b) > 0 ? [i] : []));
    if (l.exact && total(l.exact) > 0) ids.push(BIN_COUNT);
    const below = zoomed && total(l.below ?? EMPTY) > 0 ? [-2] : [];
    return total(l.none) > 0 ? [-1, ...below, ...ids] : [...below, ...ids];
  };
  const firstFocus = (): Focus | null => {
    for (let i = 0; i < lanes.length; i++) {
      const ids = filled(i);
      if (ids.length) return { lane: i, bin: ids[0]! };
    }
    return null;
  };
  const onKeyDown = (e: React.KeyboardEvent) => {
    const now = focus ?? firstFocus();
    if (!now) return;
    const ids = filled(now.lane);
    const at = Math.max(0, ids.indexOf(now.bin));
    let next: Focus;
    if (e.key === 'ArrowRight')
      next = { lane: now.lane, bin: ids[Math.min(ids.length - 1, at + 1)]! };
    else if (e.key === 'ArrowLeft') next = { lane: now.lane, bin: ids[Math.max(0, at - 1)]! };
    else if (e.key === 'Home') next = { lane: now.lane, bin: ids[0]! };
    else if (e.key === 'End') next = { lane: now.lane, bin: ids[ids.length - 1]! };
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const lane = now.lane + (e.key === 'ArrowDown' ? 1 : -1);
      const other = filled(lane);
      if (other.length) {
        const nearest = other.reduce((a, b) =>
          Math.abs(b - now.bin) < Math.abs(a - now.bin) ? b : a,
        );
        next = { lane, bin: nearest };
      } else next = now;
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      open(now);
      return;
    } else return;
    e.preventDefault();
    setFocus(next);
  };

  // 기준값 손잡이 끌기
  const valueAt = (clientX: number) => {
    const rect = svg.current?.getBoundingClientRect();
    if (!rect) return threshold;
    const f = Math.min(1, Math.max(0, (clientX - rect.left - plotLeft) / plotW));
    return domain.from + f * (domain.to - domain.from);
  };
  const move = useRef<(clientX: number) => void>(() => undefined);
  move.current = (clientX: number) => onThreshold?.(valueAt(clientX));
  useEffect(() => {
    if (!dragging) return;
    const end = () => setDragging(false);
    const drag = (e: PointerEvent) => move.current(e.clientX);
    window.addEventListener('pointermove', drag);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    return () => {
      window.removeEventListener('pointermove', drag);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
    };
  }, [dragging]);

  const shown = hover ?? (focused ? (focus ?? firstFocus()) : null);
  const shownBin = shown ? bin(shown) : null;
  const binRect = (i: number) => {
    if (i === -1) return { x: LEFT, width: NONE_W };
    if (i === -2) return { x: belowLeft, width: BELOW_W };
    if (i === BIN_COUNT) return { x: exactLeft, width: EXACT_W };
    return { x: plotLeft + i * binW, width: binW };
  };
  const rect = binRect(shown?.bin ?? 0);
  const tipTop = shown ? laneTop(shown.lane) : 0;
  const tipLeft = rect.x + rect.width / 2;
  // 위쪽 메뉴에 가릴 때는 막대 아래에 표시한다. 스크롤 중에도 설명이 잘리지 않게 한다.
  useLayoutEffect(() => {
    const node = tip.current;
    const frame = box.current;
    if (!node || !frame) return;
    const place = () => {
      const room =
        frame.getBoundingClientRect().top +
        tipTop -
        (document.querySelector('.top')?.getBoundingClientRect().bottom ?? 0);
      const below = room < node.offsetHeight + 8;
      node.style.top = (below ? tipTop + LANE_H + 6 : tipTop - node.offsetHeight - 6) + 'px';
      const edge = node.offsetWidth / 2;
      node.style.left = Math.max(edge, Math.min(tipLeft, width - edge)) + 'px';
    };
    place();
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    return () => {
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  }, [shownBin, tipTop, tipLeft, width]);
  const xTicks = zoomed ? ticks(domain) : Array.from({ length: 11 }, (_, i) => i / 10);
  const yTicks = [0, peak / 2, peak].filter((v, i, a) => a.indexOf(v) === i && Number.isInteger(v));

  return (
    <div className="score-histogram" ref={box}>
      <div
        className="sh-frame"
        role="group"
        tabIndex={0}
        aria-label={summary}
        aria-describedby={`${uid}-keys`}
        onKeyDown={onKeyDown}
        onFocus={() => {
          setFocused(true);
          if (!focus) setFocus(firstFocus());
        }}
        onBlur={() => setFocused(false)}
        onPointerLeave={() => setHover(null)}
      >
        <svg
          ref={svg}
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          aria-hidden="true"
          className={dragging ? 'is-dragging' : undefined}
        >
          <defs>
            <pattern id={`${uid}-caught`} width="5" height="5" patternUnits="userSpaceOnUse">
              <rect width="5" height="5" className="sh-caught-bg" />
              <path d="M-1 6 L6 -1 M-1 1 L1 -1 M4 6 L6 4" className="sh-caught-line" />
            </pattern>
            <pattern id={`${uid}-held`} width="8" height="8" patternUnits="userSpaceOnUse">
              <path d="M-1 9 L9 -1" className="sh-held-line" />
            </pattern>
          </defs>
          {lanes.map((lane, li) => {
            const top = laneTop(li);
            const base = top + LANE_H;
            const y = (n: number) => base - (n / peak) * barHeight;
            const stack = (b: HistogramBin, left: number, w: number) => {
              let at = base;
              const parts: [number, string, string | undefined][] = [
                [b.good.length, 'sh-good', undefined],
                [b.caught.length, 'sh-caught', `url(#${uid}-caught)`],
                [b.missed.length, 'sh-missed', undefined],
              ];
              return parts.map(([n, cls, fill]) => {
                if (!n) return null;
                const h = base - y(n);
                at -= h;
                return (
                  <rect
                    key={cls}
                    x={left}
                    y={at}
                    width={w}
                    height={h}
                    className={cls}
                    fill={fill}
                  />
                );
              });
            };
            const marker = (b: HistogramBin, cx: number, index?: number) => {
              if (!b.missed.length) return null;
              const vertical = index !== undefined && tooWide(b.missed.length);
              return (
                <g
                  key={index}
                  className="sh-missed-mark"
                  transform={`translate(${cx} ${y(total(b))})`}
                >
                  <path d="M-5 -10 L5 -10 L0 -3 Z" />
                  <text
                    transform={vertical ? 'translate(4 -13) rotate(-90)' : 'translate(0 -13)'}
                    textAnchor={vertical ? 'start' : 'middle'}
                  >
                    {b.missed.length}
                  </text>
                </g>
              );
            };
            const exactOutcome = lane.zones.at(-1)?.outcome ?? 'review';
            const exactHeld = exactOutcome === 'pass' && held;
            const boundaries = lane.zones
              .slice(1)
              .map((z) => z.from)
              .filter((v) => v >= domain.from && v <= domain.to);
            return (
              <g key={lane.key} data-lane={lane.key}>
                <text x={plotLeft} y={top - (li === 0 ? 39 : 9)} className="sh-lane-label">
                  {lane.label}
                </text>
                {lane.zones.map((z) => (
                  <g key={z.outcome}>
                    <rect
                      x={x(z.from)}
                      y={top}
                      width={Math.max(0, x(z.to) - x(z.from))}
                      height={LANE_H}
                      className={`sh-zone sh-zone-${z.outcome}`}
                      data-zone={z.outcome}
                    />
                    {held && z.outcome === 'pass' && (
                      <rect
                        x={x(z.from)}
                        y={top}
                        width={Math.max(0, x(z.to) - x(z.from))}
                        height={LANE_H}
                        fill={`url(#${uid}-held)`}
                      />
                    )}
                    {x(z.to) - x(z.from) > 46 && (
                      <text
                        x={(x(z.from) + x(z.to)) / 2}
                        y={top + 14}
                        textAnchor="middle"
                        className={`sh-zone-label sh-zone-label-${z.outcome}`}
                      >
                        {held && z.outcome === 'pass' && x(z.to) - x(z.from) > 110
                          ? M.zoneHeld
                          : M.zones[z.outcome]}
                      </text>
                    )}
                  </g>
                ))}
                {/* y축 */}
                {yTicks.map((v) => (
                  <g key={v}>
                    <line
                      x1={plotLeft}
                      x2={plotLeft + plotW}
                      y1={y(v)}
                      y2={y(v)}
                      className="sh-grid"
                    />
                    <text x={LEFT - 8} y={y(v) + 4} textAnchor="end" className="sh-tick">
                      {v}
                    </text>
                  </g>
                ))}
                <line
                  x1={plotLeft}
                  x2={plotLeft + plotW}
                  y1={base + 0.5}
                  y2={base + 0.5}
                  className="sh-axis"
                />
                {hasNone && (
                  <g data-bin="none">
                    <rect x={LEFT} y={top} width={NONE_W} height={LANE_H} className="sh-none-bg" />
                    {stack(lane.none, LEFT + 4, NONE_W - 8)}
                    {marker(lane.none, LEFT + NONE_W / 2)}
                    <rect
                      x={LEFT}
                      y={top}
                      width={NONE_W}
                      height={LANE_H}
                      className="sh-hit"
                      onPointerEnter={() => setHover({ lane: li, bin: -1 })}
                      onClick={() => open({ lane: li, bin: -1 })}
                    />
                  </g>
                )}
                {zoomed && (
                  <g data-bin="below">
                    <rect
                      x={belowLeft}
                      y={top}
                      width={BELOW_W}
                      height={LANE_H}
                      className="sh-none-bg"
                    />
                    {stack(lane.below ?? EMPTY, belowLeft + 4, BELOW_W - 8)}
                    {marker(lane.below ?? EMPTY, belowLeft + BELOW_W / 2)}
                    <rect
                      x={belowLeft}
                      y={top}
                      width={BELOW_W}
                      height={LANE_H}
                      className="sh-hit"
                      onPointerEnter={() => setHover({ lane: li, bin: -2 })}
                      onClick={() => open({ lane: li, bin: -2 })}
                    />
                  </g>
                )}
                {lane.bins.map((b, bi) => {
                  const left = plotLeft + bi * binW;
                  return (
                    <g key={bi} data-bin={bi} data-total={total(b)} data-missed={b.missed.length}>
                      {stack(b, left + 0.75, Math.max(1, binW - 1.5))}
                      <rect
                        x={left}
                        y={top}
                        width={binW}
                        height={LANE_H}
                        className="sh-hit"
                        onPointerEnter={() => setHover({ lane: li, bin: bi })}
                        onClick={() => open({ lane: li, bin: bi })}
                      />
                    </g>
                  );
                })}
                {lane.exact && (
                  <g
                    data-bin="exact"
                    data-total={total(lane.exact)}
                    data-missed={lane.exact.missed.length}
                  >
                    <rect
                      x={exactLeft}
                      y={top}
                      width={EXACT_W}
                      height={LANE_H}
                      className={`sh-zone sh-zone-${exactOutcome}`}
                    />
                    {exactHeld && (
                      <rect
                        x={exactLeft}
                        y={top}
                        width={EXACT_W}
                        height={LANE_H}
                        fill={`url(#${uid}-held)`}
                      />
                    )}
                    <text
                      x={exactLeft + EXACT_W / 2}
                      y={top + 14}
                      textAnchor="middle"
                      className="sh-zone-label"
                    >
                      {exactHeld ? M.endpointHeld : M.zones[exactOutcome]}
                    </text>
                    {stack(lane.exact, exactLeft + EXACT_W / 4, EXACT_W / 2)}
                    {marker(lane.exact, exactLeft + EXACT_W / 2)}
                    <rect
                      x={exactLeft}
                      y={top}
                      width={EXACT_W}
                      height={LANE_H}
                      className="sh-hit"
                      onPointerEnter={() => setHover({ lane: li, bin: BIN_COUNT })}
                      onClick={() => open({ lane: li, bin: BIN_COUNT })}
                    />
                  </g>
                )}
                {boundaries.map((v) => (
                  <line
                    key={v}
                    x1={x(v)}
                    x2={x(v)}
                    y1={top}
                    y2={base}
                    className={v === threshold ? 'sh-line-threshold' : 'sh-line-boundary'}
                  />
                ))}
                {saved !== null && saved !== threshold && saved >= domain.from && (
                  <line x1={x(saved)} x2={x(saved)} y1={top} y2={base} className="sh-line-saved" />
                )}
                {lane.bins.map((b, bi) => marker(b, plotLeft + (bi + 0.5) * binW, bi))}
                {shown && shown.lane === li && (
                  <rect {...rect} y={top} height={LANE_H} className="sh-focus" />
                )}
              </g>
            );
          })}
          {/* 기준값 손잡이: 첫 줄 위. 옮길 수 없으면 두지 않는다 */}
          {onThreshold && (
            <g
              className="sh-handle"
              transform={`translate(${x(threshold)} ${TOP - 2})`}
              onPointerDown={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
            >
              <title>{M.dragHandle}</title>
              <path d="M-6 -12 L6 -12 L6 -4 L0 2 L-6 -4 Z" />
            </g>
          )}
          {saved !== null && saved !== threshold && saved >= domain.from && (
            <text
              x={x(saved) + (savedAtRight ? -4 : 4)}
              textAnchor={savedAtRight ? 'end' : 'start'}
              y={TOP - 20}
              className="sh-saved-label"
            >
              {M.savedTag}
            </text>
          )}
          {/* x축 */}
          {xTicks.map((v) => (
            <g key={v}>
              <line
                x1={x(v)}
                x2={x(v)}
                y1={height - BOTTOM}
                y2={height - BOTTOM + 4}
                className="sh-axis"
              />
              <text x={x(v)} y={height - BOTTOM + 16} textAnchor="middle" className="sh-tick">
                {zoomed ? percentText(v, decimals) : Math.round(v * 100)}
              </text>
            </g>
          ))}
          {hasExact && (
            <text
              x={exactLeft + EXACT_W / 2}
              y={height - BOTTOM + 16}
              textAnchor="middle"
              className="sh-tick"
              data-testid="sh-exact-tick"
            >
              {M.endpoint}
            </text>
          )}
          {zoomed && (
            <text
              x={belowLeft + BELOW_W / 2}
              y={height - BOTTOM + 16}
              textAnchor="middle"
              className="sh-tick"
              data-testid="sh-below-tick"
            >
              {`<${percentText(domain.from, decimals)}`}
            </text>
          )}
          {hasNone && (
            <text
              x={LEFT + NONE_W / 2}
              y={height - BOTTOM + 16}
              textAnchor="middle"
              className="sh-tick"
            >
              {noneLabel}
            </text>
          )}
          <text
            x={plotLeft + plotW / 2}
            y={height - 4}
            textAnchor="middle"
            className="sh-axis-title"
          >
            {xLabel}
          </text>
          <text
            transform={`translate(12 ${TOP + (height - TOP - BOTTOM) / 2}) rotate(-90)`}
            textAnchor="middle"
            className="sh-axis-title"
          >
            {M.yLabel}
          </text>
        </svg>
        {shown && shownBin && (
          <div className="sh-tip" ref={tip} role="presentation">
            <b>{titleOf(shown)}</b>
            {linesOf(shownBin).map((l) => (
              <span key={l.text} className={l.missed ? 'is-missed' : undefined}>
                {l.text}
              </span>
            ))}
            {total(shownBin) > 0 && <span className="muted">{M.binLines.open}</span>}
          </div>
        )}
      </div>
      <p id={`${uid}-keys`} className="sr">
        {M.chartKeys}
      </p>
      <p className="sr" aria-live="polite">
        {focused && shown && shownBin
          ? `${titleOf(shown)}: ${linesOf(shownBin)
              .map((l) => l.text)
              .join(', ')}`
          : ''}
      </p>
    </div>
  );
}

/** 범례의 작은 견본 (그림과 같은 채움) */
export function HistogramSwatch({ kind }: { kind: 'good' | 'caught' | 'missed' | 'saved' }) {
  const uid = useId().replace(/:/g, '');
  return (
    <svg className="sh-swatch" width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
      <defs>
        <pattern id={`${uid}-c`} width="5" height="5" patternUnits="userSpaceOnUse">
          <rect width="5" height="5" className="sh-caught-bg" />
          <path d="M-1 6 L6 -1 M-1 1 L1 -1 M4 6 L6 4" className="sh-caught-line" />
        </pattern>
      </defs>
      {kind === 'saved' ? (
        <line x1="7" x2="7" y1="0" y2="14" className="sh-line-saved" />
      ) : (
        <rect
          width="14"
          height="14"
          rx="2"
          className={`sh-${kind}`}
          fill={kind === 'caught' ? `url(#${uid}-c)` : undefined}
        />
      )}
    </svg>
  );
}

/**
 * 전체 범위(0~100%)의 작은 분포. 확대한 그림 옆에 두어, 확대 구간이 전체의 어디이고 그 밖에 사진이 얼마나 있는지 보인다.
 * bins는 0~1을 50칸(2%씩)으로 나눈 사진 수, missed는 그중 놓친 불량 수다.
 */
export function ScoreOverview({
  bins,
  missed,
  domain,
  threshold,
  label,
}: {
  bins: number[];
  missed: number[];
  domain: ScoreDomain;
  threshold: number;
  label: string;
}) {
  const W = 232;
  const H = 58;
  const L = 6;
  const R = 6;
  const T = 6;
  const B = 16;
  const pw = W - L - R;
  const ph = H - T - B;
  const peak = Math.max(1, ...bins);
  const bw = pw / Math.max(1, bins.length);
  const xs = (v: number) => L + Math.min(1, Math.max(0, v)) * pw;
  return (
    <figure className="sh-overview" data-testid="score-overview">
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
        <rect
          x={xs(domain.from)}
          y={T - 4}
          width={Math.max(2, xs(domain.to) - xs(domain.from))}
          height={ph + 4}
          className="sh-overview-focus"
        />
        {bins.map((n, i) =>
          n > 0 ? (
            <rect
              key={i}
              x={L + i * bw + 0.5}
              y={T + ph - Math.max(1.5, (n / peak) * ph)}
              width={Math.max(1, bw - 1)}
              height={Math.max(1.5, (n / peak) * ph)}
              className={(missed[i] ?? 0) > 0 ? 'sh-missed' : 'sh-good'}
            />
          ) : null,
        )}
        <line x1={L} x2={L + pw} y1={T + ph + 0.5} y2={T + ph + 0.5} className="sh-axis" />
        <line
          x1={xs(threshold)}
          x2={xs(threshold)}
          y1={T - 4}
          y2={T + ph}
          className="sh-line-threshold"
        />
        {[0, 0.5, 1].map((v) => (
          <text
            key={v}
            x={xs(v)}
            y={H - 3}
            textAnchor={v === 0 ? 'start' : v === 1 ? 'end' : 'middle'}
            className="sh-tick"
          >
            {Math.round(v * 100)}
          </text>
        ))}
      </svg>
      <figcaption className="small muted">{R2.chart.overviewCaption}</figcaption>
    </figure>
  );
}
