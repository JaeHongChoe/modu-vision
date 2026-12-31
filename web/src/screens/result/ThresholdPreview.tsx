import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  ApiError,
  useEvaluationCharts,
  useRelease,
  useReviewThreshold,
  type EvaluationCharts,
  type Mark,
  type Photo,
  type PreviewPhoto,
  type Project,
  type ThresholdPreview,
} from '../../api';
import { NormalLabelLink } from '../operation/PassSettings';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { HistogramSwatch, ScoreHistogram, ScoreOverview } from '../../components/ScoreHistogram';
import { Segmented } from '../../components/Segmented';
import { useToast } from '../../components/Toast';
import {
  canFoldPreview,
  canReset,
  defectThresholdAt,
  countsCalledGood,
  histogramLanes,
  judgedNormal,
  laneZones,
  measuredPreview,
  modelCounts,
  modelOutcome,
  nearestThreshold,
  outcomeCells,
  previewWork,
  pointAt,
  saveBlock,
  selectableThresholds,
  sweepIndex,
  thresholdByKey,
  BIN_COUNT,
  binOf,
  type DecidedMisses,
  type Outcome,
} from '../../domain/thresholdPreview';
import { focusDomain, FULL_DOMAIN, percentText, tickDecimals } from '../../domain/scoreAxis';
import { result2 as R2 } from '../../messages.result2';
import { common } from '../../messages';
import { record } from '../../messages.record';
import { operation } from '../../messages.operation';
import { thresholdPercent as cutoff } from '../../domain/thresholdText';
import { evalCharts as M } from '../../messages.evalcharts';
import { classReview } from '../../messages.routing';
import { countScope } from '../../messages.counts';
import type { ValidationFacts } from '../../api/generated';

/** 서버가 준 사진 주소로 크게 보기용 사진을 만든다. 학습 뒤 지워진 사진은 빠진다. */
export function chartPhotos(charts: EvaluationCharts, ids: readonly (string | null)[]): Photo[] {
  return ids.flatMap((id) => {
    const ref = id ? charts.photos[id] : undefined;
    return id && ref
      ? [{ id, file: ref.name, url: ref.thumbnailUrl, preview: ref.previewUrl }]
      : [];
  });
}

/** 기준 막대의 손잡이 폭 (evalcharts.css의 .tp-control) */
const THUMB = 16;

interface Opened {
  title: string;
  photos: Photo[];
  caption?: (photo: Photo) => string;
}

/** 열린 사진 묶음 (그림의 칸, 숫자, 표의 칸, 혼동 행렬의 칸이 함께 쓴다) */
export function PhotoSet({
  opened,
  marksOf,
  onClose,
}: {
  opened: Opened | null;
  marksOf?: ((photoId: string) => Mark[]) | undefined;
  onClose: () => void;
}) {
  const [index, setIndex] = useState(0);
  useEffect(() => setIndex(0), [opened]);
  if (!opened || opened.photos.length === 0) return null;
  return (
    <PhotoLightbox
      photos={opened.photos}
      returnTo="opener"
      index={Math.min(index, opened.photos.length - 1)}
      onIndex={setIndex}
      onClose={onClose}
      {...(marksOf && { marksOf: (photo: Photo) => marksOf(photo.id) })}
      caption={(p) => (
        <span className="vs">
          {opened.title}
          {opened.caption ? ` · ${opened.caption(p)}` : ''}
        </span>
      )}
    />
  );
}

/**
 * 판정 기준 미리 보기: 검증 사진의 점수 분포 위에서 기준값을 옮기면 놓친 불량·과검출·재검이 함께 바뀐다.
 * 숫자는 서버가 기준값마다 계산한 값이다. 저장은 기존 프로젝트 설정(판정 기준, If-Match)으로 보내며,
 * 합격을 쉽게 만드는 쪽(지금보다 느슨한 값, 놓친 불량이 늘어나는 값)은 저장하지 않는다.
 */
export function ThresholdPreviewCard({
  project,
  testFacts,
  partial = false,
  trainingRecord = false,
  decided,
  marksOf,
}: {
  /** 아래 목록과 같은 불량 위치 표시 */
  marksOf?: ((photoId: string) => Mark[]) | undefined;
  project: Project;
  trainingRecord?: boolean;
  testFacts?: ValidationFacts;
  /** 판단 요약이 보이는 놓친 불량과 오분류 수. 여기에 불량이 남으면 접힌 제목이 알린다. */
  decided: DecidedMisses;
  /** 저장된 평가의 일부를 읽을 수 없다: 놓친 불량이 없다고 표시하지 않는다 */
  partial?: boolean;
}) {
  const charts = useEvaluationCharts(project.id, project.activeModelId ?? project.latestModelId);
  if (charts.isPending && charts.fetchStatus === 'idle') return null; // 서버가 제공하지 않는다
  if (charts.isPending || (charts.isFetching && !charts.isFetchedAfterMount))
    return (
      // 다 읽은 뒤의 접힌 상자와 같은 높이여서 아래가 움직이지 않는다
      <p className="tp-waiting muted" aria-busy="true">
        {M.loading}
      </p>
    );
  if (charts.isError)
    return (
      <Card pad className="threshold-preview">
        <h2>{M.title}</h2>
        <p className="small muted" role="status">
          {charts.error instanceof ApiError && charts.error.code !== 'unreachable'
            ? charts.error.message
            : M.loadFailed}
        </p>
      </Card>
    );
  const data = charts.data;
  if (
    project.classificationMode === 'sorting' ||
    (!project.classificationMode && data.previewUnavailable === 'no_normal_label')
  )
    return (
      <Card pad className="threshold-preview" data-testid="threshold-preview">
        <h2>{operation.sorting.title}</h2>
        <p>{operation.sorting.scope}</p>
        <p>
          {operation.sorting.reviewScope(
            project.reviewThreshold != null ? cutoff(project.reviewThreshold) : null,
          )}{' '}
          {operation.sorting.singleScope}
        </p>
        <p className="small muted">
          {project.normalLabel ? operation.sorting.unmatched : operation.sorting.noNormal}
        </p>
        <NormalLabelLink project={project} />
      </Card>
    );
  if (!data.preview)
    return data.previewUnavailable && data.previewUnavailable !== 'unsupported_task' ? (
      <Card pad className="threshold-preview" data-testid="threshold-preview">
        <h2>{M.title}</h2>
        {data.evaluationOrientation ? (
          <p className="small" role="status">
            <strong>{record.reevaluateFirst(data.evaluationOrientation)}.</strong>{' '}
            {record.reevaluateWhy(data.evaluationOrientation)}
          </p>
        ) : (
          <p className="small muted">{M.unavailable[data.previewUnavailable]}</p>
        )}
      </Card>
    ) : null;
  const preview = (
    <PreviewBody
      key={data.modelId}
      project={project}
      charts={data}
      trainingRecord={trainingRecord}
      preview={data.preview}
      testFacts={testFacts}
      incomplete={partial}
      marksOf={marksOf}
    />
  );
  return data.preview.previousRegion ? (
    <details className="adv" data-testid="previous-region-preview">
      <summary>{M.previousTitle}</summary>
      {preview}
    </details>
  ) : (
    <PreviewFold incomplete={partial} key={data.modelId} preview={data.preview} decided={decided}>
      {preview}
    </PreviewFold>
  );
}

/** 점수 분포와 기준은 접어 둔다. 놓친 불량은 화면 맨 위의 카드가 말한다. */
function PreviewFold({
  incomplete,
  preview: p,
  decided,
  children,
}: {
  preview: ThresholdPreview;
  decided: DecidedMisses;
  children: ReactNode;
  incomplete: boolean;
}) {
  // 접힌 제목은 수를 되풀이하지 않는다. 검증에서 놓친 불량이나 재지 못한 것이 남았으면 그 사실을 알린다.
  const check = incomplete || !canFoldPreview({ ...p, automaticPassHeld: false }, decided);
  return (
    <details className="adv" data-testid="threshold-fold">
      <summary>{M.foldTitle(cutoff(p.currentThreshold), check)}</summary>
      {children}
    </details>
  );
}

function PreviewBody({
  project,
  trainingRecord,
  charts,
  preview: p,
  testFacts,
  incomplete,
  marksOf,
}: {
  marksOf?: ((photoId: string) => Mark[]) | undefined;
  project: Project;
  charts: EvaluationCharts;
  trainingRecord: boolean;
  preview: ThresholdPreview;
  testFacts?: ValidationFacts;
  incomplete: boolean;
}) {
  const toast = useToast();
  const { automaticPass } = useRelease();
  const save = useReviewThreshold(project.id, project.settingsRevision, {
    saved: (value, refusal) => {
      const saved = value === null ? M.resetDone : M.savedBeforeWarning;
      toast(refusal ? `${saved} ${refusal}` : value === null ? M.resetDone : M.saved);
    },
    failed: (e) => toast(e instanceof ApiError ? e.message : M.saveFailed),
  });
  const [t, setT] = useState(p.currentThreshold);
  const [axis, setAxis] = useState<{ left: number; width: number } | null>(null);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [confirm, setConfirm] = useState<'save' | 'reset' | null>(null);
  const saveButton = useRef<HTMLButtonElement>(null);
  // 저장한 뒤 서버가 준 새 기준으로 맞춘다
  useEffect(() => {
    setT(p.currentThreshold);
    setConfirm(null);
  }, [p.currentThreshold, project.settingsRevision]);

  const canManage = project.access?.actions.includes('manage') ?? true;
  const busy = save.isPending || project.status === 'training';
  const point = pointAt(p, t);
  const now = pointAt(p, p.currentThreshold);
  // 놓친 불량은 서버가 센 수만 쓴다. 서버가 세지 않았으면 모르는 것이지 0장이 아니다.
  const opened_ = modelCounts(p, t);
  const called = countsCalledGood(p);
  const work = previewWork(p, t);
  const workBase = previewWork(p, p.currentThreshold);
  // 불합격을 모델이 바로 기록하는 기준 (V51)
  const reject = defectThresholdAt(p, t);
  const recorded = M.recorded(
    p.automaticRejectHeld
      ? null
      : p.task === 'classification' && reject !== t
        ? M.rejectName(cutoff(reject))
        : M.control.label,
    p.task === 'detection',
    called,
  );
  const base = modelCounts(p, p.currentThreshold);
  const cells = useMemo(() => outcomeCells(p, t, false), [p, t]);
  // 사진 묶음이 서버가 센 수와 다르면 그 사진을 놓친 불량이라고 보이지 않는다. 수는 서버의 것 그대로다.
  const missedPhotos = cells.defect.pass.length === opened_.missed ? cells.defect.pass : [];
  // 운영 구간: 점수가 한쪽 끝에 몰리면 기준값들이 들어가는 좁은 구간을 확대한다 (기본). 전체 범위로 바꿀 수 있다.
  const focus = useMemo(
    () =>
      focusDomain(
        p.photos.map((x) => x.score),
        [p.currentThreshold, p.selectedThreshold],
        p.sweep.map((s) => s.threshold),
      ),
    [p],
  );
  const [zoomChoice, setZoom] = useState<'focus' | 'full'>('focus');
  // 고른 기준값이 확대 구간 밖이면(예: 놓친 불량 0 경계로 건너뜀) 전체 범위로 보인다
  const zoom = focus && zoomChoice === 'focus' && t >= focus.from ? 'focus' : 'full';
  const domain = focus && zoom === 'focus' ? focus : FULL_DOMAIN;
  const lanes = useMemo(() => histogramLanes(p, t, domain), [p, t, domain]);
  const overview = useMemo(() => {
    const bins = Array.from({ length: BIN_COUNT }, () => 0);
    const missed = Array.from({ length: BIN_COUNT }, () => 0);
    const judge = modelOutcome(p, t);
    for (const row of p.photos) {
      const i = binOf(row.score);
      if (i === null || i < 0) continue;
      bins[i]! += 1;
      if (row.defective && judge(row) === 'pass') missed[i]! += 1;
    }
    return { bins, missed };
  }, [p, t]);
  const below = lanes.reduce(
    (n, l) => n + l.below.good.length + l.below.caught.length + l.below.missed.length,
    0,
  );
  const fromText = focus ? percentText(focus.from, tickDecimals(focus)) : '';
  // 막대는 그림과 같은 점수 축을 쓰고 가장 가까운 기준값에 멈춘다 (확대한 동안에는 구간 안의 값만)
  const selectable = selectableThresholds(p.sweep, domain);
  const block = saveBlock(p, t, canManage);
  const resettable = canReset(p, canManage);
  const resetBlock =
    p.source === 'project' && !resettable ? saveBlock(p, p.selectedThreshold, canManage) : null;
  const fmt = cutoff;
  const test = p.task === 'classification' && !p.previousRegion;
  // 이름표로 본 오분류는 기준값을 옮겨도 바뀌지 않는다. 검증과 시험을 합치지 않는다.
  const errors = useMemo(
    () =>
      p.task === 'classification' &&
      p.photos.length === base.total &&
      p.normalLabels.length > 0 &&
      p.photos.every((photo) => photo.predicted != null)
        ? p.photos.filter((photo) => photo.defective && judgedNormal(p, photo)).length
        : null,
    [base.total, p],
  );
  const testErrors =
    testFacts &&
    !p.testUnavailable &&
    testFacts.defects === (now?.test?.defects ?? now?.testDefects) &&
    (!now?.test || testFacts.total === now.test.total)
      ? testFacts.misclassifiedDefects
      : null;
  const proposed = confirm === 'reset' ? pointAt(p, p.selectedThreshold) : point;
  // 시험 사진이 학습 때의 사진과 맞지 않으면 어느 기준에서도 수 대신 까닭을 말한다
  const testText = (at: typeof point) => {
    const u = p.testUnavailable;
    if (!u) return M.testImpact(at, now, automaticPass);
    return u.reason === 'manifest_mismatch'
      ? operation.dialog.heldOutNotRecomputed(u.rows, u.unmatched, u.reason)
      : M.testUnavailable(u.rows, u.unmatched, u.reason);
  };
  const testMissed = (point?.test?.missed ?? point?.testPassCandidateDefects ?? 0) > 0;
  const proposedMissed = proposed?.test?.missed ?? proposed?.testPassCandidateDefects;
  const shown = measuredPreview(p, t, opened_);
  const saved = measuredPreview(p, p.currentThreshold, base);
  const zeroLimited =
    p.zeroMissThreshold !== null && measuredPreview(p, p.zeroMissThreshold, base).limited > 0;
  /** limited: 판정하지 못한 사진 수. 놓친 불량과 과검출에만 넘긴다 */
  const photoCount = (n: number | null, limited?: number) =>
    n == null
      ? M.unmeasured
      : limited || (incomplete && limited !== undefined)
        ? M.minimum(M.photoCount(n))
        : M.photoCount(n);
  // 놓친 불량과 과검출이 ‘최소’이면 비율은 말하지 않고, 합격 처리되는 불량의 장수도 최솟값이라고 적는다.
  const atLeast = shown.limited > 0 || incomplete;
  const truthLabel = (photo: PreviewPhoto) => M.caption.truth(photo.defective, photo.truth);

  const show = (title: string, photos: readonly PreviewPhoto[]) => {
    const list = chartPhotos(
      charts,
      photos.map((x) => x.photoId),
    );
    if (list.length === 0) {
      toast(M.caption.unavailable);
      return;
    }
    const byId = new Map(photos.flatMap((x) => (x.photoId ? [[x.photoId, x] as const] : [])));
    setOpened({
      title:
        (p.previousRegion ? M.previousPhotos + ' · ' : '') +
        M.caption.preview(title, fmt(t), automaticPass && p.automaticPassHeld),
      photos: list,
      caption: (photo) => {
        const row = byId.get(photo.id);
        if (!row) return '';
        return [
          truthLabel(row),
          p.task === 'classification' && row.predicted ? M.caption.predicted(row.predicted) : null,
          M.caption.score(p.task, row.score),
          M.caption.outcome(modelOutcome(p, t)(row), called),
        ]
          .filter(Boolean)
          .join(' · ');
      },
    });
  };

  const submit = (value: number | null) => save.mutate(value);

  const tiles: {
    key: string;
    label: string;
    n: number | null;
    was: number | null;
    sub: string;
    photos: PreviewPhoto[];
    worseWhenUp: boolean;
  }[] = [
    {
      key: 'missed',
      label: M.tiles.missed,
      n: shown.missed,
      was: saved.missed,
      sub: !opened_.defects
        ? M.noDefectPhotos
        : shown.limited
          ? M.limit
          : M.tileOf(
              opened_.missed ?? 0,
              opened_.defects,
              '검증 불량',
              atLeast || opened_.missed === null,
            ),
      photos: missedPhotos,
      worseWhenUp: true,
    },
    {
      key: 'rejected',
      label: M.tiles.rejected,
      n: shown.rejected,
      was: saved.rejected,
      sub: !opened_.good
        ? M.noGood
        : shown.limited
          ? M.limit
          : M.tileOf(opened_.rejected, opened_.good, '검증 양품', atLeast),
      photos: cells.good.fail,
      worseWhenUp: false,
    },
    automaticPass
      ? {
          key: 'review',
          label: M.tiles.review,
          n: opened_.review,
          was: base.review,
          sub: countScope.previewReview(
            opened_.total,
            p.automaticPassHeld,
            M.tileReviewSplit(opened_.reviewGood, opened_.reviewDefect),
          ),
          photos: [...cells.defect.review, ...cells.good.review],
          worseWhenUp: false,
        }
      : {
          // 자동 합격을 열지 않는 버전: 합격 후보도 사람이 확인하는 실제 장수
          key: 'review',
          label: M.tiles.work,
          n: work.review ?? null,
          was: workBase.review ?? null,
          sub: M.tileReviewAll(work, opened_.total),
          photos: [
            ...cells.defect.pass,
            ...cells.defect.review,
            ...cells.good.review,
            ...cells.good.pass,
          ],
          worseWhenUp: false,
        },
    {
      key: 'passed',
      label: M.tiles.passed,
      n: shown.passedGood,
      was: saved.passedGood,
      sub:
        shown.passedGood == null ? M.noGood : M.tileOf(shown.passedGood, opened_.good, '검증 양품'),
      photos: cells.good.pass,
      worseWhenUp: false,
    },
  ];

  const laneViews = lanes.map((lane) => ({
    key: lane.key,
    label: M.lanes[lane.key],
    bins: lane.bins,
    none: lane.none,
    below: lane.below,
    exact: lane.exact,
    zones: laneZones(p, lane.key, t),
  }));
  const savedLabel =
    // 합격 기준이 없는 모델은 학습 때 정한 기준이 없다
    p.source === 'training' && !p.noPassLine
      ? M.control.savedTraining
      : p.source === 'calibration'
        ? M.control.savedCalibration
        : M.control.saved;
  const outcomes: Outcome[] = ['pass', 'review', 'fail'];

  return (
    <Card pad className="threshold-preview" data-testid="threshold-preview">
      <div className="tp-head">
        <h2>{p.previousRegion ? M.previousPhotos : M.title}</h2>
        {trainingRecord && <p className="small">{record.trainingFigures}</p>}
        <p className="small muted">
          {M.lead(opened_.total, opened_.good, opened_.defects)} {M.direction[p.stricter]}
        </p>
        <div className="tp-basis">
          {p.task === 'classification' && p.normalLabels.length > 0 && (
            <p className="small">{M.normalLabels(p.normalLabels)}</p>
          )}
          {p.automaticRejectHeld ? (
            <p className="small">{M.rejectHeld}</p>
          ) : (
            p.defectThreshold !== null && (
              <p className="small muted">{M.rejectCutoff(cutoff(p.defectThreshold))}</p>
            )
          )}
        </div>
      </div>
      {(p.previousRegion || p.automaticPassHeld || !automaticPass || shown.limited > 0) && (
        <div className="tp-notices">
          {p.previousRegion && (
            <p className="tp-notice is-held">
              {M.previousNote} {recorded}
            </p>
          )}
          {(p.automaticPassHeld || !automaticPass) && !p.previousRegion && (
            <p className="tp-notice is-held">
              {(automaticPass ? M.heldNote : M.lockNote)(work, opened_.total, recorded)}
            </p>
          )}
          {shown.limited > 0 && (
            <p className="tp-notice is-held" role="status">
              {M.overLimit(shown.limited)}
            </p>
          )}
        </div>
      )}
      <div className="tp-tiles" aria-live="polite">
        {p.task === 'classification' && base.defects > 0 && (
          <p className={errors ? 'tp-raw small warn-text' : 'tp-raw small'}>
            {classReview.validation(base.defects)} {classReview.count(errors)}
          </p>
        )}
        {tiles.map((tile) => {
          const partial = tile.key === 'missed' || tile.key === 'rejected';
          const value = photoCount(tile.n, partial ? shown.limited : undefined);
          const d =
            tile.n == null || tile.was == null || (partial && (shown.limited || saved.limited))
              ? null
              : tile.n - tile.was;
          const worse = tile.worseWhenUp && d != null && d > 0;
          const delta = d == null ? '' : M.delta(d);
          return (
            <button
              key={tile.key}
              type="button"
              className={[
                'tp-tile',
                tile.key === 'missed' && tile.n !== null && tile.n > 0 && 'is-missed',
                tile.key === 'missed' &&
                  tile.n === 0 &&
                  opened_.defects > 0 &&
                  !incomplete &&
                  !p.previousRegion &&
                  !testMissed &&
                  !errors &&
                  !testErrors &&
                  'is-clear',
              ]
                .filter(Boolean)
                .join(' ')}
              data-tile={tile.key}
              disabled={!tile.n}
              aria-label={`${tile.label} ${value}. ${tile.sub}. ${delta}`}
              onClick={() => show(tile.label, tile.photos)}
            >
              <span className="tp-label">{tile.label}</span>
              <span className="tp-num">{value}</span>
              <span className="tp-sub">{tile.sub}</span>
              <span className={worse ? 'tp-delta is-worse' : 'tp-delta'}>{delta}</span>
            </button>
          );
        })}
      </div>

      <div className="tp-effects stack">
        {opened_.missed ? (
          <section
            className="tp-cost"
            role="alert"
            aria-label={M.missedCostTitle(opened_.missed, atLeast, called)}
          >
            <h3>{M.missedCostTitle(opened_.missed, atLeast, called)}</h3>
            <p>{M.missedCost(opened_.missed, opened_.defects, atLeast, automaticPass, called)}</p>
            <ul className="tp-cost-photos" aria-label={M.missedListTitle}>
              {missedPhotos.map((row, i) => {
                const ref = row.photoId ? charts.photos[row.photoId] : undefined;
                return (
                  <li key={row.photoId ?? `row-${i}`}>
                    <button
                      type="button"
                      disabled={!ref}
                      onClick={() =>
                        show(
                          M.missedListTitle,
                          missedPhotos.slice(i).concat(missedPhotos.slice(0, i)),
                        )
                      }
                    >
                      {ref && <img src={ref.thumbnailUrl} alt="" loading="lazy" />}
                      <span>{ref?.name ?? row.name ?? '—'}</span>
                      <span>{M.caption.score(p.task, row.score)}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ) : opened_.defects === 0 ? (
          <p className="small muted">{M.noDefects}</p>
        ) : (
          opened_.missed === 0 &&
          !p.previousRegion &&
          !shown.limited &&
          !testMissed && (
            <p className={errors || testErrors || incomplete ? 'small warn-text' : 'tp-clear'}>
              {incomplete ? M.noMissedPartial : M.noMissed}
            </p>
          )
        )}

        {test && (
          <p
            data-testid="tp-test"
            role={testMissed ? 'alert' : 'status'}
            className={
              testMissed ? 'tp-cost' : testErrors || p.testUnavailable ? 'small warn-text' : 'small'
            }
          >
            {testErrors != null && <>{classReview.count(testErrors)} · </>}
            {testText(point)}
            {automaticPass && point?.test && p.automaticPassHeld && ` ${countScope.testAssumed}`}
          </p>
        )}
      </div>

      <div className="tp-chart">
        {focus && (
          <div className="tp-zoom">
            <div className="tp-zoom-control">
              <Segmented
                label={R2.chart.zoomLabel}
                value={zoom}
                onChange={setZoom}
                options={[
                  { value: 'focus', label: R2.chart.zoomFocus(fromText) },
                  { value: 'full', label: R2.chart.zoomFull },
                ]}
              />
              {zoom === 'focus' && (
                <p className="small muted" data-testid="tp-zoom-note">
                  {R2.chart.zoomNote(fromText, below)}
                </p>
              )}
            </div>
            {zoom === 'focus' && (
              <ScoreOverview
                bins={overview.bins}
                missed={overview.missed}
                domain={focus}
                threshold={t}
                label={R2.chart.overviewLabel(fromText)}
              />
            )}
          </div>
        )}
        <ScoreHistogram
          lanes={laneViews}
          threshold={t}
          domain={domain}
          saved={p.currentThreshold}
          xLabel={M.xLabel[p.task]}
          noneLabel={M.noneLabel[p.task]}
          showNone={p.task === 'detection'}
          held={!automaticPass || p.automaticPassHeld}
          summary={M.chartSummary(
            laneViews.map((l) => l.label).join(', '),
            opened_.total,
            photoCount(shown.missed, shown.limited),
            fmt(t),
          )}
          onAxis={setAxis}
          {...(p.noPassLine
            ? {}
            : {
                onThreshold: (v: number) => setT(p.sweep[sweepIndex(p.sweep, v)]?.threshold ?? v),
              })}
          onOpen={(photos, title) => show(title, photos)}
        />
        <ul className="tp-legend">
          {(['good', 'caught', 'missed'] as const).map((k) => (
            <li key={k}>
              <HistogramSwatch kind={k} />
              {M.legend[k]}
            </li>
          ))}
          {outcomes.map((o) => (
            <li key={o}>
              <span className={`tp-zone is-${o}`} aria-hidden="true" />
              {M.zones[o]}
            </li>
          ))}
          <li>
            <HistogramSwatch kind="saved" />
            {M.legend.saved}
          </li>
        </ul>
        {p.noPassLine ? (
          <p className="small" data-testid="tp-no-line">
            {M.control.noLine}
          </p>
        ) : (
          <>
            <div className="tp-control">
              <label htmlFor={`tp-range-${project.id}`}>{M.control.label}</label>
              <input
                id={`tp-range-${project.id}`}
                type="range"
                min={domain.from}
                max={domain.to}
                step="any"
                // 손잡이의 가운데가 그래프의 기준선과 같은 자리에 온다
                style={
                  axis
                    ? { marginLeft: axis.left - THUMB / 2, width: axis.width + THUMB }
                    : undefined
                }
                value={t}
                disabled={save.isPending}
                aria-valuetext={M.control.value(fmt(t))}
                onChange={(e) => setT(nearestThreshold(selectable, e.target.valueAsNumber) ?? t)}
                onKeyDown={(e) => {
                  if (e.altKey || e.ctrlKey || e.metaKey) return;
                  const next = thresholdByKey(selectable, t, e.key, domain);
                  if (next === undefined) return;
                  e.preventDefault();
                  setT(next);
                }}
              />
              <output
                className="tp-value"
                htmlFor={`tp-range-${project.id}`}
                data-testid="tp-value"
              >
                {fmt(t)}
              </output>
            </div>
            <div className="tp-jumps">
              <LinkButton onClick={() => setT(p.currentThreshold)}>
                {savedLabel(fmt(p.currentThreshold))}
              </LinkButton>
              {incomplete ? null : p.zeroMissThreshold !== null ? (
                <LinkButton onClick={() => setT(p.zeroMissThreshold as number)}>
                  {zeroLimited ? M.control.jumpLimited : M.control.jumpZero}{' '}
                  {fmt(p.zeroMissThreshold)}
                </LinkButton>
              ) : (
                <span className="muted">{opened_.defects ? M.control.zeroNone : M.noDefects}</span>
              )}
              {p.selectedThreshold !== p.currentThreshold && (
                <LinkButton onClick={() => setT(p.selectedThreshold)}>
                  {M.control.server(fmt(p.selectedThreshold))}
                </LinkButton>
              )}
            </div>
          </>
        )}
        {p.zeroMissThreshold !== null && !zeroLimited && !incomplete && (
          <p className="small muted">{M.control.boundary}</p>
        )}
      </div>

      <div className="tp-bottom">
        <div className="table-scroll">
          <table className="tp-matrix">
            <caption>
              {M.matrix.caption}
              {shown.limited > 0 && <> {M.matrix.limited}</>}
            </caption>
            <thead>
              <tr>
                <th scope="col">{M.matrix.corner}</th>
                {outcomes.map((o) => (
                  <th scope="col" key={o}>
                    {M.zones[o]}
                  </th>
                ))}
                <th scope="col">{M.matrix.total}</th>
              </tr>
            </thead>
            <tbody>
              {(['good', 'defect'] as const).map((truth) => (
                <tr key={truth}>
                  <th scope="row">{M.matrix[truth]}</th>
                  {outcomes.map((o) => {
                    const missedCell = truth === 'defect' && o === 'pass';
                    const photos = missedCell ? missedPhotos : cells[truth][o];
                    const count = missedCell ? opened_.missed : photos.length;
                    const tag = missedCell
                      ? M.matrix.missedTag
                      : truth === 'good' && o === 'fail'
                        ? M.matrix.rejectedTag
                        : null;
                    const cls =
                      missedCell && count
                        ? 'is-missed'
                        : truth === 'good' && o === 'fail' && photos.length
                          ? 'is-rejected'
                          : undefined;
                    return (
                      <td key={o} className={cls} data-cell={`${truth}-${o}`}>
                        {photos.length ? (
                          <button
                            type="button"
                            aria-label={M.matrix.cellAria(
                              M.matrix[truth],
                              M.zones[o],
                              photos.length,
                            )}
                            onClick={() => show(`${M.matrix[truth]} → ${M.zones[o]}`, photos)}
                          >
                            {photos.length}
                            {tag && <small className="tp-tag">{tag}</small>}
                          </button>
                        ) : (
                          <span>{count ?? M.unmeasured}</span>
                        )}
                      </td>
                    );
                  })}
                  <td>
                    <span>{opened_[truth === 'good' ? 'good' : 'defects']}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="tp-save">
          {p.previousRegion && <p className="small muted">{M.previousSave}</p>}
          <p className="small">
            {savedLabel(fmt(p.currentThreshold))}
            {!p.noPassLine &&
              p.selectedThreshold !== p.currentThreshold &&
              ` · ${M.control.server(fmt(p.selectedThreshold))}`}
          </p>
          {block === 'same' && (resetBlock === 'looser' || resetBlock === 'more_missed') && (
            <p className="small muted" role="note">
              {resetBlock === 'looser' ? M.resetLooser : M.blocked.more_missed}
            </p>
          )}
          {block && block !== 'same' && !(p.noPassLine && block === 'training_cutoff') && (
            <p className="small muted" role="note" data-testid="tp-block">
              {M.blocked[block]}
            </p>
          )}
          <div className="tp-save-acts">
            {p.adjustable && (
              <Button
                ref={saveButton}
                disabled={block !== null || busy}
                aria-busy={save.isPending}
                onClick={() => setConfirm('save')}
              >
                {save.isPending ? M.saving : M.save}
              </Button>
            )}
            {resettable && (
              <LinkButton disabled={busy} onClick={() => setConfirm('reset')}>
                {M.reset}
              </LinkButton>
            )}
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(open) => {
          if (!open) {
            setConfirm(null);
            requestAnimationFrame(() => saveButton.current?.focus());
          }
        }}
        title={M.confirmTitle}
        body={
          <>
            <span>{M.validationBasis(base.total, base.defects)} </span>
            {errors != null && <strong>{classReview.count(errors)} · </strong>}
            {confirm === 'reset'
              ? M.confirmReset(fmt(p.currentThreshold), fmt(p.selectedThreshold))
              : M.confirmBody(
                  fmt(p.currentThreshold),
                  fmt(t),
                  [
                    photoCount(saved.missed, saved.limited),
                    photoCount(shown.missed, shown.limited),
                  ],
                  [
                    photoCount(saved.rejected, saved.limited),
                    photoCount(shown.rejected, shown.limited),
                  ],
                  automaticPass
                    ? [{ modelReview: base.review }, { modelReview: opened_.review }]
                    : [workBase, work],
                  automaticPass,
                )}
            {test && (
              <strong className={proposedMissed ? 'bad tp-confirm-test' : 'tp-confirm-test'}>
                {testErrors != null && <>{classReview.count(testErrors)} · </>}
                {testText(proposed)}
              </strong>
            )}
            {p.previousRegion && <strong className="tp-confirm-test">{M.previousNote}</strong>}
          </>
        }
        keepLabel={common.cancel}
        confirmLabel={M.confirm}
        onConfirm={() => {
          if (confirm === 'reset' && resettable) submit(null);
          else if (confirm === 'save' && saveBlock(p, t, canManage) === null) submit(t);
        }}
      />
      <PhotoSet opened={opened} marksOf={marksOf} onClose={() => setOpened(null)} />
    </Card>
  );
}
