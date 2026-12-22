import { useImperativeHandle, useMemo, useRef, useState, type Ref } from 'react';
import type { ComparedCall, ComparedPhoto } from '../../api/training';
import type { Photo } from '../../api/types';
import { Button } from '../../components/Button';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { Pill } from '../../components/Tag';
import { VerdictBadge } from '../../components/VerdictBadge';
import {
  callEvidence,
  callLabel,
  callProblem,
  markScore,
  pairMarks,
  pairRows,
  patchRule,
} from '../../domain/comparePhotos';
import { comparePhotos as M } from '../../messages.compare';

const PAGE = 40;

export interface ComparedModelOption {
  id: string;
  name: string;
  calls: readonly ComparedCall[] | null | undefined;
}

const truthWord = (p: ComparedPhoto) =>
  p.defective === null
    ? p.truth.join(', ') || M.truthUnknown
    : p.defective
      ? M.truthDefect
      : M.truthGood;

const tone = (v: ComparedCall['modelVerdict']): 'ok' | 'bad' | 'recheck' =>
  v === 'OK' ? 'ok' : v === 'NG' ? 'bad' : 'recheck';

/**
 * 모델 나란히 보기의 사진별 비교. 같은 사진에 대한 두 모델의 판정·점수·근거(박스·영역 수)를 한 줄에 놓고,
 * 판정이 다른 사진만 걸러 본다. 사진을 누르면 공통 뷰어로 크게 보고 두 모델의 박스를 겹쳐 그린다.
 */
export function ComparisonPhotos({
  inspect,
  photos,
  models,
  sorting,
  anomaly,
  truthSource,
}: {
  inspect: Ref<(modelId: string) => void>;
  sorting: boolean;
  anomaly: boolean;
  truthSource?: string;
  photos: readonly ComparedPhoto[];
  models: readonly ComparedModelOption[];
}) {
  const withCalls = models.filter((m) => m.calls && m.calls.length > 0);
  const [aId, setA] = useState(withCalls[0]?.id ?? '');
  const [bId, setB] = useState(withCalls[1]?.id ?? '');
  const [only, setOnly] = useState(true);
  const [errorsOnly, setErrorsOnly] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState<number | null>(null);
  const [boxes, setBoxes] = useState('both');
  const openPhoto = (index: number | null) => {
    setBoxes('both');
    setOpen(index);
  };
  const a = withCalls.find((m) => m.id === aId) ?? withCalls[0];
  const b = withCalls.find((m) => m.id === bId) ?? withCalls[1];
  const all = useMemo(() => pairRows(photos, a?.calls, b?.calls), [photos, a, b]);
  const differing = all.filter((r) => r.differs).length;
  // 같은 오분류를 한 두 모델은 판정 차이가 없을 수 있습니다. 두 필터는 따로 적용합니다.
  const errors = all.filter((r) => r.a?.misclassifiedDefect);
  const rows = errorsOnly ? errors : only ? all.filter((r) => r.differs) : all;
  useImperativeHandle(inspect, () => (id) => {
    setA(id);
    if (id === b?.id) setB(withCalls.find((m) => m.id !== id)?.id ?? '');
    setLimit(PAGE);
    setOnly(false);
    setErrorsOnly(true);
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView({ block: 'start' });
  });
  const shown = rows.slice(0, limit);
  const viewer: Photo[] = useMemo(
    () =>
      rows.map((r) => ({
        id: r.photo.id,
        file: r.photo.name,
        url: r.photo.thumbnailUrl ?? '',
        ...(r.photo.previewUrl ? { preview: r.photo.previewUrl } : {}),
      })),
    [rows],
  );

  if (withCalls.length < 2) {
    return (
      <section className="stack compare-photos" aria-label={M.title}>
        <h4>{M.title}</h4>
        <p className="small muted">{M.unavailable}</p>
      </section>
    );
  }

  const patchA = patchRule(M.pickA, a?.calls);
  const patchB = patchRule(M.pickB, b?.calls);
  const current = open === null ? null : rows[open];
  const aBoxes = current?.a?.boxes ?? [];
  const bBoxes = current?.b?.boxes ?? [];
  const allMarks = current ? pairMarks(current.photo, current.a, current.b) : [];
  const selectedMarks = allMarks.filter((_, i) => {
    const model = i < aBoxes.length ? 'A' : 'B';
    return boxes === 'both' || boxes === model || boxes === String(i);
  });
  // 여러 박스가 한 자리에 겹치면 글씨가 불량을 가린다. 개별 박스와 확신도는 선택 칸에 모두 남긴다.
  const visibleMarks =
    selectedMarks.length <= 1 ? selectedMarks : selectedMarks.map((m) => ({ ...m, label: '' }));
  const describe = (call: ComparedCall | null) => {
    const problem = current && !truthSource ? callProblem(current.photo, call, sorting) : null;
    return [callLabel(call), problem, callEvidence(call, anomaly)].filter(Boolean).join(' · ');
  };

  return (
    <section className="stack compare-photos" aria-label={M.title}>
      <h4 tabIndex={-1} ref={heading} className="compare-feedback">
        {M.title}
      </h4>
      <p className="small muted">
        {sorting ? (
          M.sortingLead
        ) : (
          <>
            {M.lead} {M.verdictNote}
          </>
        )}{' '}
        {anomaly && M.anomalyLead}
      </p>
      {(patchA || patchB) && (
        <p className="small muted">
          {M.patchLead} {patchA} {patchB}
        </p>
      )}
      {truthSource && <p className="small warn-text">{M.firstTruth(truthSource)}</p>}
      <div className="row compare-photos-tools">
        <label className="split-cell">
          <span className="small">{M.pickA}</span>
          <select
            className="select"
            aria-label={M.pickA}
            title={a?.name}
            value={a?.id}
            onChange={(e) => {
              setA(e.target.value);
              setErrorsOnly(false);
              setLimit(PAGE);
            }}
          >
            {withCalls.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
        <label className="split-cell">
          <span className="small">{M.pickB}</span>
          <select
            className="select"
            aria-label={M.pickB}
            title={b?.name}
            value={b?.id}
            onChange={(e) => {
              setB(e.target.value);
              setLimit(PAGE);
            }}
          >
            {withCalls.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
        <label className="check small">
          <input
            type="checkbox"
            checked={only}
            onChange={(e) => {
              setOnly(e.target.checked);
              setErrorsOnly(false);
              setLimit(PAGE);
            }}
          />
          {sorting ? M.disagreeSorting : M.disagreeOnly}
        </label>
        {errors.length > 0 && (
          <label className="check small">
            <input
              type="checkbox"
              checked={errorsOnly}
              onChange={(e) => {
                setErrorsOnly(e.target.checked);
                setOnly(false);
                setLimit(PAGE);
              }}
            />
            {M.errorsOnly(errors.length)}
          </label>
        )}
        <span className="small muted" role="status" data-testid="compare-photos-count">
          {sorting ? M.sortDiff(differing) : M.disagreements(differing)} ·{' '}
          {M.count(shown.length, all.length)}
        </span>
      </div>
      {a?.id === b?.id && <p className="small warn-text">{M.sameModel}</p>}
      {rows.length === 0 ? (
        <p className="small muted">{sorting ? M.noneSorting : M.none}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table compare-photos-table">
            <caption className="sr">{M.title}</caption>
            <thead>
              <tr>
                <th scope="col">{M.colPhoto}</th>
                <th scope="col">{M.colTruth}</th>
                <th scope="col">
                  {M.pickA} · {a?.name}
                </th>
                <th scope="col">
                  {M.pickB} · {b?.name}
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r, i) => (
                <tr key={r.photo.id} className={r.differs ? 'differs' : undefined}>
                  <th scope="row">
                    <button
                      type="button"
                      className="compare-thumb"
                      aria-label={M.open(r.photo.name)}
                      onClick={() => openPhoto(i)}
                    >
                      {r.photo.thumbnailUrl ? (
                        <img src={r.photo.thumbnailUrl} alt="" loading="lazy" />
                      ) : null}
                      <span className="small">{r.photo.name}</span>
                    </button>
                  </th>
                  <td className="truth">
                    {truthWord(r.photo)}
                    {!anomaly &&
                      !sorting &&
                      r.photo.truth.some((t) => t !== truthWord(r.photo)) && (
                        <>
                          <br />
                          <span className="small muted">{r.photo.truth.join(', ')}</span>
                        </>
                      )}
                  </td>
                  <CallCell
                    photo={r.photo}
                    call={r.a}
                    anomaly={anomaly}
                    sorting={sorting}
                    sameTruth={!truthSource}
                  />
                  <CallCell
                    photo={r.photo}
                    call={r.b}
                    anomaly={anomaly}
                    sorting={sorting}
                    sameTruth={!truthSource}
                  />
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > limit && (
        <div>
          <Button size="sm" onClick={() => setLimit(limit + PAGE)}>
            {M.more(Math.min(PAGE, rows.length - limit))}
          </Button>
        </div>
      )}
      {current && open !== null && (
        <PhotoLightbox
          photos={viewer}
          index={open}
          onIndex={openPhoto}
          onClose={() => openPhoto(null)}
          marksOf={() => visibleMarks}
          caption={() => (
            <span className="small">
              {truthSource && `${truthSource} `}
              {M.colTruth} {truthWord(current.photo)} ·{' '}
              {M.caption(describe(current.a), describe(current.b))}
            </span>
          )}
          controls={() =>
            allMarks.length > 0 ? (
              <div className="row compare-mark-tools">
                <label className="row small">
                  {M.boxPick}
                  <select
                    className="select"
                    aria-label={M.boxPick}
                    value={boxes}
                    onChange={(e) => setBoxes(e.target.value)}
                  >
                    <option value="both">{M.boxPickAll}</option>
                    <option value="none">{M.original}</option>
                    {aBoxes.length > 0 && (
                      <option value="A">{M.boxModel('A', aBoxes.length)}</option>
                    )}
                    {bBoxes.length > 0 && (
                      <option value="B">{M.boxModel('B', bBoxes.length)}</option>
                    )}
                    {[...aBoxes, ...bBoxes].map((box, i) => {
                      const first = i < aBoxes.length;
                      const call = first ? current.a : current.b;
                      const score = box.confidence == null ? null : markScore(call, box.confidence);
                      const detail =
                        call?.patchScore != null && score
                          ? M.patchPeak(score)
                          : [box.cls, score].filter(Boolean).join(' · ');
                      return (
                        <option key={i} value={i}>
                          {M.boxItem(
                            first ? 'A' : 'B',
                            (first ? i : i - aBoxes.length) + 1,
                            detail,
                          )}
                        </option>
                      );
                    })}
                  </select>
                </label>
                <span className="small muted">{M.boxLegend}</span>
              </div>
            ) : aBoxes.length + bBoxes.length > 0 ? (
              <span className="small warn-text">{M.boxUnavailable}</span>
            ) : null
          }
        />
      )}
    </section>
  );
}

function CallCell({
  photo,
  call,
  anomaly,
  sorting,
  sameTruth,
}: {
  photo: ComparedPhoto;
  call: ComparedCall | null;
  anomaly: boolean;
  sorting: boolean;
  sameTruth: boolean;
}) {
  const problem = sameTruth ? callProblem(photo, call, sorting) : null;
  const evidence = callEvidence(call, anomaly);
  const text = callLabel(call);
  return (
    <td>
      {sorting && call?.prediction ? (
        <strong>{text}</strong>
      ) : call?.modelVerdict ? (
        <VerdictBadge tone={tone(call.verdict ?? call.modelVerdict)}>{text}</VerdictBadge>
      ) : (
        <span className="muted">{text}</span>
      )}
      {problem && (
        <>
          {' '}
          <Pill tone={call?.missed || problem === M.miss ? 'bad' : 'warn'}>{problem}</Pill>
        </>
      )}
      {evidence && <span className="small muted evidence">{evidence}</span>}
    </td>
  );
}
