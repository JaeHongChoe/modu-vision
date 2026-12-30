import { useResultBasis } from './useResultBasis';
import { StoredEvidenceNotice } from './StoredEvidenceNotice';
import { JudgeError } from './JudgeError';
import { AskLabelButton, RequestNote, useCanAsk, useLabelRequests } from '../access/LabelRequest';
import type { LabelRequestView } from '../../api/labelRequests';
import { useEffect, useRef, useState, type ComponentProps } from 'react';
import {
  useCapabilities,
  useEvaluationCharts,
  useJudgePhoto,
  useResolveWrongPhoto,
  useTestSamples,
  type Project,
  type Results,
  type WrongAction,
  type WrongPhoto,
  type Photo,
} from '../../api';
import { Link } from 'react-router-dom';
import { ApplyBar, ModelRecords } from './ApplyBar';
import { Fold } from '../../components/Fold';
import { result2 as R2 } from '../../messages.result2';
import { ReviewEstimate } from './RoutingForecast';
import { isLegacyModel, TrainingHistoryNote, useTrainingHistory } from './ModelRecord';
import { useResultModel, useNamedModel } from './useResultModel';
import { record } from '../../messages.record';
import { PassEvidencePanel } from './PassEvidence';
import { DenseReadingView } from './DenseReading';
import { chartPhotos, PhotoSet, ThresholdPreviewCard } from './ThresholdPreview';
import { evalCharts as EC } from '../../messages.evalcharts';
import { weak as W } from '../../messages.weak';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import {
  ExplanationControls,
  ExplanationThumb,
  HeatmapImage,
  useExplanation,
  useExplanationAvailable,
  useMapSwitch,
} from '../../components/HeatmapOverlay';
import { PhotoMarks } from '../../components/PhotoView';
import { explanation as X } from '../../messages.explanation';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PhotoView } from '../../components/PhotoView';
import { ScoreBlock } from '../../components/ScoreBlock';
import { Pill, Tag } from '../../components/Tag';
import { VerdictBadge } from '../../components/VerdictBadge';
import { labelTone } from '../../domain/dataset';
import { mapStartsOn } from '../../domain/explanation';
import { canTrain } from '../../domain/resumeStep';
import { inspectionTask } from '../../domain/tasks';
import { groupWrong, wrongKind } from '../../domain/wrong';
import { classReview } from '../../messages.routing';
import { folderPassHeld } from '../../domain/passEvidence';
import { region } from '../../messages.region';
import { useRoutingForecast } from '../../api/routingForecast';
import { usePageTitle } from '../../usePageTitle';
import { OrientedJudgmentView, OrientedMetricsCard } from './OrientedViews';
import { applyBar as AB } from '../../messages.review';
import type { JudgeResult, Mark } from '../../api/types';
import { JudgmentNotice, JudgmentPhoto } from './JudgmentPhoto';
import { common, lightbox as LB, result as M, app, detection as D } from '../../messages';
import { DecisionStrip, type Missed } from './DecisionStrip';
import { decisionVerdict } from '../../domain/resultDecision';
import { inspectionBlock, pretrainedForbids, serverTrialOnly } from '../../domain/nextStep';
import { DetectionMistakeGrid } from './DetectionMistakeGrid';

interface ReviewProps {
  project: Project;
  results: Results;
}

export function ReviewView({ project, results: R }: ReviewProps) {
  const task = inspectionTask(project);
  const forecast = useRoutingForecast(project.id, project.activeModelId ?? project.latestModelId);
  const { items, usedId, choice, pinned } = useResultModel(project);
  const model = R.detection ? undefined : items.find((m) => m.id === usedId && !isLegacyModel(m));
  const history = useTrainingHistory(project.id, model);
  const showHistory =
    history.known &&
    !!(history.changed || history.latest || history.failed || history.changesFailed);
  const regionChanged = Boolean(forecast.data?.regionMismatch || forecast.data?.regionHold);
  const areaScope =
    forecast.isFetching || forecast.isError || regionChanged
      ? region.status.originalScope(forecast.data)
      : forecast.data?.evaluationOrientation
        ? record.earlierRecord
        : undefined;
  const original = showHistory
    ? areaScope === region.status.originalMiss
      ? record.originalAreaAndLabels
      : record.originalLabels
    : areaScope;
  usePageTitle(app.steps.result, project.name);
  const resolve = useResolveWrongPhoto(project.id);
  const samples = useTestSamples(project.id, !pinned);
  const judge = useJudgePhoto(project.id, choice);
  const judgeBox = useRef<HTMLDivElement>(null);
  const caps = useCapabilities();
  const charts = useEvaluationCharts(project.id, usedId);
  const sorting =
    project.classificationMode === 'sorting' ||
    (!project.classificationMode && charts.data?.previewUnavailable === 'no_normal_label');
  const [cellPhotos, setCellPhotos] = useState<ComponentProps<typeof PhotoSet>['opened']>(null);
  // 혼동 행렬의 칸 사진: 서버가 같은 행렬(이름표·칸 수)에 사진을 붙여 줄 때만 칸을 누를 수 있다.
  const cellSource =
    charts.data?.confusion &&
    R.confusion &&
    charts.data.confusion.labels.join('\u0000') === R.confusion.labels.join('\u0000') &&
    charts.data.confusion.cells.every((row, i) =>
      row.every((c, j) => c.count === R.confusion?.cells[i]?.[j]),
    )
      ? charts.data
      : null;
  // 그림과 표에서 연 사진에도 아래 목록과 같은 불량 위치를 표시한다.
  const marks = new Map(
    [...R.wrong, ...(R.detection?.mistakes ?? [])].map((row) => [row.photo.id, row.marks]),
  );
  const marksOf = (id: string) => marks.get(id) ?? [];
  const judgedUrl = judge.data?.photo.url;
  useEffect(() => {
    if (R.detection && judge.data)
      judgeBox.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
  }, [judge.data, R.detection]);
  useEffect(() => {
    if (judgedUrl?.startsWith('blob:')) return () => URL.revokeObjectURL(judgedUrl);
  }, [judgedUrl]);

  // 자동 합격의 근거: 결과 응답의 값(지금 목표로 판단)을 쓰고, 없으면 프로젝트의 값을 쓴다.
  const evidence = R.passEvidence ?? (R.detection ? null : (project.passEvidence ?? null));

  // 놓친 불량: 검출은 사진마다 센 놓친 박스 수, 양품/불량 분류는 불량을 양품으로 본 사진 수.
  // 양품 이름표가 아직 없으면 오판정을 가를 수 없으므로 자동 합격 근거의 놓친 불량 수를 쓴다(첫 문장의 미검과 같은 검증).
  // 검출은 서버의 검증 재현율(정답 박스 기준)이 있으면 그 놓친 수를 쓴다 (오판정 사진 목록은 일부만 온다).
  const basis = useResultBasis(project, {
    split: R.evaluationFacts?.split ?? R.cohort ?? R.detection?.split ?? R.dense?.split,
    total: R.evaluationFacts?.total ?? R.tally?.total ?? R.detection?.totalPhotos,
    classification: project.task === 'goodbad' || project.task === 'kinds',
    sorting,
  });
  const legacyMissedDefects = R.dense?.object
    ? R.dense.object.total - R.dense.object.hit
    : R.detection
      ? R.detection.mistakes.reduce((n, m) => n + m.missed, 0)
      : task === 'goodbad' && project.normalLabel
        ? (groupWrong(R.wrong, project.normalLabel).find((g) => g.kind === 'missed')?.items
            .length ?? 0)
        : task === 'goodbad' && evidence?.misses != null
          ? // 현장 확인의 놓침은 검증 사진의 놓침이 아니다 (현장 근거가 있으면 검증 몫만)
            (evidence.validation?.misses ?? (evidence.field ? undefined : evidence.misses))
          : undefined;
  const held = folderPassHeld(evidence, project.activeModelId);
  const missedNow =
    R.dense?.next === 'boxLimit'
      ? undefined
      : R.evaluationFacts === undefined
        ? legacyMissedDefects
        : R.evaluationFacts?.missed;
  const verdict = decisionVerdict({
    forbidden: inspectionBlock(R.dense ?? null) !== null || pretrainedForbids(R.dense ?? null),
    missed: missedNow,
    held,
    noDefects: R.evaluationFacts?.defects === 0,
  });
  const classErrors = R.evaluationFacts?.misclassifiedDefects;
  const canShowErrors =
    !!classErrors && R.wrong.some((photo) => wrongKind(photo, project.normalLabel) === 'missed');
  const labelReview = forecast.labelReview ?? model?.modelUse;
  const waiting = forecast.labelReview === undefined && !labelReview && forecast.isFetching;
  // 이름표 단추만 지난 답을 쓴다. 문장과 색은 지금의 답만 따른다: 읽지 못했거나 확인 중이면 아무 말도 하지 않는다 (V5).
  const present =
    forecast.isError || forecast.isFetching ? null : (forecast.data?.modelUse ?? model?.modelUse);
  const wrongClasses = present?.wrongClasses ?? [];
  const passed = present?.code === 'usable';
  const headline = `${R.headline.before}${R.headline.highlight}${R.headline.after}`;
  const facts = (
    <>
      <ul className="facts">
        {R.facts.map((f) => (
          // 쓸 수 없거나 판단할 수 없는 모델의 옛 수치를 합격 색으로 보이지 않는다
          <li key={f.text} className={f.tone === 'ok' && !passed ? undefined : f.tone}>
            {f.text}
          </li>
        ))}
      </ul>
      <div className="advice">{R.advice}</div>
    </>
  );

  return (
    <section className="screen">
      <DecisionStrip
        project={project}
        verdict={verdict}
        holdReason={evidence?.reason}
        headline={sorting ? headline : undefined}
        missed={decisionMissed(R, missedNow)}
        summary={R.evaluationFacts || R.dense || R.detection ? undefined : headline}
        basis={basis}
        errorsLink={canShowErrors ? '#wrong-good' : undefined}
        boxLimit={R.dense?.next === 'boxLimit'}
        trialOnly={serverTrialOnly(R.dense)}
        passCard={!pinned && !sorting && !!evidence}
        outdated={!!R.evaluationRequired && !R.currentEvaluation}
        pretraining={R.dense?.pretrained}
        pretrained={
          pretrainedForbids(R.dense ?? null) && inspectionBlock(R.dense ?? null) !== 'recall'
        }
        actions={
          <ApplyBar
            sorting={sorting}
            projectId={project.id}
            missed={missedNow}
            reading={R.dense ?? null}
            outdated={!!R.evaluationRequired}
          />
        }
      />

      {!pinned && !sorting && evidence && (
        <PassEvidencePanel
          project={project}
          evidence={evidence}
          designationBlocked={
            R.dense?.pretrained === 'unsupported'
              ? W.unsupported + ' ' + W.supportedAlternative
              : undefined
          }
        />
      )}
      {!sorting && <StoredEvidenceNotice project={project} />}
      {/* 변경 내역을 늦게 받아도 바로 위의 판정과 근거 보기 단추가 밀리지 않도록 합니다. */}
      {model && showHistory && !regionChanged && (
        <TrainingHistoryNote model={model} history={history} anomaly={project.task === 'anomaly'} />
      )}
      {wrongClasses.length > 0 && (
        <p className="warn-text">
          모델이 ‘{wrongClasses.join('’, ‘')}’ 사진을 모두 잘못 분류했습니다.{' '}
          {canTrain(project)
            ? '이름표를 바꾸지 말고 모델을 다시 학습하십시오.'
            : '담당자가 모델을 다시 학습해야 합니다.'}
        </p>
      )}

      {/* 놓치거나 잘못 검출한 사진이 없으면 빈 카드를 두지 않는다: 위의 결론과 표가 이미 말한다. */}
      {R.detection && (R.detection.mistakes.length > 0 || !!R.unreadResults?.length) && (
        // 검출의 오판정 사진은 본문 폭 전체의 격자로 둔다 (좁은 왼쪽 열에 쌓으면 화면이 끝없이 길어진다)
        <DetectionMistakeGrid
          projectId={project.id}
          mistakes={R.detection.mistakes}
          currentLabels={Boolean(R.detection.currentLabels)}
          oriented={Boolean(R.detection.oriented)}
          partial={R.unreadResults?.includes('training')}
        />
      )}

      <div className={R.detection && !R.detection.oriented ? 's4-grid is-tester-only' : 's4-grid'}>
        {R.detection ? (
          R.detection.oriented ? (
            <div className="stack">
              <OrientedMetricsCard split={R.detection.split} metrics={R.detection.oriented} />
            </div>
          ) : null
        ) : (
          <div>
            <WrongList
              wrongClasses={wrongClasses}
              checking={!sorting && waiting}
              missingErrors={!!classErrors && !R.wrong.length}
              partial={R.unreadResults?.includes('training')}
              original={original}
              wrong={R.wrong}
              task={task}
              sorting={sorting || task === 'kinds'}
              normalLabel={sorting ? null : project.normalLabel}
              projectId={project.id}
              busy={resolve.isPending}
              canEdit={!pinned && (project.access?.actions.includes('label') ?? true)}
              issue={
                resolve.error && resolve.variables
                  ? { id: resolve.variables.wrongId, message: resolve.error.message }
                  : null
              }
              onAction={(w, action) =>
                resolve.mutate({
                  wrongId: w.id,
                  action,
                  correction: w.correction && {
                    ...w.correction,
                    expectedNormal: project.normalLabel === w.correction.label,
                  },
                })
              }
            />
          </div>
        )}

        {!pinned && (
          <Card pad className="tester">
            <h2>{M.tester}</h2>
            <DropZone
              id="testdrop"
              onFiles={(files) => files[0] && judge.mutate({ file: files[0] })}
            >
              <p>
                <b>{M.testerDrop}</b>
              </p>
              <p className="muted small">{M.testerNote}</p>
              {caps.readFiles && (
                <Button
                  size="sm"
                  disabled={judge.isPending}
                  onClick={() =>
                    void pickFiles({ directory: false }).then(
                      (files) => files[0] && judge.mutate({ file: files[0] }),
                    )
                  }
                >
                  {M.testerPick}
                </Button>
              )}
            </DropZone>
            {samples.data && samples.data.length > 0 && (
              <div>
                <span className="small muted">{M.orSample}</span>
                <div className="samples">
                  {samples.data?.map((p, i) => (
                    <button
                      type="button"
                      key={p.id}
                      aria-label={M.sampleAria(i + 1)}
                      onClick={() => judge.mutate({ sampleId: p.id })}
                    >
                      <img src={p.url} alt="" className="fill-cover" />
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div id="testres" aria-live="polite" ref={judgeBox}>
              {judge.isPending && (
                <div className="result">
                  <div className="ph ph-pending" />
                  <div>
                    <b>{M.judging}</b>
                  </div>
                </div>
              )}
              <JudgeError projectId={project.id} judge={judge} />
              {!judge.isPending && judge.data && (
                <div
                  className={`result tone-${judge.data.tone}${R.detection ? ' detection-judgment' : ''}`}
                >
                  {!R.detection && (
                    <JudgmentPhoto
                      key={judge.data.photo.url}
                      judged={judge.data}
                      trial={judge.data.trial ?? !project.activeModelId}
                    />
                  )}
                  <div>
                    <VerdictBadge
                      tone={judge.data.tone}
                      trial={judge.data.trial ?? !project.activeModelId}
                    >
                      {judge.data.verdict}
                    </VerdictBadge>
                    <p className="small muted judged-name">{judge.data.photo.file}</p>
                    <p className="judge-reason">{judge.data.reason}</p>
                    <JudgmentNotice
                      judged={judge.data}
                      project={project}
                      blocked={verdict === 'improve'}
                    />
                    {judge.data.seconds !== null && (
                      <p className="small muted">
                        {M.seconds(judge.data.seconds, judge.data.roundTrip)}
                      </p>
                    )}
                  </div>
                  {R.detection && (
                    <DetectionPhoto
                      key={judge.data.photo.url}
                      judged={judge.data}
                      trial={judge.data.trial ?? !project.activeModelId}
                    />
                  )}
                  {judge.data.oriented && (
                    <OrientedJudgmentView
                      projectId={project.id}
                      judged={judge.data}
                      input={judge.variables ?? null}
                    />
                  )}
                </div>
              )}
            </div>
          </Card>
        )}
      </div>

      {!pinned && (
        <ThresholdPreviewCard
          project={project}
          marksOf={marksOf}
          trainingRecord={
            !!R.currentEvaluation ||
            R.evaluationRequired?.status === 'inputs' ||
            R.evaluationRequired?.status === 'files'
          }
          testFacts={R.evaluationFacts?.split === 'test' ? R.evaluationFacts : undefined}
          decided={{
            missed: missedNow,
            misclassifiedDefects: classErrors,
            missedLocations: R.evaluationFacts?.missedLocations,
          }}
          partial={R.unreadResults?.includes('training')}
        />
      )}
      <Fold
        className="result-figures"
        summary={R.dense || R.detection ? W.detailSummary : R2.decision.folds.before}
      >
        <div className="stack">
          <p className="lead">
            {R.detection && R.unreadResults?.includes('training') && M.readableOnly}
            {original && <>{original} · </>}
            {headline}
          </p>
          {model?.trainingOptions?.temperatureAtBound === true && (
            <p role="note">{M.temperatureAtBound}</p>
          )}
          {R.dense && <DenseReadingView reading={R.dense} unit={W.unit.detection} />}
          {R.dense && R.dense.next !== 'boxLimit' && (
            <p className="small muted">{W.readingGuide}</p>
          )}
          {/* 검증 점수만으로 선별한 사진 수는 판정 기준을 적용한 결과와 분리합니다. */}
          {R.detection?.sortingSummary && <p>{R.detection.sortingSummary}</p>}
          {facts}
          {!R.detection && (
            <ScoreBlock
              results={R}
              scope={record.originalAreaAndLabels}
              onCell={
                cellSource
                  ? (i, j) => {
                      const cell = cellSource.confusion!.cells[i]![j]!;
                      const labels = cellSource.confusion!.labels;
                      setCellPhotos({
                        title: EC.confusionCaption(labels[i] ?? '', labels[j] ?? ''),
                        photos: chartPhotos(cellSource, cell.photoIds),
                      });
                    }
                  : undefined
              }
              openable={(i, j) =>
                Boolean(
                  cellSource?.confusion?.cells[i]?.[j]?.photoIds.some(
                    (id) => cellSource.photos[id],
                  ),
                )
              }
            />
          )}
          {!R.detection && (
            <div className="detail-metrics">
              <div className="metrics">
                {R.metrics.map((m) => (
                  <div key={m.term}>
                    <b>{m.value}</b>
                    <span>
                      {m.description}
                      <br />
                      <span className="muted">({m.term})</span>
                    </span>
                  </div>
                ))}
              </div>
              {!R.confusion && R.metricsNote && <p className="small muted">{R.metricsNote}</p>}
            </div>
          )}
          {!sorting && <ReviewEstimate project={project} />}
        </div>
      </Fold>
      <PhotoSet opened={cellPhotos} marksOf={marksOf} onClose={() => setCellPhotos(null)} />
      <ModelRecords project={project} />
    </section>
  );
}

/** 겹치는 후보도 전부 보인다. 고른 박스만 맨 위에 실선으로 그리고 이름과 확신도는 사진 밖에 둔다. */
function DetectionPhoto({ judged, trial }: { judged: JudgeResult; trial: boolean }) {
  const [selected, setSelected] = useState<number | null>(null);
  const { marks } = judged;
  const overlay: Mark[] = marks.flatMap((mark, index) =>
    index === selected
      ? []
      : [
          {
            ...mark,
            label: undefined,
            dashed: selected !== null || mark.dashed,
          },
        ],
  );
  if (selected !== null && marks[selected]) {
    overlay.push({
      ...marks[selected],
      tone: 'accent',
      dashed: false,
      pattern: undefined,
      label: undefined,
    });
  }
  return (
    <>
      <JudgmentPhoto
        judged={judged}
        trial={trial}
        marks={overlay}
        fullImage
        selection={selected === null ? undefined : marks[selected]?.label}
      />
      {marks.length > 0 && (
        <div className="detection-candidates">
          {marks.length > 1 && <p className="small muted">{D.candidateSelection}</p>}
          <ul aria-label={D.candidateList}>
            {marks.map((mark, index) => (
              <li key={index}>
                {marks.length === 1 ? (
                  <span className="photo-box-caption">{mark.label}</span>
                ) : (
                  <Button
                    size="sm"
                    aria-pressed={selected === index}
                    onClick={() => setSelected(selected === index ? null : index)}
                  >
                    <b className="num">{index + 1}</b>{' '}
                    <span className="photo-box-caption">{mark.label}</span>
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

const WRONG_PAGE = 24;

/** 오판정 사진: 놓친 불량 → 과검출 → 그 밖 순서. 사진을 누르면 크게 본다. */
function WrongList({
  wrongClasses,
  checking,
  missingErrors,
  partial = false,
  original,
  wrong,
  task,
  sorting,
  normalLabel,
  projectId,
  busy,
  canEdit,
  issue,
  onAction,
}: {
  wrongClasses: string[];
  checking: boolean;
  canEdit: boolean;
  missingErrors: boolean;
  partial?: boolean;
  issue: { id: string; message: string } | null;
  original?: string;
  wrong: WrongPhoto[];
  task: Project['task'];
  sorting: boolean;
  normalLabel: string | null;
  projectId: string;
  busy: boolean;
  onAction: (w: WrongPhoto, a: WrongAction) => void;
}) {
  const groups = groupWrong(wrong, normalLabel);
  const flat = groups.flatMap((g) => g.items);
  const { latest } = useLabelRequests(projectId);
  const pinned = useNamedModel();
  const canAsk = useCanAsk(projectId) && !pinned;
  const [zoom, setZoom] = useState<number | null>(null);
  const [shown, setShown] = useState(WRONG_PAGE);
  // 모델이 본 곳: 목록에서도 크게 보기에서도 꺼 두고 사람이 켤 때만 보인다. 판정·점수·순서와 무관하다.
  const keepsMap = (w: WrongPhoto) =>
    mapStartsOn(w.ai.label, [normalLabel], sorting, w.answeredGood);
  const [listMaps, setListMaps] = useState(false);
  const [opacity, setOpacity] = useState(100);
  const zoomed = zoom !== null ? flat[zoom] : undefined;
  const [zoomMap, setZoomMap] = useMapSwitch(zoomed?.id, zoomed !== undefined && keepsMap(zoomed));
  const explained = useExplanationAvailable(flat.find((w) => w.explanationUrl)?.explanationUrl);
  const map = useExplanation(zoomed?.explanationUrl, zoomMap && zoomed !== undefined);
  const mapUrl = zoomMap && map.data?.available ? (map.data.mapUrl ?? null) : null;
  let index = 0;
  return (
    <>
      <h2>
        {original && <>{original} · </>}
        {M.wrongTitle}{' '}
        {!(partial && !wrong.length) && (
          <span className="count">{common.photoCount(wrong.length)}</span>
        )}
      </h2>
      {partial ? (
        <p className="warn-text section-lead">{M.wrongPartial(wrong.length)}</p>
      ) : missingErrors ? (
        <p className="warn-text section-lead">{classReview.unavailable}</p>
      ) : wrong.length === 0 ? (
        <p className="muted section-lead">{original ? M.noWrongOriginal(original) : M.noWrong}</p>
      ) : (
        <p className="muted section-lead">{M.wrongLead}</p>
      )}
      {task === 'goodbad' && !normalLabel && wrong.length > 0 && (
        <p className="small wrong-note">
          {M.setNormalForOrder}{' '}
          <Link to={`/p/${projectId}/data`} className="link">
            {M.setNormalLink}
          </Link>
        </p>
      )}
      {explained && wrong.length > 0 && (
        <div className="row explanation-list-toggle">
          <label className="check small">
            <input
              type="checkbox"
              checked={listMaps}
              onChange={(e) => setListMaps(e.target.checked)}
            />
            {X.listToggle}
          </label>
          <span className="small muted">{X.note}</span>
          {(!sorting || flat.some((w) => w.explanationUrl && w.answeredGood)) && (
            <span className="small muted">{X.listSkipsGood}</span>
          )}
        </div>
      )}
      {groups.map((g) => (
        <section
          key={g.kind}
          id={g.kind === 'missed' ? 'wrong-good' : undefined}
          tabIndex={g.kind === 'missed' ? -1 : undefined}
          className={`wrong-group ${g.kind}`}
          aria-label={M.groupTitle[g.kind]}
        >
          {g.kind !== 'other' && (
            <div className="wrong-group-head">
              <h3>
                {M.groupTitle[g.kind]}{' '}
                <span className="count">{common.photoCount(g.items.length)}</span>
              </h3>
              <p className="small muted">{M.groupBody[g.kind]}</p>
            </div>
          )}
          <div className="wrongs">
            {g.items.map((w) => {
              const i = index++;
              if (i >= shown) return null;
              const checkLabel = !wrongClasses.includes(w.truth.label);
              return (
                <WrongCard
                  key={w.id}
                  w={w}
                  projectId={projectId}
                  request={latest.get(w.photo.id)}
                  canAsk={checkLabel && canAsk && w.actions.some((a) => a.action === 'relabel')}
                  missed={g.kind === 'missed'}
                  showMap={listMaps && keepsMap(w)}
                  index={i}
                  normalLabel={normalLabel}
                  checking={checking}
                  busy={busy || checking}
                  onZoom={() => setZoom(i)}
                  canEdit={checkLabel && canEdit}
                  issue={issue?.id === w.id ? issue.message : undefined}
                  onAction={(action) => onAction(w, action)}
                />
              );
            })}
          </div>
        </section>
      ))}
      {flat.length > shown && (
        <div className="bin-more">
          <span className="small muted">{M.wrongShown(shown, flat.length)}</span>
          <Button size="sm" onClick={() => setShown(flat.length)}>
            {M.wrongShowAll(flat.length)}
          </Button>
        </div>
      )}
      {zoom !== null && flat[zoom] && (
        <PhotoLightbox
          photos={flat.map((w) => w.photo)}
          index={zoom}
          onIndex={setZoom}
          onClose={() => setZoom(null)}
          marksOf={(p) => flat.find((w) => w.photo === p)?.marks ?? []}
          {...(explained
            ? {
                controls: (p: Photo) =>
                  flat.find((w) => w.photo === p)?.explanationUrl ? (
                    <ExplanationControls
                      on={zoomMap}
                      onChange={setZoomMap}
                      opacity={opacity}
                      onOpacity={setOpacity}
                      state={map}
                    />
                  ) : null,
                image: (p: Photo) =>
                  mapUrl && zoomed?.photo === p ? (
                    <HeatmapImage
                      src={p.preview ?? p.url}
                      name={p.file}
                      heatmap={mapUrl}
                      opacity={opacity}
                      alt={X.alt}
                      failedText={X.imageFailed}
                      fill
                    />
                  ) : (
                    <PhotoMarks marks={flat.find((w) => w.photo === p)?.marks ?? []} />
                  ),
              }
            : {})}
          caption={(p) => {
            const w = flat.find((x) => x.photo === p);
            if (!w) return null;
            return (
              <span className="vs">
                {M.truth}{' '}
                <Tag small tone={labelTone(normalLabel, w.truth.label)}>
                  {w.truth.label}
                </Tag>{' '}
                → {M.model}{' '}
                <Tag small tone={labelTone(normalLabel, w.ai.label)}>
                  {w.ai.label}
                </Tag>
                {w.confidence > 0 && <> {M.confidenceTail(w.confidence)}</>}
              </span>
            );
          }}
        />
      )}
    </>
  );
}

function WrongCard({
  checking,
  w,
  projectId,
  request,
  canAsk,
  missed,
  showMap,
  index,
  normalLabel,
  busy,
  canEdit,
  issue,
  onZoom,
  onAction,
}: {
  checking: boolean;
  canEdit: boolean;
  issue?: string;
  w: WrongPhoto;
  projectId: string;
  /** 이 사진의 마지막 이름표 확인 요청 */
  request?: LabelRequestView;
  canAsk: boolean;
  /** 모델이 놓친 불량. 양품으로 바로 바꾸는 단추를 두지 않고 다른 사람에게 확인을 맡긴다. */
  missed: boolean;
  /** 목록 사진에 모델이 본 곳을 겹친다 */
  showMap: boolean;
  index: number;
  normalLabel: string | null;
  busy: boolean;
  onZoom: () => void;
  onAction: (a: WrongPhoto['actions'][number]['action']) => void;
}) {
  return (
    <article className={['wrong', w.resolution && !issue && 'fixed'].filter(Boolean).join(' ')}>
      <button
        type="button"
        className="ph ph-zoom"
        aria-label={`${M.wrongAria(index + 1)} · ${LB.zoom(w.photo.file)}`}
        onClick={onZoom}
        data-photo={w.photo.id}
      >
        <PhotoView photo={w.photo} marks={w.marks} />
        {showMap && w.explanationUrl && <ExplanationThumb url={w.explanationUrl} />}
      </button>
      <div className="wrong-copy">
        <button type="button" className="link wrong-file" onClick={onZoom}>
          <span dir="auto">{w.photo.file}</span>
          <span>{M.openWrong}</span>
        </button>
        <div className="vs">
          {w.suspectLabel && <Pill tone="warn">{M.suspect}</Pill>}
          <span>{M.truth}</span>
          <Tag small tone={labelTone(normalLabel, w.truth.label)}>
            {w.truth.label}
          </Tag>
          <span aria-hidden="true">→</span>
          <span>{M.model}</span>
          <Tag small tone={labelTone(normalLabel, w.ai.label)}>
            {w.ai.label}
          </Tag>
          {w.confidence > 0 && <span>{M.confidenceTail(w.confidence)}</span>}
        </div>
        {w.currentLabelNote && <p className="small">{w.currentLabelNote}</p>}
        {request && <RequestNote projectId={projectId} request={request} />}
        {issue && (
          <p className="small wrong-issue" role="alert">
            {issue}
          </p>
        )}
        <div
          className="acts"
          style={checking && !w.resolution ? { visibility: 'hidden' } : undefined}
        >
          {w.resolution ? (
            <Pill>{w.resolution}</Pill>
          ) : request?.state === 'open' ? null : (
            <>
              {!missed &&
                w.actions
                  .filter((a) => canEdit && a.action === 'relabel')
                  .map((a) => (
                    <div className="row" key={a.action}>
                      <Button
                        size="sm"
                        disabled={busy}
                        onClick={() => onAction(a.action)}
                        title={a.label}
                      >
                        {AB.relabelOnly}
                      </Button>
                      <span className="small muted">{a.label}</span>
                    </div>
                  ))}
              {canAsk && (
                <AskLabelButton
                  projectId={projectId}
                  photoId={w.photo.id}
                  suggested={w.ai.label}
                  disabled={busy}
                />
              )}
            </>
          )}
        </div>
      </div>
    </article>
  );
}

/**
 * 카드의 놓친 불량. 어느 유형이든 합격으로 볼 불량 사진(장) 하나이고, 위치를 찾지 못한 불량 사진은 따로 적는다.
 * 서버의 평가 사실이 없는 옛 결과만 위치 수(곳)를 쓴다.
 */
function decisionMissed(R: Results, missed: number | undefined): Missed | null {
  if (R.dense?.next === 'boxLimit' || R.unreadResults?.includes('training')) return null;
  const facts = R.evaluationFacts;
  const object = R.dense?.object;
  if (!facts && object && object.total > 0)
    return { missed: object.total - object.hit, defects: object.total, unit: W.unit.detection };
  if (missed === undefined && !facts) return null;
  return { missed, defects: facts?.defects, locations: facts?.missedLocations };
}
