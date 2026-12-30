import { onlyPeer } from '../../domain/unseen';
import { UnseenComparison } from '../train/UnseenComparison';
import { ModelReading } from '../result/ModelReading';
import { recordedPretraining } from '../../domain/denseReading';
import { usePretrainedNeedsText } from '../../components/PretrainedPath';
import { inspectionNeedsPretrained } from '../../messages.weak';
import * as AlertDialog from '@radix-ui/react-alert-dialog';
import { useId, useRef, useState, type RefObject } from 'react';
import { useDialogReturnFocus } from '../../components/useDialogReturnFocus';
import {
  ApiError,
  useDesignationPreview,
  useModels,
  useProject,
  useSetActiveModel,
  type DesignationPreview,
  type ModelListItem,
  type MetricSummary,
  type EvaluationFacts,
  type ValidationFacts,
} from '../../api';
import {
  changedFilesBesideWarning,
  designationRows,
  differentNormalRole,
  reasonGiven,
} from '../../api/designation';
import { useRelease } from '../../api/release';
import { ConfirmDialog } from '../../components/Dialogs';
import { release } from '../../messages.release';
import { Button } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { ReviewFigure, RoutingForecastBlock } from '../result/RoutingForecast';
import { useRoutingForecast } from '../../api/routingForecast';
import { Fold } from '../../components/Fold';
import { region } from '../../messages.region';
import { evidence, routingHold } from '../../messages.evidence';
import { evidenceState, isModelStop } from '../../domain/passEvidence';
import { neverOpens } from '../../domain/nextStep';
import { result2 } from '../../messages.result2';
import { useToast } from '../../components/Toast';
import { operation as M, overview } from '../../messages.operation';
import { record } from '../../messages.record';
import { driftWatch } from '../../messages.drift';
import { evaluationName } from '../../messages.calibration';
import { missCounts as MC, training as T } from '../../messages';
import { thresholdPercent } from '../../domain/thresholdText';
import { separateErrors, sortingCounts, unreportedTestCount } from '../../domain/training';
import { modelNumber, recordedModelName } from '../../domain/modelNames';
import { sfResult } from '../../messages.sfResult';

const R2 = result2.designate;

/**
 * 운영 모델 지정의 확인 창. 모든 지정(되돌리기 포함)은 이 창을 거친다.
 * 숫자가 먼저다: 바뀌는 모델 한 줄, 새 모델과 지금 운영 모델의 검증 결과(놓친 불량·검증 불량·과검출) 표,
 * 사람이 확인할 양, 판단 한 줄, 사유. 놓친 불량이 있거나 비교할 불량이 없으면 판단 줄이 경고하고 사유를 받는다
 * (서버도 같은 규칙으로 거절한다). 바뀌는 것의 설명, 자동 합격 기준, 경고 전문, 재검 예측의 근거는 `자세히` 안에 있다.
 */
export function DesignateDialog({
  projectId,
  modelId,
  modelName,
  onClose,
  onDone,
  origin,
}: {
  projectId: string;
  /** 지정할 모델. null이면 닫혀 있다. */
  modelId: string | null;
  /** 서버가 이름을 주지 못할 때 보일 이름 */
  modelName?: string;
  /** 지정 검토를 닫으면 처음 누른 단추로 돌아갑니다. */
  origin?: RefObject<HTMLElement>;
  onClose: () => void;
  /** 지정을 마친 뒤 (창은 닫힌다) */
  onDone?: () => void;
}) {
  const reasonField = useRef<HTMLTextAreaElement>(null);
  const [discarding, setDiscarding] = useState(false);
  const returnFocus = useDialogReturnFocus(modelId !== null, origin);
  // 미리보기가 시험 기록을 남기기 전에 목록에서 이 모델의 첫 사용인지 읽습니다.
  const modelsQuery = useModels(projectId, modelId !== null);
  const preview = useDesignationPreview(projectId, modelsQuery.isPending ? null : modelId);
  return (
    <AlertDialog.Root open={modelId !== null} onOpenChange={(open) => !open && onClose()}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content
          className="dialog-base modal designation-dialog"
          onCloseAutoFocus={returnFocus}
          onEscapeKeyDown={(event) => {
            if (reasonField.current?.value) {
              event.preventDefault();
              if (!event.isComposing) setDiscarding(true);
            }
          }}
        >
          {preview.data && modelId ? (
            <Body
              key={JSON.stringify([
                modelId,
                preview.data.currentModelId,
                preview.data.normalRevision,
                preview.data.regionRevision,
              ])}
              projectId={projectId}
              modelsQuery={modelsQuery}
              reasonField={reasonField}
              preview={preview.data}
              fallbackName={modelName}
              onClose={onClose}
              onDone={onDone}
            />
          ) : (
            <div className="modal-in">
              <AlertDialog.Title asChild>
                <h2>{M.dialog.title}</h2>
              </AlertDialog.Title>
              <AlertDialog.Description asChild>
                {preview.isError ? (
                  <p className="form-error" role="alert">
                    {preview.error instanceof ApiError ? preview.error.message : M.dialog.failed}
                  </p>
                ) : (
                  <p className="muted" role="status">
                    {M.dialog.loading}
                  </p>
                )}
              </AlertDialog.Description>
              <div className="modal-acts">
                <AlertDialog.Cancel asChild>
                  <Button>{M.dialog.cancel}</Button>
                </AlertDialog.Cancel>
              </div>
            </div>
          )}
          <ConfirmDialog
            open={discarding}
            title={M.dialog.discardReason}
            body={M.dialog.reasonLost}
            keepLabel={M.dialog.keepReason}
            confirmLabel={M.dialog.discard}
            onOpenChange={setDiscarding}
            onConfirm={onClose}
          />
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

function Body({
  reasonField,
  modelsQuery,
  projectId,
  preview,
  fallbackName,
  onClose,
  onDone,
}: {
  projectId: string;
  reasonField: RefObject<HTMLTextAreaElement>;
  modelsQuery: ReturnType<typeof useModels>;
  preview: DesignationPreview;
  fallbackName?: string;
  onClose: () => void;
  onDone?: () => void;
}) {
  const offered = useRelease();
  const toast = useToast();
  const designate = useSetActiveModel(projectId);
  const project = useProject(projectId).data;
  const currentEvidence = project?.passEvidence;
  const resetsTrial =
    !preview.currentModelId && currentEvidence && evidenceState(currentEvidence) === 'released';
  const models = modelsQuery.data?.items;
  const sorting = preview.classificationMode === 'sorting';
  const differentCandidate = differentNormalRole(preview.candidateTraining);
  const showTraining = differentCandidate || differentNormalRole(preview.currentTraining);
  const sortOnlyWarning = sorting && preview.warning === 'no_defect_comparison';
  const candidateModel = models?.find((model) => model.id === preview.modelId);
  const [testNote] = useState(() =>
    candidateModel && unreportedTestCount(candidateModel) && preview.candidateTest
      ? T.holdout.designate(
          preview.candidateTest.total ?? unreportedTestCount(candidateModel),
          !!candidateModel.testPhotoUses?.length,
        )
      : null,
  );
  const currentModel = models?.find((model) => model.id === preview.currentModelId);
  /** 비교할 지금 운영 모델. 같은 모델을 다시 지정할 때는 비교할 모델이 없다. */
  const other = preview.currentModelId === preview.modelId ? null : preview.currentModelId;
  const spatial = project?.task === 'location' || project?.task === 'segmentation';
  const peer = !preview.currentModelId && spatial ? onlyPeer(models, preview.modelId) : other;
  const again = !preview.alreadyDesignated && preview.currentModelId === preview.modelId;
  const candidate = again
    ? M.label
    : preview.rollback
      ? M.dialog.rollbackTo
      : M.dialog.colCandidate;
  const compared = other ? [candidateModel, currentModel] : [candidateModel];
  const comparisonNote =
    !other || modelsQuery.isLoading
      ? null
      : modelsQuery.isError || !candidateModel?.splitDigest || !currentModel?.splitDigest
        ? M.dialog.unknownGroup
        : candidateModel.splitDigest !== currentModel.splitDigest
          ? M.dialog.differentGroup
          : null;
  const pretraining = recordedPretraining({
    ...candidateModel,
    pretrainedRequired: preview.pretrainedRequired ?? candidateModel?.pretrainedRequired,
  });
  const pretrainedAdvice = usePretrainedNeedsText(inspectionNeedsPretrained, pretraining);
  const reevaluate = preview.candidateReevaluation;
  // 종류 분류에는 자동 합격이 없다.
  const learned = sorting ? null : preview.candidateTrainingOrientation;
  const currentLearned = sorting ? null : preview.currentTrainingOrientation;
  const failed = candidateModel?.metrics.val?.failed;
  const noneTitle = failed ? M.dialog.warnPartialTitle : M.dialog.warnNoneTitle;
  const noneBody = failed ? M.dialog.warnPartialBody(failed) : M.dialog.warnNoneBody;
  const validationMisses = (id: string | null) => {
    const candidate = id === preview.modelId;
    if (candidate ? preview.candidateUnread : preview.currentUnread) return null;
    // 검사와 같은 방향으로 읽었다는 근거가 없는 평가의 수치는 지금의 수치로 쓰지 않는다.
    if (candidate ? reevaluate : preview.currentReevaluation) return null;
    const recorded =
      (candidate ? preview.candidateTraining : preview.currentTraining)?.validationMissed ??
      models?.find((model) => model.id === id)?.metrics.val?.missed;
    const counts = candidate ? preview.candidatePhotos : preview.currentPhotos;
    if (recorded === 0 && counts?.some((c) => c.split === 'val' && c.defects === 0)) return null;
    return recorded;
  };
  const misses = (
    facts: MissFacts,
    training: typeof preview.candidateTraining,
    id: string | null,
  ) =>
    missRows({
      ...facts,
      // 이름표의 뜻이 바뀐 모델의 검증 기록은 `학습 당시` 줄에서만 말한다
      validation: showTraining ? null : validationMisses(id),
      validationErrors: training?.validationMisclassifiedDefects,
    });
  const thenMisses = (training: typeof preview.candidateTraining, id: string | null) =>
    missRows({
      facts: training?.evaluation,
      validation: validationMisses(id),
      validationErrors: training?.validationMisclassifiedDefects,
    });
  const nowRows = misses(
    { facts: preview.candidate, test: preview.candidateTest, photos: preview.candidatePhotos },
    preview.candidateTraining,
    preview.modelId,
  );
  const currentRows = misses(
    { facts: preview.current, test: preview.currentTest, photos: preview.currentPhotos },
    preview.currentTraining,
    other,
  );
  const thenRows = thenMisses(preview.candidateTraining, preview.modelId);
  const currentThenRows = thenMisses(preview.currentTraining, other);
  // 놓친 불량의 칸이 전체 장수까지 말하면 같은 장수를 다음 줄에 되풀이하지 않는다
  // 다른 기록의 놓친 수가 표에 보인 수를 넘지 않으면 같은 말의 되풀이다: 자세히에서만 말한다.
  const later = preview.candidateLaterResults;
  const laterTold = !!later && !sorting && laterResultsTold(later, shownMisses(nowRows));
  const totalsShown = (other ? [nowRows, currentRows] : [nowRows]).every(
    (rows) => shownMisses(rows).length > 0 && shownMisses(rows).every((r) => r.total != null),
  );
  const [reason, setReason] = useState('');
  const reasonId = useId();
  const name = recordedModelName(preview.modelDisplayName ?? fallbackName, preview.modelId);
  // 검출·분할: 위치를 찾지 못한 불량 사진은 놓친 불량과 다른 줄에 따로 보인다
  const locations = [
    preview.candidate,
    preview.current,
    preview.candidateTest,
    preview.currentTest,
  ].some((f) => f?.missedLocations != null);
  const stale =
    designate.error instanceof ApiError &&
    ['designation_changed', 'designation_evidence_changed', 'region_changed'].includes(
      designate.error.code,
    );
  const blocked =
    stale ||
    preview.alreadyDesignated ||
    preview.fieldComparisonRequired ||
    preview.pretrainedRequired ||
    !!preview.inspectionRefusal;
  const needsReason = preview.reasonRequired && !blocked;
  const missing = needsReason && !reasonGiven(reason);
  const title = preview.rollback
    ? M.dialog.rollbackTitle
    : again
      ? M.dialog.againTitle
      : M.dialog.title;
  const forecast = useRoutingForecast(projectId, sorting ? null : preview.modelId);
  // 검사에 쓰지 말라는 모델은 사유와 함께 따로 확인해야 지정할 수 있다.
  const notUsable =
    !sorting &&
    !blocked &&
    (preview.warning === 'classification_not_usable' ||
      (forecast.data?.modelUse ?? candidateModel?.modelUse)?.code === 'not_usable');
  const [confirmed, setConfirmed] = useState(false);
  const unconfirmed = notUsable && !confirmed;
  const confirmField = useRef<HTMLInputElement>(null);
  const submit = () => {
    if (blocked || missing || unconfirmed || designate.isPending) return;
    designate.mutate(
      {
        modelId: preview.modelId,
        reason: reason.trim() || null,
        expectedActiveModelId: preview.currentModelId,
        expectedNormalRevision: preview.normalRevision,
        expectedRegionRevision: preview.regionRevision,
      },
      {
        onSuccess: () => {
          toast(preview.rollback ? M.dialog.doneRollback : M.dialog.done);
          onDone?.();
          onClose();
        },
      },
    );
  };
  const current = useRoutingForecast(projectId, sorting ? null : preview.currentModelId);
  const retryForecasts = () => {
    if (current.isError && preview.currentModelId !== preview.modelId) void current.refetch();
    return forecast.refetch();
  };
  const holdReason = isModelStop(preview.holdReason)
    ? preview.holdReason
    : (forecast.data?.holdReason ?? preview.holdReason);
  const holdNotice = routingHold(holdReason);
  const regionHold = sorting
    ? null
    : (preview.passCriterion?.regionHold ?? forecast.data?.regionHold);
  const changed = !!(regionHold || forecast.data?.regionMismatch);
  const compareArea =
    !sorting &&
    (changed ||
      current.data?.regionMismatch ||
      current.data?.regionHold ||
      current.isError ||
      forecast.isError);
  const held =
    !sorting &&
    (!!holdReason ||
      preview.passCriterion?.rule === 'held' ||
      !!preview.passCriterion?.regionHold ||
      (!forecast.isError && forecast.data?.held));
  const regionMisses =
    preview.passCriterion?.regionEvaluation?.missed ?? forecast.data?.regionEvaluation?.missed;
  const fieldResult = preview.candidateField;
  // 이 창에 보이는 놓친 불량을 모두 센 서버의 답이다. 사유가 필요한지도 이 수로 정해진다.
  const candidateMissed = preview.candidateMisses?.missed ?? 0;
  const classificationErrors =
    !candidateMissed &&
    preview.warning === 'missed_defects' &&
    !!preview.candidateMisses?.misclassifiedDefects;
  const selectionMissed = preview.candidateMisses?.selectionMissed;
  const selectionOnly = !!selectionMissed && !candidateMissed && !classificationErrors;
  const missedTitle = classificationErrors
    ? M.dialog.wrongGoodTitle
    : selectionOnly
      ? M.dialog.selectionTitle
      : M.dialog.warnMissedTitle;
  // 시험 사진 기록을 다시 계산하지 못하면 저장된 결과로 판단하고 그 사실을 한 문장으로 알린다.
  const heldOut = preview.candidateHeldOut
    ? M.dialog.heldOutNotRecomputed(
        preview.candidateHeldOut.rows,
        preview.candidateHeldOut.unmatched,
        preview.candidateHeldOut.reason,
      )
    : null;
  const heldOutWarning = preview.warning === 'held_out_not_recomputed';
  const filesChanged = preview.warning === 'model_files_changed';
  const notUpright = preview.warning === 'evaluation_not_upright';
  // 표에 보이는 평가가 지금의 모델 파일로 한 것인지. 다른 경고가 먼저면 이 말은 그 옆에 따로 보인다.
  const files = preview.candidateEvaluationFiles;
  const filesWarning =
    preview.warning === 'evaluation_other_files' ||
    preview.warning === 'evaluation_files_unrecorded';
  const filesQuiet = files?.status === 'noted' || Boolean(files?.reevaluatedAt);
  // 검사할 수 없는 모델은 서버가 지정을 거절한다. 다른 경고 대신 그 이유를 말한다 (사전 학습 승인은 아래에서 따로 말한다).
  const refusal =
    !preview.pretrainedRequired && preview.inspectionRefusal
      ? `${preview.inspectionRefusal.message} ${M.dialog.notDesignated}`
      : null;
  // 지정할 수 없는 이유는 이 창이 위에서 한 번 말한다. 사전 학습을 지원하지 않는 회전 모델이면 예상에는 자동 합격이 없다는 것만 더한다.
  const rotatedNote =
    preview.pretrainedRequired &&
    pretraining === 'unsupported' &&
    holdReason !== 'rotated_pass_not_offered'
      ? routingHold('rotated_pass_not_offered')
      : null;
  const filesChangedText = M.dialog.filesChanged(preview.evaluationBeforeChange === true);
  const unsuitable = preview.warning === 'classification_not_usable';
  const unreadWarning = preview.warning === 'results_unreadable';
  const use =
    forecast.isFetching ||
    forecast.isError ||
    sorting ||
    changed ||
    differentCandidate ||
    heldOutWarning ||
    filesChanged ||
    notUpright ||
    filesWarning ||
    unreadWarning ||
    blocked
      ? null
      : forecast.data?.modelUse;
  const verdictTone =
    refusal ||
    unsuitable ||
    use?.code === 'not_usable' ||
    use?.code === 'misses' ||
    isModelStop(holdReason) ||
    (changed && (regionMisses ?? 0) > 0) ||
    preview.warning === 'missed_defects' ||
    preview.warning === 'missed_locations' ||
    heldOutWarning ||
    filesChanged ||
    unreadWarning ||
    notUpright ||
    filesWarning ||
    (preview.warning === 'no_defect_comparison' && !sorting)
      ? 'bad'
      : use?.code === 'too_few' ||
          (offered.automaticPass
            ? held
            : holdNotice || regionHold || learned || preview.passCriterion?.rule === 'held') ||
          sortOnlyWarning ||
          forecast.isFetching ||
          forecast.isError
        ? 'held'
        : 'ok';
  const verdictTitle = refusal
    ? null
    : sortOnlyWarning
      ? needsReason
        ? M.sorting.check
        : null
      : preview.warning === 'missed_defects'
        ? missedTitle
        : preview.warning === 'missed_locations'
          ? M.dialog.warnLocationsTitle
          : filesChanged
            ? M.dialog.filesChangedTitle
            : notUpright
              ? reevaluate?.checking
                ? record.reevaluateFirst(reevaluate)
                : M.dialog.notUprightTitle
              : filesWarning && files
                ? null // 아래의 한 문장이 사실과 다음 할 일을 함께 말한다
                : preview.warning === 'no_defect_comparison'
                  ? noneTitle
                  : unreadWarning
                    ? M.dialog.unreadTitle
                    : null;
  const candidateLocations = preview.candidateMisses?.missedLocations ?? 0;
  const fieldMiss = (fieldResult?.missed ?? 0) > 0;
  // 미확인·가려진 수는 놓침 0장이 아니다. 접은 문장과 자세한 설명에 같은 조건을 쓴다.
  const counts = [preview.candidate, preview.candidateTest].filter((facts) => facts != null);
  const measuredClean =
    !preview.warning &&
    !reevaluate &&
    !preview.candidateUnread &&
    !preview.candidateHeldOut &&
    !preview.candidateLaterResults &&
    !fieldMiss &&
    !candidateMissed &&
    !selectionMissed &&
    counts.some((facts) => facts.defects > 0) &&
    counts.every((facts) => facts.missed === 0);
  const missedSummary =
    preview.warning === 'missed_defects' &&
    !differentCandidate &&
    !fieldMiss &&
    !selectionOnly &&
    !classificationErrors;
  const verdictLine = refusal
    ? refusal
    : unsuitable
      ? use?.code === 'not_usable'
        ? null
        : M.dialog.unsuitable
      : sortOnlyWarning
        ? blocked
          ? null
          : M.sorting.explain
        : preview.warning === 'missed_defects'
          ? differentCandidate
            ? sorting
              ? M.dialog.sortingTraining
              : M.dialog.roleWarning
            : fieldMiss
              ? null
              : classificationErrors
                ? M.dialog.wrongGood
                : selectionOnly
                  ? M.dialog.selectionMissed(selectionMissed)
                  : R2.verdictMissed(candidateMissed)
          : preview.warning === 'missed_locations'
            ? R2.verdictLocations(candidateLocations)
            : unreadWarning
              ? M.dialog.unreadBody
              : heldOutWarning || filesChanged
                ? filesChanged
                  ? filesChangedText
                  : heldOut
                : notUpright && reevaluate
                  ? record.reevaluateWhy(reevaluate)
                  : filesWarning && files
                    ? record.evaluationFiles(files)
                    : preview.warning === 'no_defect_comparison'
                      ? failed
                        ? noneBody
                        : R2.verdictNone
                      : sorting || !measuredClean
                        ? null
                        : changed
                          ? regionHold
                            ? null
                            : region.status.checkArea
                          : holdNotice
                            ? null
                            : forecast.isFetching
                              ? region.status.loading
                              : forecast.isError
                                ? region.status.failed
                                : use
                                  ? null
                                  : R2.verdictOk;
  const learnedLine = learned ? record.trainingHold(learned) : null;
  // 가장 무거운 경고 한 문장과 학습 사진의 방향으로 인한 보류의 까닭만 펼쳐 두고 나머지는 접는다. 순서는 불량이 나가는 것에 가까운 것부터다.
  const warnings = [
    ...new Set(
      [
        refusal,
        use && use.code !== 'usable' ? use.sentence : null,
        use?.missed && missedSummary ? null : verdictTitle ? `${verdictTitle}.` : null,
        verdictLine,
        refusal ? null : holdNotice,
        !refusal && regionHold ? region.status.hold[regionHold] : null,
        learnedLine,
        use && use.code !== 'usable' ? use.action : null,
        use?.bound ? `${evaluationName(forecast.data?.evaluation?.split)} ${use.bound}` : null,
        offered.automaticPass && !refusal && held && !holdNotice && !regionHold && !learned
          ? R2.verdictHeld
          : null,
      ].filter((line): line is string => !!line),
    ),
  ];
  const folded = warnings.slice(1).filter((line) => line !== learnedLine);
  const evidencePanel = (
    <div className="dd-evidence">
      <AlertDialog.Title asChild>
        <h2>{title}</h2>
      </AlertDialog.Title>
      <AlertDialog.Description asChild>
        <p className="dd-change">
          {!again && (
            <>
              <span className="muted">
                {preview.currentModelId
                  ? recordedModelName(preview.currentModelDisplayName, preview.currentModelId)
                  : `${M.dialog.from} ${M.dialog.noneYet}`}
              </span>
              <span aria-hidden="true"> → </span>
            </>
          )}
          <strong>{name}</strong>
          <span className="muted small">
            {' · '}
            {T.modelNumber(modelNumber(preview.modelId))}
          </span>
        </p>
      </AlertDialog.Description>

      {warnings.length > 0 && (
        <div className={`dd-verdict is-${verdictTone}`} data-model-use={use?.code}>
          <p role="status">
            <strong data-testid={warnings[0] === learnedLine ? 'designation-learned' : undefined}>
              {warnings[0]}
            </strong>
          </p>
          {learnedLine && warnings[0] !== learnedLine && (
            <p data-testid="designation-learned">{learnedLine}</p>
          )}
          {folded.length > 0 && (
            <details className="adv">
              <summary>{R2.allWarnings}</summary>
              <ul className="body small">
                {folded.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
      {!offered.automaticPass && !sorting && project?.task !== 'enhancement' && (
        <p className="small" data-testid="designation-pass-after">
          <strong>
            {M.dialog.passAfter} {evidence.state.held}
          </strong>{' '}
          {release.automaticPass}
        </p>
      )}
      {testNote && <p className="small">{testNote}</p>}
      <ModelReading projectId={projectId} modelId={preview.modelId} task={project?.task} />
      {comparisonNote && <p className="small warn">{comparisonNote}</p>}
      <div className="dd-figures">
        <div className="table-scroll">
          {peer &&
            !sorting &&
            (comparisonNote ||
              spatial ||
              project?.task === 'goodbad' ||
              project?.task === 'anomaly') && (
              <UnseenComparison
                view="dialog"
                operating={!!other}
                projectId={projectId}
                models={[peer, preview.modelId]}
              />
            )}
          <table className="data-table dd-table">
            <caption className="sr">{M.dialog.validation}</caption>
            <thead>
              <tr>
                <th scope="col">{M.dialog.colItem}</th>
                <th scope="col" className="num">
                  {candidate}
                </th>
                {other && (
                  <th scope="col" className="num">
                    {M.dialog.colCurrent}
                  </th>
                )}
              </tr>
            </thead>
            {showTraining && (
              <tbody>
                <tr data-testid="designation-training">
                  <th scope="row">
                    {M.dialog.roleThen}
                    <br />
                    {M.dialog.rowMissed}
                  </th>
                  <Misses
                    unread={preview.candidateUnread}
                    normal={preview.candidateTraining?.normal}
                    rows={thenRows}
                  />
                  {other && (
                    <Misses
                      unread={preview.currentUnread}
                      normal={preview.currentTraining?.normal}
                      rows={currentThenRows}
                    />
                  )}
                </tr>
              </tbody>
            )}
            {sorting ? (
              <SortingBody
                compared={compared}
                loading={modelsQuery.isLoading}
                error={modelsQuery.isError}
              />
            ) : (
              <tbody>
                {compareArea && (
                  <>
                    <tr data-testid="designation-region">
                      <th scope="row">
                        {region.status.currentShort}
                        <br />
                        {M.dialog.rowMissed}
                      </th>
                      <AreaCell query={forecast} missed={regionMisses} changed={changed} />
                      {other && (
                        <AreaCell
                          query={current}
                          missed={current.data?.regionEvaluation?.missed}
                          changed={!!(current.data?.regionMismatch || current.data?.regionHold)}
                        />
                      )}
                    </tr>
                    <tr>
                      <th className="muted" colSpan={other ? 3 : 2}>
                        {region.status.originalMiss}
                      </th>
                    </tr>
                  </>
                )}
                <tr>
                  <th scope="row">
                    {showTraining && (
                      <>
                        {M.dialog.roleNow}
                        <br />
                      </>
                    )}
                    {M.dialog.rowMissed}
                  </th>
                  <Misses
                    unread={preview.candidateUnread}
                    normal={showTraining ? preview.candidateTraining?.designationNormal : undefined}
                    rows={nowRows}
                  />
                  {other && (
                    <Misses
                      unread={preview.currentUnread}
                      normal={showTraining ? preview.currentTraining?.designationNormal : undefined}
                      rows={currentRows}
                    />
                  )}
                </tr>
                {(
                  [
                    ...(locations ? ([[M.dialog.rowLocations, 'missedLocations']] as const) : []),
                    ...(totalsShown ? [] : ([[M.dialog.rowDefects, 'defects']] as const)),
                    [M.dialog.rowOvercalls, 'overcalls'],
                  ] as const
                ).map(([label, metric]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <Cell
                      unread={preview.candidateUnread}
                      facts={preview.candidate}
                      test={preview.candidateTest}
                      photos={preview.candidatePhotos}
                      metric={metric}
                    />
                    {other && (
                      <Cell
                        unread={preview.currentUnread}
                        facts={preview.current}
                        test={preview.currentTest}
                        photos={preview.currentPhotos}
                        metric={metric}
                      />
                    )}
                  </tr>
                ))}
              </tbody>
            )}
          </table>
          {preview.candidateTraining?.passThreshold != null && (
            <p className="small">
              {M.dialog.passCutoff(thresholdPercent(preview.candidateTraining.passThreshold))}
            </p>
          )}
          {(sorting || other) && modelsQuery.isError && (
            <button type="button" className="link" onClick={() => void modelsQuery.refetch()}>
              {M.sorting.retry}
            </button>
          )}
          {current.isError && !forecast.isError && (
            <button type="button" className="link" onClick={() => void current.refetch()}>
              {M.dialog.retryCurrent}
            </button>
          )}
        </div>
        <div className="dd-daily" data-testid="designation-daily">
          {sorting ? (
            <div className="stack">
              <b>{M.sorting.title}</b>
              <p>{M.sorting.scope}</p>
              <p className="small">{M.sorting.review}</p>
              {regionMisses != null && (
                <p className="small">{M.dialog.sortingArea(regionMisses)}</p>
              )}
            </div>
          ) : (
            <ReviewFigure
              query={{ ...forecast, refetch: retryForecasts }}
              trial={!preview.alreadyDesignated}
              dialog
            />
          )}
        </div>
      </div>

      {fieldResult && (
        <p className={fieldMiss ? 'small candidate-risk' : 'small'}>
          <strong>{candidate}</strong> · {M.dialog.fieldResult(fieldResult)}
        </p>
      )}
      {later && !laterTold && (
        <p className="small candidate-risk" role="note" data-testid="designation-later-results">
          <strong>{candidate}</strong> · {M.dialog.laterResults(later)}
        </p>
      )}
      {project?.task === 'anomaly' && <p className="small muted">{M.dialog.anomalyOvercalls}</p>}
      {locations && <p className="small muted">{MC.locationsNote}</p>}
      {heldOut && !heldOutWarning && (
        <p className="small candidate-risk" role="note">
          {heldOut}
        </p>
      )}
      {reevaluate && !notUpright && (
        <p className="small candidate-risk" role="note">
          <strong>{record.reevaluateFirst(reevaluate)}.</strong> {record.reevaluateWhy(reevaluate)}
        </p>
      )}
      {preview.currentReevaluation && (
        <p className="small" role="note">
          <strong>
            {M.dialog.colCurrent} · {record.reevaluateFirst(preview.currentReevaluation)}.
          </strong>{' '}
          {record.reevaluateWhy(preview.currentReevaluation)}
        </p>
      )}
      {currentLearned && (
        <p className="small" role="note">
          <strong>{M.dialog.colCurrent}.</strong> {record.trainingHold(currentLearned)}
        </p>
      )}
      {changedFilesBesideWarning(preview) && (
        <p className="small candidate-risk" role="note">
          <strong>{M.dialog.filesChangedTitle}.</strong> {filesChangedText}
        </p>
      )}
      {files && !filesWarning && !filesChanged && !changedFilesBesideWarning(preview) && (
        <p
          className={filesQuiet ? 'small muted' : 'small candidate-risk'}
          role="note"
          data-testid="designation-evaluation-files"
        >
          {record.evaluationFiles(files)}
        </p>
      )}
      {resetsTrial && <p className="small warn">{evidence.release.trialReset}</p>}
      {preview.fieldComparisonRequired && (
        <p className="form-error" role="alert">
          {M.dialog.fieldComparison}
        </p>
      )}
      {preview.alreadyDesignated && (
        <p className="small muted" role="status">
          {M.dialog.already}
        </p>
      )}
      {preview.pretrainedRequired && (
        <p className="warn" role="status">
          {pretrainedAdvice}
        </p>
      )}

      <Fold summary={R2.details}>
        <div className="stack dd-details">
          {later && laterTold && (
            <p className="small" data-testid="designation-later-results">
              <strong>{candidate}</strong> · {M.dialog.laterResults(later)}
            </p>
          )}
          {sortOnlyWarning ? (
            <p className="small">{M.sorting.details}</p>
          ) : preview.warning === 'missed_defects' ? (
            <WarningBox
              tone="warn"
              title={missedTitle}
              body={
                differentCandidate
                  ? sorting
                    ? M.dialog.sortingTraining
                    : M.dialog.roleNote
                  : fieldMiss
                    ? M.dialog.separateField
                    : classificationErrors
                      ? M.dialog.wrongGood
                      : selectionOnly
                        ? M.dialog.selectionMissed(selectionMissed)
                        : M.dialog.warnMissedBody(candidateMissed)
              }
            />
          ) : preview.warning === 'missed_locations' ? (
            <WarningBox
              tone="warn"
              title={M.dialog.warnLocationsTitle}
              body={M.dialog.warnLocationsBody(candidateLocations)}
            />
          ) : preview.warning === 'no_defect_comparison' ? (
            <WarningBox tone="warn" title={noneTitle} body={noneBody} />
          ) : unreadWarning ? (
            <WarningBox tone="warn" title={M.dialog.unreadTitle} body={M.dialog.unreadAsk} />
          ) : (!sorting && !measuredClean) ||
            changed ||
            filesChanged ||
            filesWarning ||
            holdNotice ||
            forecast.isError ||
            forecast.isFetching ? null : (
            <p className="small">{sorting ? M.sorting.noPass : M.dialog.clean}</p>
          )}
          {sorting &&
            compared.some(
              (model) => model?.metrics.val?.missed != null || model?.metrics.test?.missed != null,
            ) && (
              <div>
                <h3 className="h4">{M.sorting.recorded}</h3>
                <p className="small">{M.sorting.recordedNote}</p>
                <ul className="small">
                  {compared.map((model, index) =>
                    (['val', 'test'] as const).map((split) => {
                      const missed = model?.metrics[split]?.missed;
                      return (
                        missed != null && (
                          <li key={`${index}-${split}`}>
                            {index ? M.dialog.colCurrent : candidate} ·{' '}
                            {M.dialog.splitMissed(split, missed)}
                          </li>
                        )
                      );
                    }),
                  )}
                </ul>
              </div>
            )}
          {!sorting && (
            <SavedMisses
              models={[
                { name: candidate, rows: nowRows },
                ...(showTraining
                  ? [{ name: `${candidate} · ${M.dialog.roleThen}`, rows: thenRows }]
                  : []),
                ...(other ? [{ name: M.dialog.colCurrent, rows: currentRows }] : []),
                ...(other && showTraining
                  ? [
                      {
                        name: `${M.dialog.colCurrent} · ${M.dialog.roleThen}`,
                        rows: currentThenRows,
                      },
                    ]
                  : []),
              ]}
            />
          )}
          <h3 className="h4">{M.dialog.changes}</h3>
          <dl className="facts-list">
            {!again && (
              <div className="contents">
                <dt>{M.dialog.from}</dt>
                <dd>
                  {preview.currentModelId ? (
                    <>
                      {recordedModelName(preview.currentModelDisplayName, preview.currentModelId)}
                      <span className="muted small">
                        {' · '}
                        {T.modelNumber(modelNumber(preview.currentModelId))}
                      </span>
                    </>
                  ) : (
                    M.dialog.noneYet
                  )}
                </dd>
              </div>
            )}
            <div className="contents">
              <dt>
                {again ? M.dialog.againTo : preview.rollback ? M.dialog.rollbackTo : M.dialog.to}
              </dt>
              <dd>
                {name}
                <span className="muted small">
                  {' · '}
                  {T.modelNumber(modelNumber(preview.modelId))}
                </span>
              </dd>
            </div>
          </dl>
          <ul className="small">
            {/* 앞의 두 줄은 늘 해당한다. 뒤의 두 줄(이전 모델의 라인 요청·예외)은 바꿀 운영 모델이 있을 때만 */}
            {(again
              ? [M.dialog.againEffect]
              : M.dialog.effects.filter(
                  (_, i) =>
                    (i !== 2 || offered.line) &&
                    (i < 2 || (Boolean(preview.currentModelId) && (i !== 3 || !sorting))),
                )
            ).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {offered.automaticPass && !sorting && preview.passCriterion && (
            <p className="small">
              <strong>{M.dialog.passAfter}</strong>{' '}
              {holdNotice
                ? M.dialog.passStopped
                : learned && preview.passCriterion.rule === 'held'
                  ? learned.checking
                    ? record.reevaluateFirst(learned)
                    : record.trainingHeld
                  : overview.passCriterion[preview.passCriterion.rule]}
              {!neverOpens(holdReason) && (
                <>
                  <br />
                  {overview.passCriterion.minimum(preview.passCriterion.minimumDefects)}
                  {!learned && (
                    <>
                      {' '}
                      {preview.passCriterion.certification?.notice}{' '}
                      {preview.passCriterion.certification?.basis}
                    </>
                  )}
                </>
              )}
              {preview.passCriterion.reason &&
                ` ${overview.passCriterion.reason}: ${preview.passCriterion.reason}`}
              <br />
              {driftWatch.earning.none(100, 200)}
            </p>
          )}
          <p className="small muted">{M.dialog.validationNote}</p>
          {!sorting && (
            <RoutingForecastBlock
              projectId={projectId}
              modelId={preview.modelId}
              variant="dialog"
              designationBlocked={
                preview.pretrainedRequired ? pretrainedAdvice : (refusal ?? undefined)
              }
              note={rotatedNote}
            />
          )}
        </div>
      </Fold>
    </div>
  );
  return (
    <form
      className="modal-in"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      {evidencePanel}
      <div className="field">
        <label className="flabel" htmlFor={reasonId}>
          {needsReason
            ? M.dialog.reasonRequired
            : blocked
              ? M.dialog.reason
              : sfResult.reasonOptional}
        </label>
        <textarea
          ref={reasonField}
          id={reasonId}
          className="input"
          rows={blocked ? 1 : 2}
          maxLength={500}
          disabled={blocked}
          required={needsReason}
          aria-describedby={`${reasonId}-hint${missing ? ` ${reasonId}-needed` : ''}`}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <span id={`${reasonId}-hint`} className="hint">
          {stale ? M.dialog.staleHint : blocked ? M.dialog.blockedHint : M.dialog.reasonHint}
        </span>
      </div>

      {notUsable && (
        <label className="check">
          <input
            ref={confirmField}
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          <span>{M.dialog.confirmNotUsable}</span>
        </label>
      )}

      {designate.isError && (
        <p className="form-error" role="alert">
          {designate.error instanceof ApiError ? designate.error.message : M.dialog.error}
        </p>
      )}
      <div className="modal-acts">
        {missing && (
          // 사유가 부족할 때 단추 옆의 안내를 누르면 사유 칸으로 초점을 옮긴다.
          <button
            type="button"
            id={`${reasonId}-needed`}
            className="link dd-needed"
            onClick={() => reasonField.current?.focus()}
          >
            {M.dialog.reasonMissing}
          </button>
        )}
        {!missing && unconfirmed && (
          <button
            type="button"
            id={`${reasonId}-needed`}
            className="link dd-needed"
            onClick={() => confirmField.current?.focus()}
          >
            {M.dialog.confirmMissing}
          </button>
        )}
        <AlertDialog.Cancel asChild>
          <Button>{M.dialog.cancel}</Button>
        </AlertDialog.Cancel>
        <Button
          type="submit"
          variant={preview.warning ? 'danger' : 'primary'}
          disabled={blocked || missing || unconfirmed || designate.isPending}
          aria-describedby={missing || unconfirmed ? `${reasonId}-needed` : undefined}
          aria-busy={designate.isPending}
        >
          {designate.isPending
            ? M.dialog.confirming
            : preview.rollback
              ? M.dialog.confirmRollback
              : M.dialog.confirm}
        </Button>
      </div>
    </form>
  );
}

function AreaCell({
  query,
  missed,
  changed,
}: {
  query: ReturnType<typeof useRoutingForecast>;
  missed: number | null | undefined;
  changed: boolean;
}) {
  if (query.isFetching || query.isError)
    return (
      <td className="num muted">{query.isError ? region.status.failed : region.status.loading}</td>
    );
  if (!changed || missed == null)
    return (
      <td className="num muted">{changed ? M.dialog.unmeasured : region.status.fromTraining}</td>
    );
  return <td className={missed > 0 ? 'num miss' : 'num'}>{M.dialog.count(missed)}</td>;
}

function SortingBody({
  compared,
  loading,
  error,
}: {
  compared: (ModelListItem | undefined)[];
  loading: boolean;
  error: boolean;
}) {
  if (loading || error)
    return (
      <tbody>
        <tr>
          <td colSpan={1 + compared.length}>{error ? M.sorting.unavailable : M.sorting.loading}</td>
        </tr>
      </tbody>
    );
  return (
    <tbody>
      {(['val', 'test'] as const).map((split) => (
        <tr key={split}>
          <th scope="row">{split === 'val' ? M.sorting.validation : M.sorting.test}</th>
          {compared.map((model, index) => (
            <SortingCount key={index} metric={model?.metrics[split]} />
          ))}
        </tr>
      ))}
    </tbody>
  );
}

function SortingCount({ metric }: { metric?: MetricSummary | null }) {
  const counts = sortingCounts(metric);
  if (!counts) return <td className="num muted">{M.dialog.noRecord}</td>;
  const { total, wrong, failed } = counts;
  return (
    <td className={wrong == null && !failed ? 'num muted' : 'num'}>
      <span className={failed || wrong ? 'miss small' : 'small'}>
        {failed
          ? M.sorting.failed(total, failed)
          : wrong == null
            ? M.sorting.missing(total)
            : M.sorting.errors(total, wrong)}
      </span>
    </td>
  );
}

interface MissRow {
  split?: string | null | undefined;
  missed: number;
  errors?: number | null | undefined;
  total: number | null;
}

interface MissFacts {
  facts?: EvaluationFacts | null | undefined;
  test?: EvaluationFacts | null | undefined;
  photos?: DesignationPreview['candidatePhotos'];
}

/** 저장된 평가마다 놓친 불량과 그 불량 사진의 전체 장수. 시험이 먼저다. */
function missRows({
  facts,
  test,
  photos,
  validation,
  validationErrors,
}: MissFacts & {
  validation?: number | null | undefined;
  validationErrors?: number | null | undefined;
}): MissRow[] {
  const totals = designationRows('defects', facts ?? null, test, photos);
  const total = (split: string | null | undefined) =>
    totals.find((row) => row.split === (split ?? null))?.value ?? null;
  const val =
    validation == null
      ? null
      : { split: 'val', missed: validation, misclassifiedDefects: validationErrors };
  return [
    test,
    (facts?.split === 'test' && test) || (facts?.split === 'val' && val) ? null : facts,
    val,
  ]
    .filter((f) => f != null)
    .map((f) => ({
      split: f.split,
      missed: f.missed,
      errors: separateErrors(f.misclassifiedDefects, f.missed),
      total: total(f.split),
    }))
    .sort((a, b) => Number(b.split === 'test') - Number(a.split === 'test'));
}

/** 다시 평가한 기록과 모델 비교 기록이 말하는 놓친 불량이 모두 표에 보인 수 안에 있는가 */
export function laterResultsTold(
  { evaluation, comparison }: NonNullable<DesignationPreview['candidateLaterResults']>,
  shown: readonly { missed: number }[],
): boolean {
  const told = Math.max(0, ...shown.map((row) => row.missed));
  return [evaluation, comparison].every(
    (result) => !result || (result.missed > 0 && result.missed <= told),
  );
}

/** 표에는 첫 평가(시험이 있으면 시험)와, 놓침이나 오분류가 있는 다른 평가만 보인다. 나머지는 자세히에 있다. */
const shownMisses = (rows: MissRow[]) =>
  rows.filter((row, i) => i === 0 || row.missed > 0 || (row.errors ?? 0) > 0);

function Misses({
  unread,
  normal,
  rows,
}: {
  unread?: boolean | undefined;
  normal?: string[] | null | undefined;
  rows: MissRow[];
}) {
  return (
    <td className={rows.length ? 'num' : 'num muted'}>
      {normal && <span className="small dd-normal">{M.dialog.normal(normal)}</span>}
      {rows.length
        ? shownMisses(rows).map((row) => (
            <div key={row.split ?? 'recorded'}>
              <span className="muted small">{M.dialog.split(row.split)}</span>{' '}
              <span className={row.missed > 0 ? 'miss' : undefined}>
                {M.dialog.count(row.missed)}
              </span>
              {row.total != null && (
                <span className="muted small">{M.dialog.total(row.total)}</span>
              )}
              {(row.errors ?? 0) > 0 && (
                <span className="small dd-normal">
                  <span className="miss">{M.dialog.wrongGoodCount(row.errors)}</span>
                </span>
              )}
            </div>
          ))
        : unread
          ? M.dialog.unknown
          : M.dialog.unmeasured}
    </td>
  );
}

/** 표에서 뺀 숫자까지: 평가마다 놓친 불량과, 판정 기준을 적용하기 전에 양품으로 오분류한 불량 */
function SavedMisses({ models }: { models: { name: string; rows: MissRow[] }[] }) {
  const lines = models.flatMap(({ name, rows }) =>
    rows.map((row) =>
      [
        name,
        row.errors != null && M.dialog.wrongGoodCount(row.errors),
        M.dialog.splitMissed(row.split, row.missed),
      ]
        .filter(Boolean)
        .join(' · '),
    ),
  );
  if (!lines.length) return null;
  return (
    <div data-testid="designation-saved-misses">
      <h3 className="h4">{M.dialog.savedMisses}</h3>
      <ul className="small">
        {[...new Set(lines)].map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}

function Cell({
  unread,
  facts,
  test,
  photos,
  metric,
}: {
  unread?: boolean;
  facts: ValidationFacts | null;
  test?: ValidationFacts | null;
  photos?: DesignationPreview['candidatePhotos'];
  metric: 'defects' | 'overcalls' | 'missedLocations';
}) {
  const rows = designationRows(metric, facts, test, photos);
  const critical = metric === 'missedLocations';
  if (!rows.length)
    return <td className="num muted">{unread ? M.dialog.unknown : M.dialog.noRecord}</td>;
  return (
    <td className="num">
      {rows.map((row) => {
        const v = row.value;
        return (
          <div
            key={row.split ?? 'recorded'}
            className={critical && v != null && v > 0 ? 'miss' : undefined}
          >
            <span className="small muted">{evaluationName(row.split)}</span>{' '}
            {v == null ? M.dialog.unknown : M.dialog.count(v)}
          </div>
        );
      })}
    </td>
  );
}
