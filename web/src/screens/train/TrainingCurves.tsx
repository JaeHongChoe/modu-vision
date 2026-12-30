import { useEffect, useRef, useState } from 'react';
import {
  ApiError,
  useHasTrainingInsight,
  useModels,
  useTrainingCurves,
  useTrainingHistory,
  type CurvePoint,
  type CurveSeries,
} from '../../api';
import { Button } from '../../components/Button';
import { Fold } from '../../components/Fold';
import { ErrorBlock } from '../../components/StateMessage';
import { metricLine } from '../../domain/training';
import { trainingRunNumber } from '../../domain/modelNames';
import { common as actions, training } from '../../messages';
import { record } from '../../messages.record';
import { scorePercentText } from '../../domain/thresholdText';
import { Card } from '../../components/Card';
import { TrainingPages } from '../../components/TrainingPages';
import {
  CurveChart,
  type CurveLine,
  type CurveMarker,
  type CurveTone,
} from '../../components/CurveChart';
import { formatDateTime } from '../../domain/format';
import { foundText } from '../../domain/resultDecision';
import { curves as M, type ScoreKey } from '../../messages.trainingCurves';
import { trainingState as S } from '../../messages.trainingState';
import '../../styles/curves.css';

const SCORE_KEYS: ScoreKey[] = [
  'accuracy',
  'f1',
  'precision',
  'recall',
  'map50',
  'map',
  'dice',
  'miou',
];
type Style = { tone: CurveTone; marker: CurveMarker; dashed?: boolean };
const STYLES: Style[] = [
  { tone: 'accent', marker: 'circle' },
  { tone: 'neutral', marker: 'square', dashed: true },
  { tone: 'muted', marker: 'diamond' },
  { tone: 'accent', marker: 'triangle', dashed: true },
];
const styleAt = (i: number) => STYLES[i % STYLES.length] as Style;

const trim = (v: number) =>
  Number(v.toPrecision(3)).toLocaleString('ko-KR', { maximumSignificantDigits: 3 });
const lossTick = (v: number) =>
  v !== 0 && (Math.abs(v) < 0.001 || Math.abs(v) >= 10000) ? v.toExponential() : trim(v);
const count = (v: number) => v.toLocaleString('ko-KR', { maximumFractionDigits: 1 });

const has = (points: CurvePoint[], key: keyof CurvePoint) =>
  points.some((p) => typeof p[key] === 'number' && Number.isFinite(p[key]));
const valuesOf = (points: CurvePoint[], key: keyof CurvePoint) =>
  points.map((p) =>
    typeof p[key] === 'number' && Number.isFinite(p[key]) ? (p[key] as number) : null,
  );

/** 값이 있는 선만 남긴다 */
const present = (...lines: (CurveLine | false)[]) =>
  lines.filter((l): l is CurveLine => l !== false);

const active = (s: CurveSeries) =>
  s.state === 'running' || s.state === 'queued' || s.state === 'stopping';

function ScoreGuide({ keys, hasVerdict }: { keys: ScoreKey[]; hasVerdict: boolean }) {
  const detection = keys.includes('map') || keys.includes('map50');
  const meaning = (key: ScoreKey) => {
    if (key === 'f1' && detection) return M.score.detectionF1;
    if (key === 'f1' && keys.includes('accuracy')) return M.score.classF1;
    return M.score.meanings[key];
  };
  return (
    <Fold summary={M.score.read}>
      <div className="stack-sm">
        {detection && <p className="small">{M.score.boxOverlap}</p>}
        {(detection || keys.includes('f1')) &&
          !keys.includes('precision') &&
          !keys.includes('recall') && <p className="small">{M.score.precisionRecall}</p>}
        <dl className="facts-list">
          {keys.map((key) => (
            <div key={key} className="contents">
              <dt>{M.score.labels[key]}</dt>
              <dd>{meaning(key)}</dd>
            </div>
          ))}
        </dl>
        <p className="small">
          {hasVerdict || detection || keys.includes('dice') || keys.includes('miou')
            ? M.score.caution
            : M.score.cautionLabels}
        </p>
      </div>
    </Fold>
  );
}

/** 학습 한 번(또는 후보 하나)의 곡선 그림들 */
export function SeriesCurves({
  series,
  hideSingleFit = false,
}: {
  series: CurveSeries;
  hideSingleFit?: boolean;
}) {
  const points = [...series.points].sort((a, b) => a.epoch - b.epoch);
  if (series.method === 'single_fit')
    return hideSingleFit ? null : <p className="small muted curves-note">{M.singleFit}</p>;
  if (series.method === 'not_recorded')
    return <p className="small muted curves-note">{M.notRecorded}</p>;
  if (!points.length)
    return (
      <p className="small muted curves-note" role="status">
        {series.state === 'queued' ? M.queued : active(series) ? M.waiting : M.empty}
      </p>
    );
  const epochs = points.map((p) => p.epoch);
  const kept = series.state === 'done' ? (series.keptEpoch ?? null) : null;
  const common = {
    xLabel: M.epochAxis,
    epochs,
    xMax: active(series) ? (series.totalEpochs ?? null) : null,
    kept,
    keptLabel: M.kept,
    noValue: M.noValue,
    readout: M.readout,
    tableToggle: M.tableToggle,
  };
  const loss = present(
    has(points, 'trainLoss') && {
      key: 'trainLoss',
      label: M.loss.train,
      values: valuesOf(points, 'trainLoss'),
      ...styleAt(0),
    },
    has(points, 'valLoss') && {
      key: 'valLoss',
      label: M.loss.val,
      values: valuesOf(points, 'valLoss'),
      ...styleAt(1),
    },
  );
  const scoreKeys = SCORE_KEYS.filter((k) => has(points, k)).slice(0, STYLES.length);
  const scores: CurveLine[] = scoreKeys.map((k, i) => ({
    key: k,
    label: M.score.labels[k],
    values: valuesOf(points, k),
    ...styleAt(i),
    // 재현율은 찾은 비율이므로 올려 쓰지 않는다
    ...(k === 'recall' ? { format: (v: number) => foundText(v, 1) } : {}),
  }));
  const verdict = present(
    has(points, 'missed') && {
      key: 'missed',
      label: M.verdicts.missed,
      values: valuesOf(points, 'missed'),
      tone: 'fail',
      marker: 'square',
    },
    has(points, 'rejected') && {
      key: 'rejected',
      label: M.verdicts.rejected,
      values: valuesOf(points, 'rejected'),
      tone: 'neutral',
      marker: 'circle',
      dashed: true,
    },
  );
  // 검증 사진 수는 검증한 마지막 회차의 것 (엔진은 몇 회차마다만 검증할 수 있다)
  const counted = [...points].reverse().find((p) => typeof p.defects === 'number');
  const defects = counted?.defects ?? null;
  const goods = counted?.goods ?? null;
  const verdictMax = Math.max(
    1,
    defects ?? 0,
    goods ?? 0,
    ...verdict.flatMap((l) => l.values.map((v) => v ?? 0)),
  );
  const ended = M.endedEarly(series.state);
  // 검증한 회차: 점수나 검증 사진 판정이 있는 회차
  const validated = points.filter(
    (p) =>
      SCORE_KEYS.some((k) => typeof p[k] === 'number') ||
      typeof p.missed === 'number' ||
      typeof p.rejected === 'number',
  );
  const lastValidated = validated.at(-1);
  return (
    <div className="stack-sm">
      <p className="curves-meta">
        <span data-testid="curve-progress">{M.progress(points.length, series.totalEpochs)}</span>
        {kept !== null && <span>{M.keptNote(kept)}</span>}
        {ended && <span>{ended}</span>}
        {series.state === 'done' &&
          series.totalEpochs != null &&
          points.length < series.totalEpochs && <span>{M.partialRecord}</span>}
        {active(series) && <span>{M.live}</span>}
      </p>
      <div className="curves-grid">
        {loss.length > 0 && (
          <CurveChart
            {...common}
            title={M.loss.title}
            unit={M.loss.unit}
            lines={loss}
            format={trim}
            tickFormat={lossTick}
            sliderLabel={M.sliderLabel(M.loss.title)}
            tableCaption={M.tableCaption(M.loss.title)}
          />
        )}
        {scores.length > 0 && (
          <CurveChart
            {...common}
            title={M.score.title}
            unit={M.score.unit}
            lines={scores}
            yDomain={[0, 1]}
            format={scorePercentText}
            sliderLabel={M.sliderLabel(M.score.title)}
            tableCaption={M.tableCaption(M.score.title)}
          />
        )}
        {verdict.length > 0 && (
          <CurveChart
            {...common}
            title={M.verdicts.title}
            unit={M.verdicts.unit}
            lines={verdict}
            yDomain={[0, verdictMax]}
            integer
            format={count}
            sliderLabel={M.sliderLabel(M.verdicts.title)}
            tableCaption={M.tableCaption(M.verdicts.title)}
          />
        )}
      </div>
      {lastValidated && validated.length < points.length && (
        <p className="small muted">
          {M.sparseValidation(validated.length, points.length, lastValidated.epoch)}
        </p>
      )}
      {counted && defects !== null && goods !== null && (
        <p className="small muted">{M.verdicts.basis(counted.epoch, defects, goods)}</p>
      )}
      {scores.length > 0 && <ScoreGuide keys={scoreKeys} hasVerdict={verdict.length > 0} />}
      {(scores.length > 0 || verdict.length > 0) && (
        <p className="small muted">{M.validationOnly}</p>
      )}
    </div>
  );
}

/** 중지된 첫 자동 학습도 이미 끝난 후보의 검증 기록은 남을 수 있습니다. */
function SingleFitValidation({ projectId, jobId }: { projectId: string; jobId: string }) {
  const [open, setOpen] = useState(false);
  const models = useModels(projectId, open);
  const model = models.data?.items.find((m) => m.id === jobId);
  const again = model?.evaluationRequired;
  const summary = metricLine('val', model?.metrics.val ?? null);
  return (
    <details className="adv" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{M.singleValidation}</summary>
      <div className="body">
        {open &&
          (models.isFetching ? (
            <p role="status" className="small muted">
              {actions.loading}
            </p>
          ) : models.isError ? (
            <ErrorBlock message={models.error.message} onRetry={() => void models.refetch()} />
          ) : again ? (
            <p className="small">
              <strong>{record.reevaluateFirst(again)}.</strong> {record.reevaluateWhy(again)}
            </p>
          ) : summary ? (
            <div className="stack-sm">
              <p>{summary}</p>
              {model?.metrics.val?.missed != null && (
                <p className="small muted">{training.candidateBasis()}</p>
              )}
              <p className="small muted">{M.validationBasis}</p>
            </div>
          ) : (
            <p className="small muted">{M.noValidation}</p>
          ))}
      </div>
    </details>
  );
}

/**
 * 학습 한 번의 곡선. 후보 시험이면 후보를 고른다 (처음에는 고른 모델, 없으면 진행 중인 후보).
 * live이면 진행 중인 동안 몇 초마다 새 회차를 더한다.
 */
export function TrainingCurvesView({
  projectId,
  runId,
  live = false,
  completedJobId,
  showValidation = false,
  hideSingleFit = false,
}: {
  projectId: string;
  runId: string | null | undefined;
  live?: boolean;
  completedJobId?: string;
  showValidation?: boolean;
  hideSingleFit?: boolean;
}) {
  const insight = useHasTrainingInsight();
  const curves = useTrainingCurves(projectId, runId, live);
  const [pick, setPick] = useState<string | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  // 작업 상태와 곡선의 새로 고침 주기가 다릅니다. 완료한 작업의 늦은 곡선으로 진행 중이라고 표시하지 않습니다.
  const series = (curves.data?.series ?? []).map((s) =>
    s.jobId === completedJobId && active(s) ? { ...s, state: 'done' as const } : s,
  );
  useEffect(() => setPick(null), [runId]);
  if (!insight || !runId) return null;
  const group = { ref: panel, role: 'group', 'aria-label': M.title, tabIndex: -1 };
  if (curves.isError)
    return (
      <div {...group}>
        <div className="row" role="alert">
          <p className="small form-error">
            {curves.error instanceof ApiError && curves.error.code !== 'not_found'
              ? curves.error.message
              : M.loadFailed}
          </p>
          <Button
            size="sm"
            disabled={curves.isFetching}
            onClick={() => {
              panel.current?.focus({ preventScroll: true });
              void curves.refetch();
            }}
          >
            {actions.retry}
          </Button>
        </div>
      </div>
    );
  if (!curves.data || !series.length)
    return hideSingleFit ? null : (
      <div {...group}>
        <p role="status" className="small muted">
          {curves.data ? M.empty : M.title + ' …'}
        </p>
      </div>
    );
  // 한 번에 맞추는 방식도 서버가 자료를 준비할 때는 회차 여부를 모릅니다.
  // 실제 기록이 오기 전에는 곡선이 나타날 것이라고 예고하지 않습니다.
  if (hideSingleFit && !series.some((s) => s.points.length > 0)) return null;
  const fallback = series.find((s) => s.selected) ?? series.find(active) ?? series.at(-1);
  const shown = series.find((s) => s.jobId === pick) ?? (fallback as CurveSeries);
  return (
    <div {...group} className="stack-sm curves-panel" data-testid="training-curves">
      {series.length > 1 && (
        <div className="curves-pickers">
          <div className="field">
            <label htmlFor={`curve-candidate-${runId}`}>{M.candidatePick}</label>
            <select
              id={`curve-candidate-${runId}`}
              className="select"
              value={shown.jobId}
              onChange={(e) => setPick(e.target.value)}
            >
              {series.map((s, i) => (
                <option key={s.jobId} value={s.jobId}>
                  {M.candidate(s.candidate ?? i + 1, Boolean(s.selected))}
                  {s.state && s.state !== 'done' ? ` · ${S.history.states[s.state] ?? ''}` : ''}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}
      <SeriesCurves key={shown.jobId} series={shown} hideSingleFit={hideSingleFit} />
      {showValidation && shown.method === 'single_fit' && shown.state === 'done' && (
        <SingleFitValidation key={'val-' + shown.jobId} projectId={projectId} jobId={shown.jobId} />
      )}
    </div>
  );
}

/** 만들기 화면의 학습 곡선 칸: 학습 기록에서 하나를 골라 곡선을 본다. 끝난 학습의 곡선도 그대로 남는다. */
export function TrainingCurvesSection({ projectId }: { projectId: string }) {
  const insight = useHasTrainingInsight();
  const history = useTrainingHistory(projectId, insight);
  const runs = (history.data ?? []).filter((r) => r.state !== 'queued');
  const [runId, setRunId] = useState<string | null>(null);
  const [folded, setFolded] = useState<boolean | null>(null);
  const chosen = runs.find((r) => r.id === runId) ?? runs[0];
  // 이 프로젝트에서 시작한 학습이 없으면 칸을 두지 않는다 (모델마다의 곡선은 모델 목록에서 본다)
  const live = chosen?.state === 'running' || chosen?.state === 'stopping';
  const curves = useTrainingCurves(projectId, insight ? chosen?.id : null, live);
  if (!insight || (!chosen && !history.newer && !history.older)) return null;
  // 하나뿐인 학습에 회차 기록이 없으면 빈 칸을 두지 않는다. 다른 학습이 있으면 고를 수 있게 남긴다.
  const drawn = curves.data?.series.some((s) => s.points.length > 0);
  const nothing =
    curves.data && !drawn && !curves.data.series.some((s) => s.method === 'single_fit');
  if (nothing && !live && runs.length === 1 && !history.newer && !history.older) return null;
  // 최근 학습에 그릴 곡선이 없으면 칸을 펼쳐 두지 않고 접는다. 다른 학습의 곡선과 저장된 검증 결과는 접기 안에 있다.
  // 한 번 정한 모양은 안에서 다른 학습을 골라도 바꾸지 않는다. 답을 받기 전에는 칸을 그리지 않는다.
  if (folded === null) {
    if (drawn || curves.isError || (history.data && !chosen)) setFolded(false);
    else if (curves.data && !live) setFolded(true);
    return null;
  }
  const body = (
    <>
      <p className="small muted">{M.lead}</p>
      <TrainingPages history={history} />
      {history.isError || !history.data ? null : !chosen ? (
        <p className="small muted">{S.history.noCurves}</p>
      ) : (
        <>
          <div className="curves-pickers">
            <div className="field">
              <label htmlFor="curve-run">{M.runPick}</label>
              <select
                id="curve-run"
                className="select"
                value={chosen.id}
                onChange={(e) => setRunId(e.target.value)}
              >
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {M.runOption(
                      S.history.number(trainingRunNumber(r.id)),
                      formatDateTime(r.createdAt) ?? S.history.unknown,
                      S.history.kinds[r.kind],
                      S.history.states[r.state ?? ''] ?? S.history.unknown,
                    )}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <TrainingCurvesView projectId={projectId} runId={chosen.id} showValidation live={live} />
        </>
      )}
    </>
  );
  return folded ? (
    <Fold summary={M.noneLatest} className="curves-panel">
      <div className="stack-sm">{body}</div>
    </Fold>
  ) : (
    <Card pad className="stack-sm curves-panel" aria-labelledby="training-curves-title">
      <h2 id="training-curves-title" className="h4">
        {M.title}
      </h2>
      {body}
    </Card>
  );
}

/** 모델 목록의 기록 칸: 이 모델을 만든 학습의 곡선 (펼칠 때만 읽는다) */
export function ModelCurves({ projectId, modelId }: { projectId: string; modelId: string }) {
  const insight = useHasTrainingInsight();
  const [open, setOpen] = useState(false);
  if (!insight) return null;
  return (
    <details
      className="adv"
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>{M.modelTitle}</summary>
      <div className="body">
        {open && <TrainingCurvesView projectId={projectId} runId={modelId} />}
      </div>
    </details>
  );
}
