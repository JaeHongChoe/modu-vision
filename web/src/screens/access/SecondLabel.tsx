import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ZoomStage } from '../../components/ZoomStage';
import { useStagePhoto } from '../../components/useStagePhoto';
import { pixelsFor } from '../../domain/pixels';
import { useFitHeight } from '../data/useFitHeight';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi, useProject } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import type { LabelAgreementView, LabelCheckView } from '../../api/labelQuality';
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
import { usePageTitle } from '../../usePageTitle';
import { usePersonName } from '../TeamSession';
import { className, DefectBookPanel } from './DefectBook';
import { LabelCanvas, type Marks, type Region } from './LabelCanvas';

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

const ZOOMS = [1, 2, 4] as const;
type Ready = { onLabelReady: (key: string | null) => void };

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
      <section className="screen page-md">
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
  const [zoom, setZoom] = useState<number | 'original'>(1);
  const [confirm, setConfirm] = useState(false);
  const [showFirst, setShowFirst] = useState(true);
  const [showSecond, setShowSecond] = useState(true);
  const legend = useId();
  const submit = useMutation({
    mutationFn: () =>
      api.submit(projectId, {
        item: view.item,
        ...(labelMode ? { label } : {}),
        boxes: mode === 'box' ? marks.boxes : [],
        regions: mode === 'region' ? marks.regions : [],
      }),
    onSuccess: (next) => cache.setQueryData(checkKey(projectId, view.item), next),
  });
  const result = view.result ?? null;
  const width = view.photo.width ?? 1000;
  const height = view.photo.height ?? 750;
  const name = (cls: string) => className(view.task, cls);
  const count = mode === 'box' ? marks.boxes.length : marks.regions.length;

  const { key } = useLocation();
  const { originalUrl, previewUrl } = view.photo;
  const size = view.photo.width && view.photo.height ? { width, height } : null;
  const source = originalUrl ?? previewUrl;
  const image = useStagePhoto(view.item, source);
  const editable = image.ready && !submit.isPending && !result;
  const media = useRef<HTMLDivElement>(null);
  useFitHeight(media, { reserve: labelMode || result ? 28 : 84, min: 212, floorRatio: 0.35 });
  // 다시 연 뒤 점수만 먼저 도착해도 사진을 볼 수 있을 때까지 최종 결정을 기다린다.
  useLayoutEffect(() => {
    if (!image.ready) return;
    onLabelReady(key);
    return () => onLabelReady(null);
  }, [key, image.ready, onLabelReady]);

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

  const first = result
    ? {
        boxes: (result.firstBoxes ?? []) as PlainBox[],
        regions: [] as Region[],
        maskUrl: result.firstMaskUrl ?? null,
      }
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
      <div className="page-head">
        <p className="eyebrow">{M.eyebrow}</p>
        <PageHeading>{result ? R.title : M.title}</PageHeading>
        <p className="lead">
          {result
            ? R.lead(view.task, scoreText(result.threshold, result.threshold))
            : labelMode
              ? M.leadLabel
              : M.lead}
        </p>
      </div>
      <div className="lq-layout">
        <Card className="lq-main">
          <div className="lq-tools">
            {!labelMode && (
              <div className="lq-zoom" role="group" aria-label={M.zoom}>
                {ZOOMS.map((z) => (
                  <Button
                    key={z}
                    size="sm"
                    variant={zoom === z ? 'primary' : 'ghost'}
                    aria-pressed={zoom === z}
                    onClick={() => setZoom(z)}
                  >
                    {z === 1 ? M.zoomFit : M.zoomLevel(z)}
                  </Button>
                ))}
                {originalUrl && size && (
                  <Button
                    size="sm"
                    aria-pressed={zoom === 'original'}
                    variant={zoom === 'original' ? 'primary' : 'ghost'}
                    onClick={() => setZoom('original')}
                  >
                    {M.zoomOriginal}
                  </Button>
                )}
              </div>
            )}
            {result && !labelMode && (
              <div className="lq-layers" role="group" aria-label={M.layers}>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={showFirst}
                    onChange={(e) => setShowFirst(e.target.checked)}
                  />
                  <span
                    className={mode === 'region' ? 'lq-swatch region' : 'lq-swatch first'}
                    aria-hidden="true"
                  />
                  {mode === 'region'
                    ? M.maskFirst(person(result.firstReviewer))
                    : M.layerFirst(person(result.firstReviewer))}
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={showSecond}
                    onChange={(e) => setShowSecond(e.target.checked)}
                  />
                  <span className="lq-swatch mine" aria-hidden="true" />
                  {M.layerSecond}
                </label>
              </div>
            )}
            <span className="muted small lq-file">{view.photo.name}</span>
          </div>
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
              <>
                <LabelCanvas
                  src={source}
                  {...image.stage}
                  alt={M.photoAlt(view.photo.name ?? '')}
                  width={width}
                  height={height}
                  mode={editable ? mode : 'view'}
                  marks={shown}
                  active={active}
                  classes={view.classes}
                  onChange={setMarks}
                  selected={selected}
                  onSelect={setSelected}
                  zoom={zoom}
                  {...(first ? { first } : {})}
                  showFirst={showFirst}
                  showSecond={showSecond}
                />
                {image.notice && <div className="zs-notice">{image.notice}</div>}
              </>
            )}
          </div>
          {!result && !labelMode && (
            <p className="small muted lq-help">{mode === 'box' ? M.boxHelp : M.regionHelp}</p>
          )}
        </Card>
        <div className="lq-side">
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
              <Button
                variant="primary"
                disabled={!editable || (labelMode && !label)}
                onClick={() => setConfirm(true)}
              >
                {submit.isPending ? M.submitting : labelMode ? M.submitLabel : M.submit}
              </Button>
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
      {difference === 'second' && (
        <WarningBox tone="warn" title={R.checkFirst} body={R.checkFirstBody} />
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
        {M.firstReviewer(person(result.firstReviewer))}
        <span className="lq-sub">{R.submittedAt(formatDateTime(result.at) ?? '')}</span>
      </p>
    </Card>
  );
}
