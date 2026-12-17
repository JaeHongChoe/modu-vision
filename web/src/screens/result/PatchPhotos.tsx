import { useMemo, useState } from 'react';
import type { PatchResultPhoto, Photo } from '../../api';
import { Button } from '../../components/Button';
import { CandidateRects, candidateDescription } from '../../components/PatchEvidence';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { VerdictBadge } from '../../components/VerdictBadge';
import { patchScore, patchThreshold } from '../../domain/patchScore';
import { lightbox, patch as M, verdictWord } from '../../messages';

const tones = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;
type Item = PatchResultPhoto & { evidence: Photo };

export function PatchThumbnail({ row, open }: { row: PatchResultPhoto; open: () => void }) {
  const [failed, setFailed] = useState(false);
  const image =
    row.thumbnailUrl && !failed ? (
      <img
        className="run-thumb"
        src={row.thumbnailUrl}
        alt=""
        loading="lazy"
        width={64}
        height={64}
        onError={() => setFailed(true)}
      />
    ) : (
      <span className="run-thumb run-thumb-empty small">{row.evidence ? M.zoom : M.scoreNone}</span>
    );
  return row.evidence ? (
    <button
      className="patch-open"
      type="button"
      aria-label={lightbox.zoom(row.name)}
      onClick={open}
    >
      {image}
    </button>
  ) : (
    <span title={M.evidenceMissing}>{image}</span>
  );
}

/** 저장된 위치 후보를 당시 원본의 픽셀 좌표로만 그린다. 점수 분포는 원본보다 작을 수 있다. */
export function PatchPhotos({
  items,
  initial,
  onClose,
  threshold,
}: {
  items: Item[];
  initial: number;
  onClose: () => void;
  threshold: number;
}) {
  const photos = useMemo(() => items.map((row) => row.evidence), [items]);
  const [index, setIndex] = useState(initial);
  const [candidate, select] = useState(0);
  const [boxes, setBoxes] = useState(true);
  const [heat, setHeat] = useState(false);
  const [imageState, setImageState] = useState<'loading' | 'failed' | 'ready'>('loading');
  const [attempt, retry] = useState(0);
  const row = items[index];
  if (!row) return null;
  const dims = row.evidence.original;
  const marked = row.candidates?.[candidate];
  const distribution = heat && row.heatmapUrl;
  const previewOnly = !!row.evidence.preview && dims?.url === row.evidence.preview;
  const truth = row.truth ?? (row.defective ? M.truthDefect : M.truthGood);
  return (
    <PhotoLightbox
      photos={photos}
      index={index}
      onIndex={(i) => {
        setIndex(i);
        select(0);
        setImageState('loading');
      }}
      onClose={onClose}
      returnTo="opener"
      caption={() => (
        <span className="row small">
          <span>{M.truth(truth)}</span>
          <VerdictBadge tone={tones[row.verdict]}>{verdictWord[row.verdict]}</VerdictBadge>
        </span>
      )}
      image={() =>
        dims && (
          <svg
            width="100%"
            height="100%"
            viewBox={`0 0 ${dims.width} ${dims.height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
            data-testid="patch-evidence"
          >
            {distribution && imageState !== 'failed' && (
              <image
                key={attempt}
                href={distribution}
                width={dims.width}
                height={dims.height}
                preserveAspectRatio="none"
                onLoad={() => setImageState('ready')}
                onError={() => setImageState('failed')}
              />
            )}
            {boxes && row.candidates && (
              <CandidateRects candidates={row.candidates} selected={candidate} />
            )}
          </svg>
        )
      }
      controls={(_, ready) => (
        <div className="stack small patch-controls">
          <div className="row">
            <b>
              {row.score == null
                ? M.noScore
                : M.scoreLine(patchScore(row.score, threshold), patchThreshold(threshold))}
            </b>
            <label className="check small">
              <input
                type="checkbox"
                disabled={!ready || !row.heatmapUrl}
                checked={Boolean(distribution)}
                onChange={(e) => {
                  setHeat(e.target.checked);
                  setImageState('loading');
                }}
              />
              {M.heatToggle}
            </label>
            <label className="check small">
              <input
                type="checkbox"
                disabled={!ready || !marked}
                checked={boxes && !!marked}
                onChange={(e) => setBoxes(e.target.checked)}
              />
              {M.boxToggle}
            </label>
            {!row.heatmapUrl && <span className="muted">{M.heatUnavailable}</span>}
          </div>
          {ready &&
            distribution &&
            (imageState === 'failed' ? (
              <div className="row" role="alert">
                {M.heatFailed}
                <Button
                  size="sm"
                  onClick={() => {
                    retry((n) => n + 1);
                    setImageState('loading');
                  }}
                >
                  {M.heatRetry}
                </Button>
              </div>
            ) : (
              <p className="muted" role="status">
                {imageState === 'loading'
                  ? M.heatLoading
                  : previewOnly
                    ? M.heatPreview
                    : M.heatHint}
              </p>
            ))}
          <div className="row">
            {row.candidates && marked ? (
              <>
                <b>{M.candidateCount(row.candidates.length)}</b>
                {row.candidates.length > 1 && (
                  <>
                    <Button
                      size="sm"
                      disabled={candidate === 0}
                      onClick={() => select(candidate - 1)}
                    >
                      {M.previousCandidate}
                    </Button>
                    <Button
                      size="sm"
                      disabled={candidate >= row.candidates.length - 1}
                      onClick={() => select(candidate + 1)}
                    >
                      {M.nextCandidate}
                    </Button>
                  </>
                )}
                <span role="status">{candidateDescription(marked, candidate, threshold)}</span>
              </>
            ) : row.candidates ? (
              M.candidateNone
            ) : (
              M.candidatesUnknown
            )}
          </div>
          {marked && <p className="muted">{M.peakHint}</p>}
        </div>
      )}
    />
  );
}
