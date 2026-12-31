import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ZoomStage } from '../../components/ZoomStage';
import { useStagePhoto } from '../../components/useStagePhoto';
import { pixelsFor } from '../../domain/pixels';
import type { Renditions } from '../../domain/photoRenditions';
import { useFitHeight } from '../data/useFitHeight';
import { useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation, useQuery } from '../../api/cacheWrite';
import { useApi, useProject } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import type { LabelAgreementView, LabelCheckPhoto, LabelCheckView } from '../../api/labelQuality';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { PageHeading } from '../../components/PageHeading';
import { Pill } from '../../components/Tag';
import { LoadingBlock } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import { formatDateTime } from '../../domain/format';
import {
  reviewDifference,
  rowBelow,
  scoreText,
  wholeImageLabel,
  type PlainBox,
} from '../../domain/labelAgreement';
import { common } from '../../messages';
import { check as M, result as R } from '../../messages.labelQuality';
import { compare as C, imported as IM, reduced, unfinished } from '../../messages.secondlabel';
import { usePageTitle } from '../../usePageTitle';
import { usePersonName } from '../TeamSession';
import { className, DefectBookPanel } from './DefectBook';
import { LabelCanvas, useMaskOutline, type Marks } from './LabelCanvas';
import { useSecondPress, useSeenAtFullSize } from './useSeenAtFullSize';

export const checkKey = (projectId: string, item: string) =>
  ['label-check', projectId, item] as const;

/** 맡은 두 번째 확인 항목의 독립 표시 상태 (화면과 맡은 항목 막대가 같이 쓴다) */
export function useLabelCheck(projectId: string, item: QueueItem | undefined) {
  const api = useApi().labelQuality;
  const id = item?.id ?? '';
  return useQuery({
    queryKey: checkKey(projectId, id),
    queryFn: () => api!.check(projectId, id),
    enabled: Boolean(api && item && item.kind === 'second' && item.source === 'photo'),
    retry: false,
  });
}

const isTyping = (t: EventTarget | null) =>
  t instanceof HTMLElement &&
  (t.tagName === 'TEXTAREA' ||
    t.tagName === 'SELECT' ||
    (t instanceof HTMLInputElement && !['checkbox', 'radio', 'button'].includes(t.type)));

type Ready = { onLabelReady: (key: string | null) => void };

/** 바탕은 이름표 화면처럼 긴 변 2048 px 사진이고, 확대하면 원본 해상도를 겹친다 (domain/photoRenditions.ts와 같은 크기) */
const PREVIEW = 2048;
export function checkRenditions(photo: LabelCheckPhoto): Renditions {
  const { previewUrl, originalUrl, width, height } = photo;
  if (Math.max(width ?? 0, height ?? 0) > PREVIEW && /\/photos\/[^/?#]+\/preview$/.test(previewUrl))
    return {
      base: previewUrl,
      baseLongSide: PREVIEW,
      detail: previewUrl.replace(/\/preview$/, '/full.jpg'),
    };
  return { base: originalUrl ?? previewUrl };
}

/** 두 사람 확인 (이름표): 먼저 표시를 가린 채 직접 표시하고 제출하면 종류별 일치 점수를 보인다. */
export function SecondLabel({
  projectId,
  item,
  onLabelReady,
}: Ready & { projectId: string; item: QueueItem }) {
  const q = useLabelCheck(projectId, item);
  usePageTitle(M.eyebrow);
  if (q.error)
    return (
      <section className="screen">
        <Card pad className="notice" role="alert">
          <h2 className="h3">{M.loadFailed}</h2>
          <p>
            {(q.error as { code?: string }).code === 'claim_required'
              ? M.claimLost
              : q.error.message}
          </p>
          <div className="acts">
            <Button disabled={q.isFetching} onClick={() => void q.refetch()}>
              {common.retry}
            </Button>
            <Link className="btn" to="/">
              {common.home}
            </Link>
          </div>
        </Card>
      </section>
    );
  if (!q.data) return <LoadingBlock />;
  return (
    <Checker key={q.data.item} projectId={projectId} view={q.data} onLabelReady={onLabelReady} />
  );
}

function Checker({
  projectId,
  view,
  onLabelReady,
}: Ready & { projectId: string; view: LabelCheckView }) {
  const api = useApi().labelQuality!;
  const cache = useQueryClient();
  const person = usePersonName();
  const labelMode = wholeImageLabel(view.task);
  const mode = labelMode ? 'view' : view.task === 'segmentation' ? 'region' : 'box';
  const [marks, setMarks] = useState<Marks>({ boxes: [], regions: [] });
  const [label, setLabel] = useState<string>('');
  const [active, setActive] = useState(view.classes[0] ?? '');
  const [selected, setSelected] = useState<number | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [showFirst, setShowFirst] = useState(true);
  const [showSecond, setShowSecond] = useState(true);
  const [outlines, setOutlines] = useState(true);
  const [fill, setFill] = useState(false);
  const [gesture, setGesture] = useState(0);
  // 닫지 않은 영역의 점 수와, 그 영역을 둔 채 제출하려 했는지
  const [corners, setCorners] = useState(0);
  const [unclosed, setUnclosed] = useState(false);
  const [tooSmall, setTooSmall] = useState(false);
  const legend = useId();
  const submit = useMutation({
    mutationFn: () =>
      api.submit(projectId, {
        item: view.item,
        ...(labelMode ? { label } : {}),
        boxes: mode === 'box' ? marks.boxes : [],
        regions: mode === 'region' ? marks.regions : [],
      }),
    onSuccess: (next) => storeWrite(cache, checkKey(projectId, view.item), next),
  });
  const result = view.result ?? null;
  const width = view.photo.width ?? 1000;
  const height = view.photo.height ?? 750;
  const name = (cls: string) => className(view.task, cls);
  const count = mode === 'box' ? marks.boxes.length : marks.regions.length;

  const { key } = useLocation();
  const { originalUrl, previewUrl } = view.photo;
  const size = view.photo.width && view.photo.height ? { width, height } : null;
  const renditions = checkRenditions(view.photo);
  const source = labelMode ? (originalUrl ?? previewUrl) : renditions.base;
  const image = useStagePhoto(view.item, source);
  const firstMask = useMaskOutline(result?.firstMaskUrl, width, height);
  const editable = image.ready && !submit.isPending && !result;
  const media = useRef<HTMLDivElement>(null);
  useFitHeight(media, { reserve: 28, min: 212, floorRatio: 0.35 });
  const stage = useSeenAtFullSize(media, Boolean(renditions.detail));
  // 다시 연 뒤 점수만 먼저 도착해도 사진을 볼 수 있을 때까지 최종 결정을 기다린다.
  useLayoutEffect(() => {
    if (!image.ready || !firstMask.ready) return;
    onLabelReady(key);
    return () => onLabelReady(null);
  }, [key, image.ready, firstMask.ready, onLabelReady]);

  // 숫자 키로 종류 고르기 (판에 초점이 없어도). 입력 칸에서는 받지 않는다.
  useEffect(() => {
    if (!editable || labelMode || confirm) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.isComposing) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA')) return;
      const n = Number(e.key);
      if (Number.isInteger(n) && n >= 1 && n <= view.classes.length)
        setActive(view.classes[n - 1]!);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editable, confirm, labelMode, view.classes]);

  // O: 비교 그림의 윤곽을 모두 숨기거나 다시 보인다 (편집기의 키와 같다)
  useEffect(() => {
    if (!result || labelMode) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.isComposing || e.repeat || isTyping(e.target))
        return;
      if (e.key.toLowerCase() === 'o' || e.code === 'KeyO') setOutlines((on) => !on);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [result, labelMode]);

  // 줄여 본 사진을 표시 없이 내면 먼저 알린다. 표시를 그리거나 100%로 보면 그 안내는 맞지 않는다.
  const unseen = !labelMode && count === 0 && !stage.seen;
  const { warned, press: pressTwice } = useSecondPress(unseen);
  useEffect(() => {
    if (!corners) setUnclosed(false);
  }, [corners]);
  const press = () => {
    if (corners > 0) {
      setUnclosed(true);
      // 안내대로 Esc와 Enter가 바로 듣게 그리던 판에 초점을 둔다
      media.current?.querySelector<HTMLElement>('.lq-stage')?.focus({ preventScroll: true });
    } else if (unseen) pressTwice(() => editable && submit.mutate());
    else setConfirm(true);
  };

  const first = result
    ? { boxes: (result.firstBoxes ?? []) as PlainBox[], mask: firstMask.outline }
    : undefined;
  const shown: Marks = result
    ? {
        boxes: (result.secondBoxes ?? []) as PlainBox[],
        regions: (result.secondRegions ?? []).map((r) => ({
          cls: r.cls,
          points: r.points as [number, number][],
        })),
      }
    : marks;

  return (
    <section className="screen lq-review">
      <div className="lq-layout">
        <Card className="lq-main">
          {result && !labelMode && (
            <div className="lq-tools">
              <div className="lq-layers" role="group" aria-label={M.layers}>
                <label className="check" title={C.outlinesKey}>
                  <input
                    type="checkbox"
                    checked={outlines}
                    onChange={(e) => setOutlines(e.target.checked)}
                  />
                  {C.outlines} <kbd aria-hidden="true">O</kbd>
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={showFirst}
                    disabled={!outlines}
                    onChange={(e) => setShowFirst(e.target.checked)}
                  />
                  <span className="lq-swatch first" aria-hidden="true" />
                  {result.imported ? IM.label : M.layerFirst(person(result.firstReviewer))}
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={showSecond}
                    disabled={!outlines}
                    onChange={(e) => setShowSecond(e.target.checked)}
                  />
                  <span className="lq-swatch mine" aria-hidden="true" />
                  {M.layerSecond}
                </label>
                {mode === 'region' && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={fill}
                      disabled={!outlines}
                      onChange={(e) => setFill(e.target.checked)}
                    />
                    {C.fill}
                  </label>
                )}
              </div>
            </div>
          )}
          <div className="lq-photo" ref={media}>
            {labelMode ? (
              <ZoomStage
                image={size}
                losslessSource={!!originalUrl}
                previewOnly={!originalUrl}
                src={source}
                alt={M.photoAlt(view.photo.name ?? '')}
                name={view.photo.name ?? ''}
                adjustScope="label-check"
                stable
                fill
                {...image.stage}
                notice={image.notice}
                pixels={pixelsFor(originalUrl ?? undefined, size, { fullResolution: true })}
              />
            ) : (
              <ZoomStage
                image={{ width, height }}
                src={renditions.base}
                baseLongSide={renditions.baseLongSide}
                detailSrc={renditions.detail}
                alt={M.photoAlt(view.photo.name ?? '')}
                name={view.photo.name ?? ''}
                mode="editor"
                adjustScope="label-check"
                stable
                fill
                {...image.stage}
                // 비교 그림은 사진 전체를 맞춤으로 열어 두 사람의 윤곽이 모두 보이게 한다
                resetKey={image.stage.resetKey + (result ? '-compare' : '')}
                notice={
                  image.notice ??
                  (firstMask.failed ? (
                    <div className="editor-photo-error" role="alert">
                      <p>{(result?.imported ? IM : C).maskFailed}</p>
                      <Button size="sm" onClick={firstMask.retry}>
                        {common.retry}
                      </Button>
                    </div>
                  ) : null)
                }
                onGestureStart={() => setGesture((n) => n + 1)}
                pixels={pixelsFor(originalUrl ?? undefined, size, { fullResolution: true })}
              >
                <LabelCanvas
                  width={width}
                  height={height}
                  mode={editable ? mode : 'view'}
                  marks={shown}
                  active={active}
                  classes={view.classes}
                  onChange={setMarks}
                  selected={selected}
                  onSelect={setSelected}
                  gesture={gesture}
                  onCorners={setCorners}
                  onTooSmall={setTooSmall}
                  {...(first ? { first } : {})}
                  showFirst={outlines && showFirst}
                  showSecond={outlines && showSecond}
                  fill={fill}
                />
              </ZoomStage>
            )}
          </div>
        </Card>
        <div className="lq-side">
          <div className="page-head">
            <p className="eyebrow">{M.eyebrow}</p>
            <PageHeading>{result ? R.title : M.title}</PageHeading>
            <p className="muted small lq-file">{view.photo.name}</p>
            <p className="lead">
              {result
                ? R.lead(view.task, scoreText(result.threshold, result.threshold))
                : labelMode
                  ? M.leadLabel
                  : M.lead}
            </p>
          </div>
          {result ? (
            <ResultCard projectId={projectId} result={result} name={name} />
          ) : (
            <Card pad className="stack lq-input">
              {labelMode ? (
                <fieldset className="lq-classes" disabled={!editable} aria-describedby={legend}>
                  <legend id={legend} className="flabel">
                    {M.chooseLabel}
                  </legend>
                  {view.classes.map((cls) => (
                    <label key={cls} className="check">
                      <input
                        type="radio"
                        name={legend + '-label'}
                        checked={label === cls}
                        onChange={() => setLabel(cls)}
                      />
                      {name(cls)}
                    </label>
                  ))}
                </fieldset>
              ) : (
                <>
                  <fieldset className="lq-classes" disabled={!editable}>
                    <legend className="flabel">{M.classLegend}</legend>
                    {view.classes.map((cls, i) => (
                      <label key={cls} className="check" title={M.classKey(i + 1)}>
                        <input
                          type="radio"
                          name={legend + '-cls'}
                          checked={active === cls}
                          onChange={() => {
                            setActive(cls);
                            if (selected != null)
                              setMarks(
                                mode === 'box'
                                  ? {
                                      ...marks,
                                      boxes: marks.boxes.map((b, j) =>
                                        j === selected ? { ...b, cls } : b,
                                      ),
                                    }
                                  : {
                                      ...marks,
                                      regions: marks.regions.map((r, j) =>
                                        j === selected ? { ...r, cls } : r,
                                      ),
                                    },
                              );
                          }}
                        />
                        <kbd>{i + 1}</kbd> {name(cls)}
                      </label>
                    ))}
                  </fieldset>
                  <p className="small" role="status">
                    {M.marks(count)}
                  </p>
                  {count > 0 && (
                    <ol className="lq-list">
                      {(mode === 'box' ? marks.boxes : marks.regions).map((m, i) => (
                        <li key={i} className={i === selected ? 'on' : ''}>
                          <button type="button" className="link" onClick={() => setSelected(i)}>
                            {i + 1}. {name(m.cls)}
                          </button>
                        </li>
                      ))}
                    </ol>
                  )}
                  <div className="acts">
                    <Button
                      size="sm"
                      disabled={!editable || selected == null}
                      onClick={() => {
                        setMarks(
                          mode === 'box'
                            ? { ...marks, boxes: marks.boxes.filter((_, i) => i !== selected) }
                            : { ...marks, regions: marks.regions.filter((_, i) => i !== selected) },
                        );
                        setSelected(null);
                      }}
                    >
                      {M.remove}
                    </Button>
                  </div>
                </>
              )}
              {submit.error && <FormError>{submit.error.message}</FormError>}
              {tooSmall && <FormError>{unfinished.box}</FormError>}
              {unclosed && corners > 0 && <FormError>{unfinished.area(corners)}</FormError>}
              {warned && !corners && (
                <div className="lq-reduced" role="alert">
                  <p>{stage.scale < 1 ? reduced.small(stage.scale) : reduced.loading}</p>
                  {stage.scale < 1 && (
                    <Button size="sm" onClick={stage.showActual}>
                      {reduced.actual}
                    </Button>
                  )}
                </div>
              )}
              <Button
                variant="primary"
                disabled={!editable || (labelMode && !label)}
                onClick={press}
                // Enter를 누르고 있는 동안 두 번째 누르기가 되지 않게 한다
                onKeyDown={(e) => e.repeat && e.preventDefault()}
              >
                {submit.isPending ? M.submitting : labelMode ? M.submitLabel : M.submit}
              </Button>
              {!labelMode && (
                <p className="small muted lq-help">{mode === 'box' ? M.boxHelp : M.regionHelp}</p>
              )}
            </Card>
          )}
          <DefectBookPanel projectId={projectId} focus={labelMode ? label || undefined : active} />
        </div>
      </div>
      <ConfirmDialog
        open={confirm && editable}
        onOpenChange={setConfirm}
        title={M.confirmTitle}
        body={!labelMode && count === 0 ? M.confirmEmpty + ' ' + M.confirmBody : M.confirmBody}
        keepLabel={common.cancel}
        confirmLabel={M.confirm}
        onConfirm={() => {
          if (editable && (!labelMode || label)) submit.mutate();
        }}
      />
    </section>
  );
}

/** 제출 뒤의 종류별 일치 점수 표 */
function ResultCard({
  projectId,
  result,
  name,
}: {
  projectId: string;
  result: LabelAgreementView;
  name: (cls: string) => string;
}) {
  const person = usePersonName();
  const difference = reviewDifference(result, useProject(projectId).data);
  const labelMode = wholeImageLabel(result.task);
  return (
    <Card pad className="stack lq-result" aria-labelledby="lq-result-title">
      <h2 id="lq-result-title" className="h4">
        {R.overall}{' '}
        <Pill tone={result.below ? 'bad' : 'ok'}>
          {scoreText(result.overall, result.threshold)}
        </Pill>
      </h2>
      {result.firstLabel !== undefined && result.secondLabel !== undefined && (
        <p className="small">
          {R.labels(
            result.firstLabel ? name(result.firstLabel) : '—',
            result.secondLabel ? name(result.secondLabel) : '—',
          )}
        </p>
      )}
      {!labelMode && result.classes.some((row) => row.missedBySecond > 0) && (
        <WarningBox
          tone="warn"
          title={C.missedByMeTitle}
          body={(result.imported ? IM : C).missedByMe}
        />
      )}
      {difference === 'second' && (
        <WarningBox
          tone="warn"
          title={R.checkFirst}
          body={(result.imported ? IM : R).checkFirstBody}
        />
      )}
      {difference === 'labels' && (
        <WarningBox tone="warn" title={R.different} body={R.differentBody} />
      )}
      {difference === 'first' && (
        <WarningBox
          tone="warn"
          title={R.missedTitle}
          body={R.missedWarning(result.missedByFirst)}
        />
      )}
      {result.classes.length === 0 ? (
        <p className="small muted">{R.allClear}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table lq-table">
            {result.task === 'segmentation' && (
              <caption className="small muted">{R.pixelCounts}</caption>
            )}
            <thead>
              <tr>
                <th scope="col">{labelMode ? R.labelColumn : R.cls}</th>
                <th scope="col" className="num">
                  {R.first}
                </th>
                <th scope="col" className="num">
                  {R.second}
                </th>
                <th scope="col" className="num">
                  {R.score}
                </th>
              </tr>
            </thead>
            <tbody>
              {result.classes.map((row) => {
                const below = rowBelow(row, result.threshold);
                return (
                  <tr key={row.cls}>
                    <th scope="row">
                      {name(row.cls)}
                      {difference === 'first' && row.missedByFirst > 0 && (
                        <span className="lq-sub small lq-miss">
                          {R.missedByFirst(row.missedByFirst)}
                        </span>
                      )}
                      {!labelMode && row.missedBySecond > 0 && (
                        <span className="lq-sub small muted">
                          {R.missedBySecond(row.missedBySecond)}
                        </span>
                      )}
                    </th>
                    <td className="num">{R.value(row.first, row.unit)}</td>
                    <td className="num">{R.value(row.second, row.unit)}</td>
                    <td className="num">
                      <Pill tone={below ? 'bad' : 'ok'}>
                        <span className="sr">{below ? R.below : R.ok} </span>
                        {scoreText(row.score, result.threshold)}
                      </Pill>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <p className="small muted">
        {result.imported
          ? IM.by(person(result.firstReviewer))
          : M.firstReviewer(person(result.firstReviewer))}
        <span className="lq-sub">{R.submittedAt(formatDateTime(result.at) ?? '')}</span>
      </p>
    </Card>
  );
}
