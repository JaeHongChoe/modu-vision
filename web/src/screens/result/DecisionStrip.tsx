import { resultBasis, type ResultBasis } from '../../domain/resultBasis';
import { LaterMisses } from './ModelUse';
import { decisionVerdict } from '../../domain/resultDecision';
import type { PretrainedState } from '../../domain/denseReading';
import { weak as W } from '../../messages.weak';
import { useNavigate } from 'react-router-dom';
import type { Project } from '../../api';
import type { PassEvidence } from '../../api/passEvidence';
import { percentText } from '../../domain/passEvidence';
import { useRoutingForecast } from '../../api/routingForecast';
import { EvaluationMisses } from '../../components/EvaluationMisses';
import { Button } from '../../components/Button';
import { neverOpens } from '../../domain/nextStep';
import { shareText, type DecisionVerdict } from '../../domain/resultDecision';
import { missCounts as C } from '../../messages';
import { record } from '../../messages.record';
import { classReview } from '../../messages.routing';
import { region } from '../../messages.region';
import { useNamedModel, useResultModel } from './useResultModel';
import { operatingStopped } from '../operation/FilesChangedNotice';
import { operatePath } from '../operation/paths';
import { operation } from '../../messages.operation';
import { ReviewFigure } from './RoutingForecast';
import { result2 as M } from '../../messages.result2';

import { routingHold } from '../../messages.evidence';
import { labelChanged, labelRequired } from '../../messages.evalcharts';

const D = M.decision;

export interface MissedFigure {
  /** 큰 숫자 (예: "0 / 6장", "74 / 79곳") */
  value: string;
  /** 한 줄 설명 */
  line: string;
  /** 두 번째 줄 (예: 95% 상한) */
  note?: string | null;
  bad: boolean;
  /** 평가 사진에 불량이 없어 잴 수 없음 */
  unknown?: boolean;
  /** 검출·분할의 둘째 수: 위치를 찾지 못한 불량 사진 (놓친 불량과 다른 이름으로 따로 적는다) */
  locations?: string | null;
  /** 놓친 불량은 0장이고 위치만 못 찾았을 때의 사진 수. 나쁜 쪽인 이 수를 큰 숫자와 같은 크기로 적는다 */
  places?: number | null;
  classification?: { errors: number; defects: number };
}

/**
 * 결과 화면 맨 위의 세 숫자: 쓸 수 있는가, 무엇을 놓치는가, 사람이 얼마나 확인하는가.
 * 쓸 수 없는 모델(improve)이면 같은 자리에 모델 개선 행동을 둔다: 검사로 이끌지 않는다.
 */
export function DecisionStrip({
  project,
  verdict,
  holdReason,
  missed,
  errorsLink,
  reviewFallback,
  pretrained,
  pretraining,
  boxLimit,
  trialOnly,
  basis,
}: {
  project: Project;
  verdict: DecisionVerdict;
  /** 화면이 이미 아는 보류의 까닭. 예상량이 아직 오지 않았거나 받지 못해도 다른 까닭을 말하지 않는다 */
  holdReason?: string | null;
  missed: MissedFigure | null;
  errorsLink?: string;
  /** 승인된 사전 학습 파일 없이 학습해 지정할 수 없는 모델: 이유를 불량을 찾는 비율이 아니라 그 사실로 말한다 */
  pretrained?: boolean;
  pretraining?: PretrainedState | null;
  boxLimit?: boolean;
  trialOnly?: boolean;
  basis?: ResultBasis;
  /** 하루 예측이 없을 때 쓸 문장 (검출: 검증 사진 중 재검·불합격 비율) */
  reviewFallback?: string | null;
}) {
  const navigate = useNavigate();
  const nextTraining =
    pretraining === 'approval_missing'
      ? W.next.pretrainedApproval
      : pretraining === 'unsupported'
        ? W.supportedAlternative
        : pretraining === 'disabled'
          ? W.next.pretrainedOn
          : pretraining === 'hash_mismatch'
            ? W.next.pretrainedHash
            : pretraining === 'server_disabled'
              ? D.afterSettings
              : W.next.pretrainedOff;
  const pinned = useNamedModel();
  const { canCompare } = useResultModel(project);
  const modelId = project.activeModelId ?? project.latestModelId ?? null;
  const query = useRoutingForecast(project.id, modelId);
  const forecast = query.isError ? null : query.data;
  const reason = forecast ? forecast.holdReason : holdReason;
  const labelNotice =
    project.normalLabelRequired || reason === 'normal_label_required'
      ? labelRequired
      : reason === 'normal_label_changed'
        ? labelChanged
        : reason === 'label_added_after_training'
          ? routingHold(reason)
          : null;
  const checking = query.isFetching || query.isError;
  const changed = checking || forecast?.regionMismatch || forecast?.regionHold;
  const measured = forecast?.regionEvaluation;
  const stopped = operatingStopped(project);
  const use =
    changed || stopped || labelNotice || trialOnly || verdict === 'improve'
      ? null
      : forecast?.modelUse;
  if (use)
    verdict = decisionVerdict({
      modelUse: use,
      forbidden: false,
      held: forecast?.held ?? true,
      missed: use.missed ?? undefined,
    });
  const orientation = forecast?.evaluationOrientation;
  const classification = missed?.classification;
  const hasErrors = !!classification?.errors;
  const warning = (changed ? measured?.missed : missed?.bad)
    ? ' is-bad'
    : hasErrors
      ? ' is-warn'
      : '';
  const photos = hasErrors && (
    <span className="decision-sub">
      {errorsLink ? (
        <a className="link" href={errorsLink}>
          {classReview.inspect}
        </a>
      ) : (
        classReview.unavailable
      )}
    </span>
  );
  if ((orientation || (changed && forecast?.regionHold)) && verdict === 'ready') verdict = 'held';
  const pending = query.isError ? region.status.failed : region.status.loading;
  const unsure = checking && verdict !== 'improve' && !trialOnly;
  const restricted = project.access?.canDesignate === false;
  const title = project.activeModelId ? D.active : restricted ? D.requestDesignation : null;
  /** 파일이 바뀐 운영 모델은 다시 지정할 때까지 판정하지 않는다. 평가 숫자보다 먼저 말한다. */
  const headline = use && use.code !== 'usable' ? use.sentence : null;
  const first = stopped ? operation.filesChanged.pill : headline;
  const next = stopped ? operation.filesChanged.short : headline ? use?.action : null;
  const reasonText =
    verdict === 'caution' && project.activeModelId
      ? '평가에서 놓친 불량이 있습니다.'
      : D.verdictWhy[verdict];
  const stored = forecast?.stored;
  const source = basis && resultBasis(basis,
    stored && stored.split === basis.split && !pinned && !orientation && !changed
      ? stored.certification?.met ?? stored.met : undefined);
  const tone = stopped
    ? 'bad'
    : trialOnly || unsure || (hasErrors && verdict === 'ready')
      ? 'warn'
      : verdict === 'ready'
        ? 'ok'
        : verdict === 'improve'
          ? 'bad'
          : 'warn';
  return (
    <section className="decision" aria-label={D.label} data-testid="decision-strip">
      {source && <p className="small muted">{source}</p>}
      <div className={classification ? 'decision-cards has-classification' : 'decision-cards'}>
        <div className={`decision-card is-${tone}`} data-figure="use">
          <div className="row decision-q">
            {D.use}
            {!pinned && (
              <a className="link" href="#operating-preparation">
                {D.prepare}
              </a>
            )}
          </div>
          <strong className="decision-verdict" data-model-use={use?.code} data-verdict={verdict}>
            {first
              ? first
              : unsure
                ? pending
                : trialOnly
                  ? D.trialOnly
                  : title && verdict === 'ready'
                    ? title
                    : title && verdict === 'held'
                      ? D.heldWith(title)
                      : D.verdict[verdict]}
          </strong>
          {headline && project.activeModelId && <span>{D.active}.</span>}
          {!stopped && (headline || unsure) && neverOpens(reason) && (
            <span className="decision-sub">{D.verdictWhyNeverOpens}</span>
          )}
          <span className="decision-sub">
            {next
              ? next
              : boxLimit
                ? D.verdictWhyBoxLimit
                : pretrained
                  ? pretraining === 'approval_missing'
                    ? W.approvalMissing
                    : pretraining === 'unsupported'
                      ? W.unsupported
                      : D.verdictWhyPretrained
                  : unsure
                    ? region.status.checkArea
                    : forecast?.regionHold === 'inspection_region_hidden' && verdict !== 'improve'
                      ? region.status.hold[forecast.regionHold]
                      : forecast?.regionHold && verdict !== 'improve'
                        ? forecast.regionHold === 'inspection_region_normal_changed'
                          ? region.status.normalChanged
                          : forecast.regionMismatch
                            ? region.status.changed
                            : measured
                              ? region.status.checkReassessment
                              : region.status.hold[forecast.regionHold]
                        : verdict === 'caution' && (!missed || missed.unknown)
                          ? project.activeModelId
                            ? D.activeNoDefects
                            : D.verdictWhyNoDefects
                          : hasErrors && verdict === 'ready'
                            ? classReview.reviewed
                            : verdict === 'held' && labelNotice
                              ? labelNotice
                              : verdict === 'held' && neverOpens(reason)
                                ? D.verdictWhyNeverOpens
                                : reasonText}
          </span>
        </div>
        <div className={`decision-card${warning}`} data-figure="miss">
          <span className="decision-q">{changed ? region.status.currentMiss : D.miss}</span>
          {orientation && !measured ? (
            <>
              <strong className="decision-num">{record.reevaluateFirst(orientation)}</strong>
              <span className="decision-sub">{record.reevaluateWhy(orientation)}</span>
              {missed && (
                <span className="decision-sub">
                  {record.earlierRecord} · {missed.value}
                </span>
              )}
              {photos}
            </>
          ) : changed ? (
            <>
              {measured?.missed != null ? (
                <div>
                  {measured.defectPhotos ? (
                    <span className="decision-sub">
                      {region.status.inspectionDefects(measured.defectPhotos)}{' '}
                    </span>
                  ) : null}
                  <strong className="decision-num">
                    {region.status.photoCount(measured.missed)}
                  </strong>
                </div>
              ) : (
                <span className="decision-sub">
                  {checking ? pending : region.status.notMeasured}
                </span>
              )}
              {measured && modelId && (
                <EvaluationMisses
                  projectId={project.id}
                  modelId={modelId}
                  evaluationId={measured.evaluationId}
                  total={measured.missed}
                />
              )}
              {missed && (
                <span className="decision-sub">
                  {region.status.originalScope(forecast)} ·{' '}
                  {classification && (
                    <>
                      {classReview.count(classification.errors)} · {classReview.criterion}{' '}
                    </>
                  )}
                  {missed.value}
                </span>
              )}
              {photos}
            </>
          ) : missed ? (
            <>
              {classification ? (
                <div className="decision-classification">
                  <span>{classReview.errors}</span>
                  <strong className={hasErrors ? 'warn-text' : undefined}>
                    {D.missedValue(classification.errors, classification.defects, '장')}
                  </strong>
                  <span>{classReview.criterion}</span>
                  <strong className="decision-num">{missed.value}</strong>
                </div>
              ) : (
                <strong className={missed.places ? 'decision-num is-zero' : 'decision-num'}>
                  {missed.value}
                </strong>
              )}
              {use?.bound && <strong className="decision-bound">{use.bound}</strong>}
              <span className="decision-sub">{missed.line}</span>
              {photos}
              {forecast && project.activeModelId === forecast.modelId && (
                <LaterMisses projectId={project.id} forecast={forecast} />
              )}
              {missed.note && <span className="decision-sub">{missed.note}</span>}
              {missed.locations && (
                <span className="decision-sub" data-figure="locations">
                  {missed.places ? (
                    <>
                      {C.locations}{' '}
                      <strong className="decision-places">
                        {region.status.photoCount(missed.places)}
                      </strong>
                    </>
                  ) : (
                    missed.locations
                  )}
                </span>
              )}
            </>
          ) : (
            <span className="decision-sub">{D.missedAbsent}</span>
          )}
        </div>
        <div className="decision-card" data-figure="review" data-trial={!project.activeModelId}>
          <ReviewFigure query={query} trial={!project.activeModelId} fallback={reviewFallback} />
        </div>
      </div>
      {verdict === 'improve' && !use && (project.access?.actions.includes('operate') ?? true) && (
        <div
          className={trialOnly ? 'decision-improve is-trial' : 'decision-improve'}
          data-testid="improve-actions"
        >
          <div>
            <h2 className="h4">{trialOnly ? D.settingsTitle : D.improveTitle}</h2>
            <p className="small muted">{trialOnly ? D.trialScope : D.improveLead}</p>
          </div>
          <ul className="decision-improve-list">
            {!trialOnly && (!pretraining || pretraining === 'used') && (
              <li>
                <Button variant="primary" onClick={() => navigate(`/p/${project.id}/data`)}>
                  {D.improveAdd}
                </Button>
                <span className="small muted">
                  {project.task === 'segmentation' ? D.improveMaskHint : D.improveAddHint}
                </span>
              </li>
            )}
            <li>
              <Button onClick={() => navigate(`/p/${project.id}/train/advanced`)}>
                {D.improveAdvanced}
              </Button>
              <span className="small muted">
                {trialOnly || (pretraining && pretraining !== 'used')
                  ? nextTraining
                  : D.improveAdvancedHint}
              </span>
            </li>
            {canCompare && (
              <li>
                <Button onClick={() => navigate(operatePath(project.id, 'model'))}>
                  {D.improveCompare}
                </Button>
                <span className="small muted">{D.improveCompareHint}</span>
              </li>
            )}
          </ul>
        </div>
      )}
    </section>
  );
}

/** 사진별 평가 수와 다른 분모다. 어느 부품을 몇 개 확인했는지 알 때만 상한을 함께 쓴다. */
export function partBound(
  evidence:
    (Pick<PassEvidence, 'upper95' | 'defects' | 'misses'> & { field?: unknown }) | null | undefined,
): string | null {
  if (!evidence) return null;
  const { defects, misses, upper95, field } = evidence;
  if (
    defects == null ||
    defects <= 0 ||
    misses == null ||
    misses < 0 ||
    misses > defects ||
    upper95 == null ||
    !(upper95 > 0 && upper95 <= 1)
  )
    return null;
  return D.missedUpper(!!field, defects, misses, percentText(upper95, 'up'));
}

/**
 * "무엇을 놓치는가" 칸의 숫자. 놓친 수와 전체(검증 불량 사진 수 또는 불량 위치 수)로 만든다.
 * 전체가 0이면 놓친 불량을 잴 수 없다고 쓰고 나쁜 쪽으로 표시한다.
 */
export function missedFigure(
  missed: number | undefined,
  total: number | null | undefined,
  unit: string,
  note: string | null,
): MissedFigure | null {
  if (total === 0)
    return { value: D.unmeasured, line: D.missedUnknown, note, bad: true, unknown: true };
  if (missed === undefined) return null;
  return {
    value: D.missedValue(missed, total ?? 0, unit),
    line:
      missed > 0
        ? total
          ? D.missedSome(shareText(missed, total))
          : D.missedNoTotal
        : D.missedNone,
    note,
    bad: missed > 0,
  };
}

/**
 * 검출·분할의 "무엇을 놓치는가". 서버의 평가 사실이 있으면 다른 화면(운영 준비, 지정 창, 모델 목록, 보고서)과
 * 같은 놓친 불량(합격으로 볼 불량 사진)이 큰 숫자이고, 위치를 찾지 못한 불량 사진은 제 이름으로 한 줄 따로 적는다.
 * 위치만 놓쳐도 칸은 나쁜 쪽(bad)이다. 그때는 두 수를 같은 크기로 적고, 나쁨 표시는 0장이 아니라 위치 수에 둔다(places).
 */
export function denseMissedFigure(
  facts: { missed: number; defects: number; missedLocations?: number | null },
  note: string | null,
): MissedFigure | null {
  const figure = missedFigure(facts.missed, facts.defects, '장', note);
  const locations = facts.missedLocations ?? null;
  if (!figure || locations === null) return figure;
  return {
    ...figure,
    locations: C.locationsPhotos(locations),
    places: facts.missed === 0 && locations > 0 ? locations : null,
    bad: figure.bad || locations > 0,
  };
}
