import type { InspectionPhotoView } from '../../api';
import { region } from '../../messages.region';

type Region = NonNullable<InspectionPhotoView['region']>;
type Shape = Region['include'][number];

/** 서버의 좌표는 바로 세운 사진의 0~1이다. 사진 보기의 크기(EXIF 방향을 적용한 원본 픽셀)로 옮긴다. */
function Line({ shape, size }: { shape: Shape; size: { width: number; height: number } }) {
  const points = shape.points.map(([x = 0, y = 0]) => [x * size.width, y * size.height] as const);
  const [a, b] = points;
  if (shape.kind === 'rect' && a && b)
    return <rect x={a[0]} y={a[1]} width={b[0] - a[0]} height={b[1] - a[1]} />;
  return <polygon points={points.map((p) => p.join(',')).join(' ')} />;
}

/**
 * 이 사진을 판정할 때 쓴 검사 영역의 경계. 찾은 영역의 표시(이어진 선)와 모양이 다르다: 검사 영역은 긴 점과 짧은 점을
 * 번갈아 쓴 가는 선, 제외 영역은 점선이다. 선 굵기는 배율과 무관하고 사진의 안쪽을 칠하지 않는다.
 */
export function RegionOutline({
  region: shapes,
  size,
}: {
  region: Region;
  size: { width: number; height: number };
}) {
  return (
    <svg
      className="zs-region"
      viewBox={`0 0 ${size.width} ${size.height}`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {(['include', 'exclude'] as const).flatMap((kind) =>
        shapes[kind].map((shape, i) => (
          <g key={`${kind}${i}`} data-region={kind}>
            <g className="halo">
              <Line shape={shape} size={size} />
            </g>
            <g className="line">
              <Line shape={shape} size={size} />
            </g>
          </g>
        )),
      )}
    </svg>
  );
}

/** 옆 칸의 범례 한 줄: 선의 모양과 이름, 끄고 켜기 */
export function RegionLegend({
  region: shapes,
  on,
  onChange,
}: {
  region: Region;
  on: boolean;
  onChange: (on: boolean) => void;
}) {
  const M = region.inspection.outline;
  return (
    <label className="check small region-legend">
      <input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} />
      <svg className="zs-region" viewBox="0 0 28 10" aria-hidden="true">
        <g data-region={shapes.include.length ? 'include' : 'exclude'}>
          <path className="halo" d="M0 5H28" />
          <path className="line" d="M0 5H28" />
        </g>
      </svg>
      {shapes.include.length ? (shapes.exclude.length ? M.both : M.include) : M.exclude}
    </label>
  );
}
