import { useState } from 'react';
import { patchScore, patchThreshold } from '../domain/patchScore';
import type { PatchCandidate } from '../api/inspection';
import { Pill } from './Tag';
import { Button } from './Button';
import { patch as M } from '../messages';

export function CandidateRects({
  candidates,
  selected,
}: {
  candidates: readonly PatchCandidate[];
  selected?: number;
}) {
  return (
    <>
      {candidates.map((c, i) => (
        <rect
          key={`${c.x}:${c.y}:${i}`}
          x={c.x}
          y={c.y}
          width={c.width}
          height={c.height}
          fill="none"
          stroke={i === selected ? 'var(--mark-amber)' : 'var(--mark-red)'}
          strokeWidth={i === selected ? 4 : 3}
          strokeDasharray={selected != null && i !== selected ? '5 3' : undefined}
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </>
  );
}
export function candidateDescription(c: PatchCandidate, i: number, threshold?: number | null) {
  return M.candidateLine(
    i + 1,
    Math.round(c.x),
    Math.round(c.y),
    Math.round(c.width),
    Math.round(c.height),
    patchScore(c.peakScore, threshold),
  );
}

interface Props {
  /** 원본 사진 (사용자가 올린 사진 그대로) */
  src: string;
  alt: string;
  /** 원본 사진의 크기. 후보 좌표의 기준이다. 없으면 사진을 읽은 크기를 쓴다. */
  width?: number | null;
  height?: number | null;
  candidates: readonly PatchCandidate[];
  /** 점수 분포를 사진 위에 색칠한 JPEG. 없으면 후보 상자만 보인다. */
  heatmapOverlay?: string | null;
  score?: number | null;
  threshold?: number | null;
  /** 실험용 안내를 이 안에서도 말한다 (같은 화면에 이미 있으면 끈다) */
  showNote?: boolean;
}

/**
 * 실험용 패치 모델의 위치 후보와 점수 분포. 두 표시는 각각 끌 수 있고, 모두 끄면 원본 사진 그대로 보인다.
 * 후보는 검사할 위치를 좁혀 줄 뿐 결함의 위치를 확정하지 않는다.
 */
export function PatchEvidence({
  src,
  alt,
  width,
  height,
  candidates,
  heatmapOverlay,
  score,
  threshold,
  showNote = true,
}: Props) {
  const [heat, setHeat] = useState(true);
  const [limit, setLimit] = useState(12);
  const [boxes, setBoxes] = useState(true);
  const [natural, setNatural] = useState<{ width: number; height: number } | null>(null);
  const dims = width && height ? { width, height } : natural;
  const showHeat = heat && Boolean(heatmapOverlay);
  return (
    <div className="patch-evidence stack">
      {showNote && (
        <p className="small">
          <Pill tone="warn">{M.tag}</Pill> {M.purpose} {M.note} {M.noPassNote}
        </p>
      )}
      <div className="mask-flow">
        <div
          className="mask-compare"
          style={{ ['--ratio' as string]: String(dims ? dims.width / dims.height : 1.5) }}
        >
          <img
            src={showHeat ? (heatmapOverlay as string) : src}
            alt={alt}
            draggable={false}
            onLoad={(e) => {
              if (!showHeat)
                setNatural({
                  width: e.currentTarget.naturalWidth,
                  height: e.currentTarget.naturalHeight,
                });
            }}
          />
          {boxes && dims && candidates.length > 0 && (
            <svg
              viewBox={`0 0 ${dims.width} ${dims.height}`}
              preserveAspectRatio="none"
              aria-hidden="true"
              data-testid="patch-candidates"
            >
              <CandidateRects candidates={candidates} />
            </svg>
          )}
        </div>
      </div>
      <div className="row heatmap-controls">
        <label className="check small">
          <input
            type="checkbox"
            checked={showHeat}
            disabled={!heatmapOverlay}
            onChange={(e) => setHeat(e.target.checked)}
          />
          {M.heatToggle}
        </label>
        <label className="check small">
          <input
            type="checkbox"
            checked={boxes && candidates.length > 0}
            disabled={!candidates.length}
            onChange={(e) => setBoxes(e.target.checked)}
          />
          {M.boxToggle}
        </label>
        <a className="small" href={src} target="_blank" rel="noreferrer">
          {M.openOriginal}
        </a>
      </div>
      <p className="small muted">{M.originalHint}</p>
      {!heatmapOverlay && <p className="small muted">{M.noHeatmap}</p>}
      {score !== undefined && score !== null && (
        <p className="small">
          {M.scoreLine(
            patchScore(score, threshold),
            threshold != null ? patchThreshold(threshold) : null,
          )}
        </p>
      )}
      <h3>{M.evidenceTitle}</h3>
      {candidates.length === 0 ? (
        <p className="small muted">{M.candidateNone}</p>
      ) : (
        <>
          <p className="small">{M.candidateCount(candidates.length)}</p>
          <ol className="small keylist">
            {candidates.slice(0, limit).map((c, i) => (
              <li key={`${c.x}:${c.y}:${i}`}>{candidateDescription(c, i, threshold)}</li>
            ))}
          </ol>
          {candidates.length > limit && (
            <Button size="sm" onClick={() => setLimit((n) => n + 12)}>
              {M.moreCandidates(Math.min(12, candidates.length - limit))}
            </Button>
          )}
          <p className="small muted">{M.peakHint}</p>
        </>
      )}
      <p className="small muted">{M.candidateNote}</p>
    </div>
  );
}
