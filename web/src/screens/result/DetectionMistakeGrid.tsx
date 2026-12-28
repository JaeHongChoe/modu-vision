import { useNamedModel } from './useResultModel';
import { useMemo, useState } from 'react';
import type { Mark, Photo, Results } from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { PhotoMarks, PhotoView } from '../../components/PhotoView';
import { Segmented } from '../../components/Segmented';
import { PhotoLabelRequest, PhotoRequestState, useLabelRequests } from '../access/LabelRequest';
import { photoRenditions } from '../../domain/photoRenditions';
import {
  filterMistakes,
  mistakeClasses,
  pageOf,
  type MistakeKind,
} from '../../domain/detectionMistakes';
import { common, detection as D } from '../../messages';
import { mistake as MK } from '../../messages.review';
import { rotated as RM } from '../../messages.rotated';
import { result2 as R2 } from '../../messages.result2';

type Mistake = NonNullable<Results['detection']>['mistakes'][number];

/** 한 쪽에 보이는 사진 수 (1366 폭 4열 × 4줄, 1920 폭 6열 × 4줄 안팎) */
export const MISTAKE_PAGE = 24;

const legend = [
  { tone: 'accent', label: D.legendTruth },
  { tone: 'warn', label: D.legendMissed },
  { tone: 'bad', label: D.legendFalse },
] as const;

const M = R2.mistakes;

/**
 * 검출 결과의 놓치거나 잘못 검출한 사진: 썸네일 격자와 쪽 나눔.
 * 사진을 누르면 공통 크게 보기(이전·다음, 확대)로 열고, 정답 박스·놓친 박스·잘못 그린 박스(모델의 근거)를 덧그린다.
 * 오류 종류와 불량 종류로 거를 수 있다. 거른 목록이 크게 보기의 넘김 순서다.
 */
export function DetectionMistakeGrid({
  projectId,
  mistakes,
  currentLabels = false,
  oriented = false,
  partial = false,
}: {
  projectId: string;
  mistakes: readonly Mistake[];
  currentLabels?: boolean;
  oriented?: boolean;
  /** 저장된 평가의 일부를 읽을 수 없다: 목록이 완전하지 않다고 표시한다 */
  partial?: boolean;
}) {
  const [visible, setVisible] = useState({ accent: !currentLabels, warn: true, bad: true });
  const [kind, setKind] = useState<MistakeKind>('all');
  const [cls, setCls] = useState<string>('');
  const [page, setPage] = useState(0);
  const [zoom, setZoom] = useState<number | null>(null);
  const pinned = useNamedModel();
  const { latest } = useLabelRequests(projectId);
  const classes = useMemo(() => mistakeClasses(mistakes), [mistakes]);
  const list = useMemo(() => filterMistakes(mistakes, kind, cls || null), [mistakes, kind, cls]);
  const view = pageOf(list.length, page, MISTAKE_PAGE);
  const shown = list.slice(view.start, view.end);
  const marksOf = (m: Mistake): Mark[] => m.marks.filter((x) => visible[x.tone]);
  const missedCount = mistakes.filter((m) => m.missed > 0).length;
  const falseOnly = mistakes.length - missedCount;
  const controls = (
    <ul className="detection-legend">
      {legend.map(({ tone, label }) => (
        <li key={tone}>
          <label>
            <input
              type="checkbox"
              checked={visible[tone]}
              onChange={(e) => setVisible({ ...visible, [tone]: e.target.checked })}
            />
            <span className="legend-line" aria-hidden="true" />
            {currentLabels && tone === 'accent' ? M.currentTruth : label}
          </label>
        </li>
      ))}
    </ul>
  );
  const choose = (f: () => void) => {
    f();
    setPage(0);
  };

  return (
    <Card pad className="dm" data-testid="detection-mistakes">
      <h2>
        {M.title}{' '}
        {!(partial && !mistakes.length) && (
          <span className="count">{common.photoCount(mistakes.length)}</span>
        )}
      </h2>
      {partial && <p className="small warn-text">{M.partial(mistakes.length)}</p>}
      {mistakes.length === 0 ? null : (
        <>
          <p className="small muted">{M.boxNote}</p>
          {currentLabels && <p className="small warn">{M.legacy}</p>}
          <div className="dm-tools">
            <Segmented
              label={M.filterKind}
              value={kind}
              onChange={(v) => choose(() => setKind(v))}
              options={[
                { value: 'all', label: `${M.kindAll} ${mistakes.length}` },
                { value: 'missed', label: `${M.kindMissed} ${missedCount}` },
                { value: 'false', label: `${M.kindFalse} ${falseOnly}` },
              ]}
            />
            {classes.length > 0 && (
              <label className="dm-class">
                <span className="small">{M.filterClass}</span>
                <select
                  className="input"
                  value={cls}
                  onChange={(e) => choose(() => setCls(e.target.value))}
                >
                  <option value="">{M.classAll}</option>
                  {classes.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {controls}
          </div>
          {oriented && <p className="small muted">{RM.overlayLegend}</p>}
          {list.length > 0 && (
            <p className="small muted">{list.length > 1 ? M.howTo : M.howToSingle}</p>
          )}
          {list.length === 0 ? (
            <p className="muted" role="status">
              {M.noFilterMatch}
            </p>
          ) : (
            <ul className="dm-grid" aria-label={M.title}>
              {shown.map((m, i) => (
                <li key={m.photo.id}>
                  <button
                    type="button"
                    className="dm-tile"
                    aria-label={`${M.open(m.photo.file)} · ${M.counts(m.missed, m.false)}`}
                    data-photo={m.photo.id}
                    onClick={() => setZoom(view.start + i)}
                  >
                    <Thumb photo={m.photo} marks={marksOf(m)} />
                    <span className="dm-name">{m.photo.file}</span>
                    {m.truthUnavailable && <span className="small">{M.missingTruth}</span>}
                    <PhotoRequestState request={latest.get(m.photo.id)} />
                    <span className={m.missed > 0 ? 'dm-counts is-missed' : 'dm-counts'}>
                      {M.counts(m.missed, m.false)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {view.pages > 1 && (
            <nav className="dm-pager" aria-label={M.title}>
              <Button size="sm" disabled={view.page === 0} onClick={() => setPage(view.page - 1)}>
                {M.prev}
              </Button>
              <span className="small" aria-live="polite">
                {M.page(view.page + 1, view.pages)} ·{' '}
                {M.shown(view.start + 1, view.end, list.length)}
              </span>
              <Button
                size="sm"
                disabled={view.page >= view.pages - 1}
                onClick={() => setPage(view.page + 1)}
              >
                {M.next}
              </Button>
            </nav>
          )}
        </>
      )}
      {zoom !== null && list[zoom] && (
        <PhotoLightbox
          photos={list.map((m) => m.photo)}
          index={zoom}
          onIndex={(i) => {
            setZoom(i);
            // 넘긴 사진이 다른 쪽이면 격자도 그 쪽으로 옮긴다 (닫았을 때 같은 사진이 보인다)
            setPage(Math.floor(i / MISTAKE_PAGE));
          }}
          onClose={() => setZoom(null)}
          controls={(p) => (
            <>
              {!pinned && <PhotoLabelRequest projectId={projectId} photoId={p.id} />}
              {controls}
              {currentLabels && <p className="small">{M.legacy}</p>}
            </>
          )}
          marksOf={(p) => {
            const m = list.find((x) => x.photo === p);
            return m ? marksOf(m) : [];
          }}
          caption={(p) => {
            const m = list.find((x) => x.photo === p);
            if (!m) return null;
            const why = m.false > 0 ? MK.detection.nextFalse : MK.detection.nextMissed;
            return (
              <span className="vs">
                {m.truthUnavailable && <strong>{M.missingTruth}</strong>}
                {M.caption(m.missed, m.false, (m.classes ?? []).join(', '))} · {why}
              </span>
            );
          }}
        />
      )}
    </Card>
  );
}

/** 사진 전체(잘라 내지 않음)와 박스. 원본 크기를 알면 그 비율로 칸 안에 맞춘다 */
function Thumb({ photo, marks }: { photo: Photo; marks: Mark[] }) {
  const o = photo.original;
  if (!o) {
    return photo.url ? (
      <span className="dm-frame">
        <PhotoView photo={photo} marks={marks} />
      </span>
    ) : (
      <span className="dm-frame dm-missing">{D.unavailablePhoto}</span>
    );
  }
  const wide = o.width >= o.height;
  return (
    <span className="dm-frame">
      <span
        className="photo-original dm-photo"
        style={{
          aspectRatio: `${o.width} / ${o.height}`,
          width: wide ? '100%' : 'auto',
          height: wide ? 'auto' : '100%',
        }}
      >
        <img
          src={photo.url || photoRenditions(photo).base}
          alt=""
          loading="lazy"
          draggable={false}
        />
        <PhotoMarks marks={marks.map((m) => ({ ...m, label: undefined }))} />
      </span>
    </span>
  );
}
