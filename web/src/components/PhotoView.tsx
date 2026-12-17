import type { Mark, Photo } from '../api/types';
import { photoWork as W } from '../messages.photowork';

// 사진 위에서 잘 보이도록 테마와 무관한 고정 색을 쓴다.
const STROKE = { bad: '#E5484D', warn: '#F5A524', accent: '#3B82F6' } as const;

/** 사진 위에 덧그리는 표시 (좌표는 사진 크기에 대한 0~100). */
function MarkOverlay({ marks }: { marks: Mark[] }) {
  if (!marks.length) return null;
  return (
    <svg
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
      aria-hidden="true"
      style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
    >
      <defs>
        {/* 회전 박스의 머리 방향 화살표 머리 */}
        <marker
          id="mv-head"
          viewBox="0 0 10 10"
          refX="8"
          refY="5"
          markerWidth="4.5"
          markerHeight="4.5"
          orient="auto"
        >
          <path d="M0 0 L10 5 L0 10 z" fill="context-stroke" />
        </marker>
      </defs>
      {marks.map((m, i) => {
        const common = {
          fill: 'none',
          strokeWidth: m.tone === 'accent' ? 2 : 2.2,
          strokeDasharray: m.pattern === 'dotted' ? '1 4' : m.dashed ? '7 4' : undefined,
          vectorEffect: 'non-scaling-stroke' as const,
        };
        const shape =
          m.shape === 'polygon' && m.points ? (
            <>
              <polygon
                points={m.points.map((p) => `${p.x},${p.y}`).join(' ')}
                stroke={STROKE[m.tone]}
                {...common}
              />
              {m.head && (
                <line
                  x1={m.head.from.x}
                  y1={m.head.from.y}
                  x2={m.head.to.x}
                  y2={m.head.to.y}
                  stroke={STROKE[m.tone]}
                  strokeWidth={2.4}
                  strokeLinecap="round"
                  markerEnd="url(#mv-head)"
                  vectorEffect="non-scaling-stroke"
                />
              )}
            </>
          ) : m.shape === 'ellipse' ? (
            <ellipse
              cx={m.x + m.w / 2}
              cy={m.y + m.h / 2}
              rx={m.w / 2}
              ry={m.h / 2}
              stroke={STROKE[m.tone]}
              {...common}
            />
          ) : (
            <>
              <rect x={m.x} y={m.y} width={m.w} height={m.h} stroke={STROKE[m.tone]} {...common} />
              {m.tone === 'accent' && (
                <rect
                  x={m.x}
                  y={m.y}
                  width={m.w}
                  height={m.h}
                  stroke="#fff"
                  fill="none"
                  strokeWidth={0.6}
                  vectorEffect="non-scaling-stroke"
                />
              )}
            </>
          );
        return (
          <g key={i}>
            {shape}
            {m.label && (
              <>
                <rect
                  x={m.x}
                  y={m.y - 7}
                  width={m.label.length * 6 + 4}
                  height={7}
                  fill="#3B82F6"
                />
                <text x={m.x + 2} y={m.y - 1.5} fontSize={5.2} fontWeight={600} fill="#fff">
                  {m.label}
                </text>
              </>
            )}
          </g>
        );
      })}
    </svg>
  );
}

/** 표시 이름표: 사진 위 글자 (SVG 글자는 비율이 늘어나므로 HTML로 얹는다) */
function MarkCaptions({ marks }: { marks: Mark[] }) {
  return (
    <>
      {marks.map(
        (m, i) =>
          m.label && (
            <span
              key={i}
              className={`photo-box-caption caption-${m.tone}`}
              style={{ left: `${Math.min(m.x, 65)}%`, top: `${Math.min(m.y, 86)}%` }}
            >
              {m.label}
            </span>
          ),
      )}
    </>
  );
}

/** 표시만 그린다 (사진은 뷰어가 그린다). 부모를 꽉 채우므로 확대해도 사진과 맞는다. */
export function PhotoMarks({ marks }: { marks: Mark[] }) {
  return (
    <div className="photo-marks">
      <MarkOverlay marks={marks.map((m) => ({ ...m, label: undefined }))} />
      <MarkCaptions marks={marks} />
    </div>
  );
}

/** 사진 한 장. 표시(marks)를 주면 위에 덧그린다. 정사각형 칸 안에 가득 채운다. */
export function PhotoView({
  photo,
  marks = [],
  label,
  fullImage = false,
  lazy = false,
}: {
  photo: Photo;
  marks?: Mark[];
  label?: string;
  fullImage?: boolean;
  lazy?: boolean;
}) {
  if (photo.inputIssue) return <p className="small">{W.format.reason[photo.inputIssue]}</p>;
  if (fullImage && photo.original) {
    const { url, width, height } = photo.original;
    return (
      <div className="photo-original" style={{ aspectRatio: width / height }}>
        <img
          src={url}
          alt={label ?? photo.file}
          draggable={false}
          loading={lazy ? 'lazy' : undefined}
        />
        <MarkOverlay marks={marks.map((m) => ({ ...m, label: undefined }))} />
        <MarkCaptions marks={marks} />
      </div>
    );
  }
  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      <img
        src={photo.url}
        alt={label ?? ''}
        draggable={false}
        style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
      />
      <MarkOverlay marks={marks} />
    </div>
  );
}
