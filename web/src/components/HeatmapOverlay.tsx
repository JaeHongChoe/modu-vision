import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useQuery } from '../api/cacheWrite';
import { useState, type ReactNode } from 'react';
import { useApi } from '../api';
import type { AnomalyPrediction } from '../api/anomaly';
import type { Explanation } from '../api/types';
import { anomaly as M } from '../messages';
import { explanation as X } from '../messages.explanation';

/**
 * 사진 위 겹침 표시를 켜고 끄는 단추와, 켠 동안의 진하기. 이상 영역(결과 화면)과 모델이 본 곳(분류)이 같은 조절을 쓴다.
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
      {overlay && (
        <label className="range-field">
          {M.opacity}
          <input
            type="range"
            min={10}
            max={100}
            step={5}
            value={opacity}
            onChange={(e) => onOpacity(e.target.valueAsNumber)}
          />
          <span className="small muted">{opacity}%</span>
        </label>
      )}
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

const EXPLANATION = 'explanation';
const watched = new WeakSet<QueryClient>();

/**
 * 표시를 끄면 그 자리에서 요청을 취소하고 받아 둔 그림을 버린다. 끄는 것만으로는 조회가 사라지지 않아,
 * 그대로 두면 다시 켰을 때 볼 수 있는지 묻기 전에 이전 그림이 보인다.
 */
function dropWhenOff(client: QueryClient) {
  if (watched.has(client)) return;
  watched.add(client);
  client.getQueryCache().subscribe((event) => {
    if (
      event.type === 'observerOptionsUpdated' &&
      event.query.queryKey[0] === EXPLANATION &&
      !event.query.isActive() &&
      (event.query.state.data !== undefined || event.query.state.fetchStatus !== 'idle')
    )
      event.query.reset();
  });
}

/**
 * 모델이 본 곳을 켰을 때만 서버에 묻는다. 서버는 처음 열 때 계산하고 저장해 두므로 같은 사진은 다시 계산하지 않는다.
 * 볼 수 있는지는 판정과 두 사람 확인에 따라 달라지므로 답을 화면에 남겨 두지 않는다. 열 때마다 다시 묻고,
 * 닫으면 답과 남은 요청을 함께 버린다. `version`은 그 행의 판정 상태로, 바뀌면 받아 둔 그림을 쓰지 않는다.
 * 다시 묻기에 실패하면 어느 답의 근거인지 말할 수 없으므로 그림도 함께 거둔다.
 */
export function useExplanation(
  url: string | null | undefined,
  enabled: boolean,
  version?: string | number,
) {
  const read = useApi().explanation;
  dropWhenOff(useQueryClient());
  const { data, isFetching, isError } = useQuery<Explanation>({
    queryKey: version === undefined ? [EXPLANATION, url] : [EXPLANATION, url, version],
    queryFn: ({ signal }) => (read as NonNullable<typeof read>)(url as string, signal),
    enabled: enabled && Boolean(url && read),
    staleTime: 0,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  });
  return { data: isError ? undefined : data, isFetching, isError };
}

/**
 * 지도를 켰는지. 사진은 늘 있는 그대로 열린다: 옅은 불량이 표시에 가려지면 안 된다.
 * 불량이라는 답의 사진에서 사람이 켜면 이 화면을 여는 동안 그런 사진끼리 이어지고, 저장하지 않는다.
 * 양품이라는 답의 사진은 켠 사진 한 장에서만 켜진다. 다른 사진으로 넘어가면 다시 꺼진 상태다.
 */
export function useMapSwitch(photo: string | number | null | undefined, keepsChoice: boolean) {
  const [kept, setKept] = useState(false);
  const [opened, setOpened] = useState<string | number | null>(null);
  if (opened !== null && opened !== photo) setOpened(null);
  const on = keepsChoice ? kept : photo != null && opened === photo;
  const change = (next: boolean) =>
    keepsChoice ? setKept(next) : setOpened(next && photo != null ? photo : null);
  return [on, change] as const;
}

/** 켤 수 있는 사진인가 (서버가 묻는 주소를 주고, 이 어댑터가 물을 수 있다) */
export function useExplanationAvailable(url: string | null | undefined): boolean {
  const read = useApi().explanation;
  return Boolean(url && read);
}

/** 켠 동안의 상태: 계산 중이거나, 표시할 수 없는 이유. 표시할 수 있으면 어느 답의 근거인지와 한계를 쓴다. */
export function ExplanationStatus({
  state,
  otherPhoto = false,
}: {
  state: ReturnType<typeof useExplanation>;
  /** 화면의 사진이 지도를 만든 사진과 다른 파일이다 */
  otherPhoto?: boolean;
}) {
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
  if (!data) return null;
  if (data.available && otherPhoto)
    return (
      <p className="small muted" role="status" data-reason="other_photo">
        {X.otherPhoto}
      </p>
    );
  if (data.available)
    return (
      <>
        {data.target && <p className="small muted">{X.target(data.target)}</p>}
        {data.method === 'patch_similarity' && (
          <p className="small warn-text" role="note">
            {X.oftenMisses}
          </p>
        )}
      </>
    );
  return (
    <p className="small muted" role="status" data-reason={data.reasonCode ?? undefined}>
      {data.reason || (data.reasonCode && X.reasons[data.reasonCode]) || X.reasons.failed}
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
  otherPhoto,
}: {
  on: boolean;
  onChange: (on: boolean) => void;
  opacity: number;
  onOpacity: (v: number) => void;
  state: ReturnType<typeof useExplanation>;
  otherPhoto?: boolean;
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
      {on && <ExplanationStatus state={state} otherPhoto={otherPhoto} />}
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
  // 빈 칸을 '모델이 본 곳이 없다'로 읽지 않도록, 받지 못한 사진은 받지 못했다고 쓴다.
  if (!src)
    return state.isFetching ? null : <span className="heatmap-error small">{X.thumbMissing}</span>;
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
