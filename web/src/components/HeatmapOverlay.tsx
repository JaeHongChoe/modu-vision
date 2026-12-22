import { useQuery } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { useApi } from '../api';
import type { AnomalyPrediction } from '../api/anomaly';
import type { Explanation } from '../api/types';
import { anomaly as M } from '../messages';
import { explanation as X } from '../messages.explanation';

/**
 * 사진 위 겹침 표시를 켜고 끄는 단추와 진하기. 이상 영역(결과 화면)과 모델이 본 곳(분류)이 같은 조절을 쓴다.
 * 문구를 주지 않으면 이상 영역의 문구다.
 */
export function HeatmapControls({
  overlay,
  opacity,
  onOverlay,
  onOpacity,
  label = M.heatmap,
  hint = M.heatmapHint,
}: {
  overlay: boolean;
  opacity: number;
  onOverlay: (v: boolean) => void;
  onOpacity: (v: number) => void;
  label?: string;
  hint?: ReactNode;
}) {
  return (
    <div className="heatmap-controls">
      <label className="check">
        <input type="checkbox" checked={overlay} onChange={(e) => onOverlay(e.target.checked)} />
        {label}
      </label>
      <label className="range-field">
        {M.opacity}
        <input
          type="range"
          min={10}
          max={100}
          step={5}
          value={opacity}
          disabled={!overlay}
          onChange={(e) => onOpacity(e.target.valueAsNumber)}
        />
        <span className="small muted">{opacity}%</span>
      </label>
      <span className="small muted">{hint}</span>
    </div>
  );
}

/** 원본(또는 크게 보기용) 사진 위에 같은 크기의 겹침 PNG를 겹친다. 사진 비율을 지켜 두 장이 어긋나지 않는다. */
export function HeatmapImage({
  src,
  name,
  heatmap,
  opacity,
  prediction,
  fill = false,
  outline = null,
  alt = M.heatmap,
  failedText = M.heatmapFailed,
}: {
  src: string;
  name: string;
  heatmap: string | null;
  opacity: number;
  prediction?: AnomalyPrediction;
  fill?: boolean;
  /** 크게 보기: 기준 이상 영역의 원본 해상도 경계(축소된 열지도에서 사라지는 작은 영역도 남는다). */
  outline?: string | null;
  alt?: string;
  failedText?: string;
}) {
  const [ratio, setRatio] = useState<number | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [outlineFailed, setOutlineFailed] = useState<string | null>(null);
  const { width, height, regions } = prediction ?? {};
  const r = ratio ?? (width && height ? width / height : 1);
  return (
    <div
      className={fill ? 'heat-frame fill' : 'heat-frame'}
      style={{ ['--ratio' as string]: String(r) }}
    >
      <div className="heat-image">
        <img
          src={src}
          alt={name}
          draggable={false}
          onLoad={(e) => setRatio(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight)}
        />
        {heatmap && failed !== heatmap && (
          <img
            className="heat-overlay"
            src={heatmap}
            alt={alt}
            style={{ opacity: opacity / 100 }}
            onError={() => setFailed(heatmap)}
          />
        )}
        {outline && outlineFailed !== outline && (
          <img
            className="heat-overlay heat-outline"
            src={outline}
            alt=""
            onError={() => setOutlineFailed(outline)}
          />
        )}
        {heatmap && width && height && regions && (
          <svg
            className="heat-overlay"
            viewBox={`0 0 ${width} ${height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {regions.map(({ x, y, w, h }, i) => (
              <rect
                key={i}
                x={x}
                y={y}
                width={w}
                height={h}
                fill="none"
                stroke="#fff"
                strokeWidth="1.5"
                vectorEffect="non-scaling-stroke"
              />
            ))}
          </svg>
        )}
        {heatmap && failed === heatmap && (
          <span className="heatmap-error small" role="status">
            {failedText}
          </span>
        )}
      </div>
    </div>
  );
}

/* ---------- 모델이 본 곳 (분류) ---------- */

const RETRY: ReadonlySet<string> = new Set(['time_limit', 'busy', 'failed']);

/**
 * 모델이 본 곳을 켰을 때만 서버에 묻는다. 서버는 처음 열 때 계산하고 저장해 두므로 같은 사진은 다시 계산하지 않는다.
 * 시간 초과·혼잡처럼 다시 하면 될 수 있는 경우만 다음에 켤 때 다시 묻는다.
 */
export function useExplanation(url: string | null | undefined, enabled: boolean) {
  const read = useApi().explanation;
  return useQuery<Explanation>({
    queryKey: ['explanation', url],
    queryFn: () => (read as NonNullable<typeof read>)(url as string),
    enabled: enabled && Boolean(url && read),
    staleTime: (q) =>
      q.state.data && !q.state.data.available && RETRY.has(q.state.data.reasonCode ?? '')
        ? 0
        : Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  });
}

/** 켤 수 있는 사진인가 (서버가 묻는 주소를 주고, 이 어댑터가 물을 수 있다) */
export function useExplanationAvailable(url: string | null | undefined): boolean {
  const read = useApi().explanation;
  return Boolean(url && read);
}

/** 켠 동안의 상태 한 줄: 계산 중이거나, 표시할 수 없는 이유. 표시할 수 있으면 아무것도 쓰지 않는다. */
export function ExplanationStatus({ state }: { state: ReturnType<typeof useExplanation> }) {
  if (state.isFetching && !state.data)
    return (
      <p className="small muted" role="status">
        {X.loading}
      </p>
    );
  if (state.isError)
    return (
      <p className="small muted" role="status">
        {X.requestFailed}
      </p>
    );
  const data = state.data;
  if (!data || data.available) return null;
  return (
    <p className="small muted" role="status" data-reason={data.reasonCode ?? undefined}>
      {(data.reasonCode && X.reasons[data.reasonCode]) || data.reason || X.reasons.failed}
    </p>
  );
}

/** 크게 보기·재검 화면의 조절: 이상 영역 표시와 같은 단추·진하기에 "불량의 위치가 아님" 한 문장을 붙인다. */
export function ExplanationControls({
  on,
  onChange,
  opacity,
  onOpacity,
  state,
}: {
  on: boolean;
  onChange: (on: boolean) => void;
  opacity: number;
  onOpacity: (v: number) => void;
  state: ReturnType<typeof useExplanation>;
}) {
  return (
    <div className="stack explanation-controls" data-testid="explanation-controls">
      <HeatmapControls
        overlay={on}
        opacity={opacity}
        onOverlay={onChange}
        onOpacity={onOpacity}
        label={X.toggle}
        hint={X.note}
      />
      {on && <ExplanationStatus state={state} />}
    </div>
  );
}

/** 뷰어(ZoomStage) 위에 겹치는 지도. 사진과 같은 비율의 투명 PNG를 사진 자리에 꽉 채운다. */
export function ExplanationLayer({ src, opacity }: { src: string; opacity: number }) {
  const [failed, setFailed] = useState<string | null>(null);
  if (failed === src)
    return (
      <span className="heatmap-error small" role="status">
        {X.imageFailed}
      </span>
    );
  return (
    <img
      className="heat-overlay explanation-layer"
      src={src}
      alt={X.alt}
      draggable={false}
      style={{ opacity: opacity / 100 }}
      onError={() => setFailed(src)}
    />
  );
}

/** 목록 칸의 작은 사진 위 지도 (사진과 같이 칸을 꽉 채워 잘린다). 켠 목록에서만 묻는다. */
export function ExplanationThumb({ url }: { url: string }) {
  const state = useExplanation(url, true);
  const src = state.data?.available ? state.data.mapUrl : null;
  if (!src) return null;
  return (
    <img
      className="heat-overlay explanation-thumb"
      src={src}
      alt=""
      aria-hidden="true"
      draggable={false}
    />
  );
}
