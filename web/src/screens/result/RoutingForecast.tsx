import { dailyForecast, noGoodPass, workloadRange } from '../../domain/workloadRange';
import { goodUnknown, reviewLoad } from '../../domain/resultDecision';
import { judgedAgain } from '../../domain/resultUse';
import { useId } from 'react';
import { regionHold } from '../../messages.region';
import { Link } from 'react-router-dom';
import { useRoutingForecast, type RoutingForecast } from '../../api/routingForecast';
import { useRelease } from '../../api/release';
import type { Project } from '../../api/types';
import { release } from '../../messages.release';
import { result2 } from '../../messages.result2';
import { common } from '../../messages';
import { record } from '../../messages.record';
import { classReview, routing as M } from '../../messages.routing';
import { evidence as E, offeredAdvice, routingHold } from '../../messages.evidence';
import '../../styles/routing.css';
import { ForecastBasis } from '../operation/ForecastBasis';
import { calibration as C } from '../../messages.calibration';
import { countScope } from '../../messages.counts';
import { reviewText } from '../../domain/reviewCount';
import { neverOpens } from '../../domain/nextStep';

/**
 * 지금 설정이 사람에게 보내는 양과 자동 합격에 아직 없는 근거, 그 근거를 얻는 가장 빠른 정당한 방법.
 * 숫자는 서버가 저장된 평가를 검사와 같은 판정 규칙으로 나눈 값이다 (backend/api/v2/routing_forecast.py).
 * 결과 확인(자동 합격 블록)과 운영 모델 지정 대화상자가 함께 쓴다. 어떤 설정도 보류된 합격을 합격으로 바꾸지 않는다.
 */
/**
 * summary: 접힌 자동 합격 카드의 한 줄(하루 양만). 카드는 짧은 상태 표시로 두고 숫자는 근거 보기 안에 둔다.
 * full: 펼친 카드. 하루 양의 근거, 평가 사진 내역, 남은 근거, 가장 빠른 방법.
 * dialog: 운영 모델 지정 대화상자. 하루 양, 남은 근거, 가장 빠른 방법 (평가 사진 내역은 위 표가 대신한다).
 */
export type ForecastVariant = 'summary' | 'full' | 'dialog';

export function ForecastStatus({ query }: { query: ReturnType<typeof useRoutingForecast> }) {
  if (query.isFetching) return <span role="status">{M.loading}</span>;
  if (query.isError)
    return (
      <span role="status">
        {query.preparing ? M.preparing : M.failed}{' '}
        <button type="button" className="link" onClick={() => void query.refetch()}>
          {common.retry}
        </button>
      </span>
    );
  return null;
}

/** 판정 요약과 지정 창에서 같은 기준으로 계산한 1,000장당 운영 검사 예상량을 보인다. */
export function ReviewFigure({
  query,
  trial,
  fallback,
  dialog = false,
}: {
  query: ReturnType<typeof useRoutingForecast>;
  trial: boolean;
  fallback?: string | null;
  dialog?: boolean;
}) {
  const D = result2.decision;
  const f = query.isError || query.isFetching ? undefined : query.data;
  const ev = f?.evaluation;
  const { per, all, gap } = reviewLoad(f);
  const unknown = !all && goodUnknown(f);
  const { range, only, none } = workloadRange(f);
  return (
    <>
      <span className="decision-q">{D.review}</span>
      {query.isFetching || query.isError ? (
        <span className="decision-sub">
          {dialog ? (
            <ForecastStatus query={query} />
          ) : (
            <span role="status">
              {query.isFetching ? M.loading : query.preparing ? M.preparing : M.failed}
            </span>
          )}
        </span>
      ) : f?.evaluationOrientation ? (
        <>
          <strong className="decision-num">
            {record.reevaluateFirst(f.evaluationOrientation)}
          </strong>
          <span className="decision-sub">{record.reevaluateWhy(f.evaluationOrientation)}</span>
        </>
      ) : f?.holdReason === 'normal_label_required' ||
        f?.holdReason === 'normal_label_changed' ||
        f?.regionHold === 'inspection_region_normal_changed' ? (
        <>
          <strong className="decision-num">{M.deferred}</strong>
          <span className="decision-sub">
            {f.holdReason === 'normal_label_required'
              ? E.summary.held.normal_label_required
              : M.normalChanged}
          </span>
        </>
      ) : (f?.regionMismatch || f?.regionHold) && !(judgedAgain(f) && ev) ? (
        <>
          <strong className="decision-num">{M.deferred}</strong>
          <span className="decision-sub">
            {f.regionHold === 'inspection_region_hidden'
              ? regionHold[f.regionHold]
              : f.regionMismatch
                ? M.regionMismatch[f.regionMismatch]
                : f.regionEvaluation
                  ? M.previousLabels
                  : regionHold[f.regionHold!]}
          </span>
        </>
      ) : none ? (
        <strong className="decision-num warn-text">{noGoodPass}</strong>
      ) : gap ? (
        <>
          <strong className="decision-num">{M.deferred}</strong>
          <span className="decision-sub">{M.missingSample(gap, ev?.split)}</span>
        </>
      ) : per !== null ? (
        <>
          <strong className="decision-num">
            {all ? D.reviewAll : only ? (range ?? M.deferred) : D.reviewValue(per)}
          </strong>
          {!all && !only && range && <strong>{range}</strong>}
          <span className="decision-sub">
            {all ? (f?.auditPercent === 100 ? D.reviewAllSub : D.reviewHeldAll) : D.reviewSub}
          </span>
          {ev &&
            ev.good != null &&
            ev.goodRejected != null &&
            ev.goodRejected > 0 &&
            ev.goodRejected <= ev.good && (
              <strong
                className={
                  ev.goodRejected === ev.good ? 'decision-sub all-good-rejected' : 'decision-sub'
                }
              >
                {M.goodAtRisk(ev.good, ev.goodRejected, ev.split)}
              </strong>
            )}
          {!all && ev && ev.photos > 0 && (
            <span className="decision-sub">
              {M.workload(ev.photos, reviewText(ev), ev.rejectSample, ev.split)} (
              {f?.held ? countScope.held : countScope.allowed})
            </span>
          )}
          {unknown && <span className="decision-sub">{M.goodUnknown(ev?.split)}</span>}
          {trial && (f?.auditPercent ?? 0) > 0 && <span className="decision-sub">{M.trial}</span>}
        </>
      ) : (
        <span className="decision-sub">{fallback || D.reviewNone}</span>
      )}
    </>
  );
}

/** 결과의 접은 상세 수치 안에 두는 재검 예상량. 합격과 불합격을 가르는 모든 유형의 결과가 함께 쓴다. */
export function ReviewEstimate({ project }: { project: Project }) {
  const query = useRoutingForecast(project.id, project.activeModelId ?? project.latestModelId);
  const trial = !project.activeModelId;
  return (
    <div className="review-figure" data-figure="review" data-trial={trial}>
      <ReviewFigure query={query} trial={trial} />
    </div>
  );
}

export function RoutingForecastBlock({
  projectId,
  modelId,
  variant,
  designationBlocked,
  note,
  afterDesignation,
}: {
  afterDesignation?: boolean;
  designationBlocked?: string;
  /** 지정 창의 예상 맨 앞에 더할 한 문장 */
  note?: string | null;
  projectId: string;
  modelId: string | null | undefined;
  variant: ForecastVariant;
}) {
  const query = useRoutingForecast(projectId, modelId);
  const titleId = useId();
  if (!modelId) return null;
  if (query.isFetching || query.isError)
    return variant === 'dialog' ? null : (
      <p className={variant === 'summary' ? 'routing-summary' : 'small muted routing-forecast'}>
        <ForecastStatus query={query} />
      </p>
    );
  if (!query.data) return null;
  return (
    <ForecastView
      afterDesignation={afterDesignation}
      designationBlocked={designationBlocked}
      note={note}
      forecast={query.data}
      variant={variant}
      titleId={titleId}
      projectId={projectId}
    />
  );
}

export function ForecastView({
  forecast: f,
  variant,
  titleId,
  projectId,
  designationBlocked,
  note,
  afterDesignation,
}: {
  afterDesignation?: boolean;
  /** 지정할 수 없는 이유. 지정 창은 위에서 이미 말하므로 예상에 다시 적지 않는다. */
  designationBlocked?: string;
  note?: string | null;
  forecast: RoutingForecast;
  variant: ForecastVariant;
  titleId: string;
  projectId?: string;
}) {
  const { automaticPass } = useRelease();
  const unavailable = f.field?.deletedReview;
  const holdNotice =
    unavailable && f.holdReason === 'overdue_audit'
      ? E.field.deletedOverdue
      : routingHold(f.holdReason);
  if (f.holdReason === 'normal_label_changed' || f.holdReason === 'normal_label_required')
    return variant === 'summary' ? null : (
      <p className="routing-forecast" data-testid="routing-forecast">
        {holdNotice}
      </p>
    );
  const ev = f.evaluation;
  const daily = f.daily;
  const { all, gap } = reviewLoad(f);
  const unknown = !all && goodUnknown(f);
  const allBySampling = all && f.auditPercent === 100;
  const { none, only, dailyRange } = workloadRange(f);
  const dailyText = dailyForecast(f, afterDesignation);
  // 지정 창은 위에서 같은 말을 이미 한다.
  const orientationNote = f.evaluationOrientation && variant !== 'dialog' && (
    <>
      <strong>{record.reevaluateFirst(f.evaluationOrientation)}.</strong>{' '}
      {record.reevaluateWhy(f.evaluationOrientation)}
    </>
  );
  // 불량 사진을 더 넣거나 현장에서 더 확인해도 열리지 않는다. 그 안내 대신 이유를 보인다.
  const learned = f.trainingOrientation;
  const orientationHold = learned || f.evaluationOrientation;
  const regionNote = (f.regionMismatch || f.regionHold) && (
    <>
      {variant !== 'summary' &&
        (f.regionMismatch && f.regionHold !== 'inspection_region_hidden'
          ? M.regionMismatch[f.regionMismatch]
          : f.regionHold && regionHold[f.regionHold])}
      {projectId && variant !== 'dialog' && (
        <>
          {' '}
          <Link className="region-check-link" to={`/p/${projectId}/settings/region`}>
            {M.regionLink}
          </Link>
        </>
      )}
    </>
  );
  if (variant === 'summary')
    return orientationNote || regionNote || dailyText ? (
      <p className="routing-summary" data-testid="routing-forecast">
        {!regionNote && !none && !gap && daily && (
          <span className="small muted">
            {daily.source === 'recent' ? M.volumeRecent(daily.days) : M.volumeExample} ·{' '}
          </span>
        )}
        {orientationNote || regionNote || dailyText}
        {!regionNote &&
          !none &&
          !only &&
          !all &&
          !gap &&
          daily?.toPersonLow != null &&
          daily.toPersonHigh != null && (
            <span className="small muted">
              {' '}
              {C.dailyRange(daily.toPersonLow, daily.toPersonHigh)}
            </span>
          )}
      </p>
    ) : null;
  const compact = variant === 'dialog';
  const rotated = f.holdReason === 'rotated_pass_not_offered';
  const stored = f.stored;
  const field = f.field;
  const fastest =
    orientationHold || f.modelUse?.code === 'not_usable' || holdNotice || designationBlocked
      ? []
      : (f.fastest ?? []);
  const tabled = !compact && !!f.progress;
  // 합격 기준을 정하지 못하는 모델은 사진이나 확인을 더해도 열리지 않으므로 모자란 근거를 세지 않는다.
  const missing =
    !neverOpens(f.holdReason) && ((!!stored && !stored.met) || (!!field && !field.met));
  return (
    <section className="routing-forecast" aria-labelledby={titleId} data-testid="routing-forecast">
      <h3 id={titleId} className="h4">
        {M.title}
      </h3>
      {rotated && (
        <p className="small">
          <strong>{holdNotice}</strong>
        </p>
      )}
      {note && <p className="small">{note}</p>}
      {orientationNote && <p className="routing-daily">{orientationNote}</p>}
      {regionNote ? (
        <p className="routing-daily">{regionNote}</p>
      ) : gap || none || only ? (
        <p className="routing-daily">
          <strong>{dailyText}</strong>
        </p>
      ) : (
        daily && (
          <p className="routing-daily">
            <strong>{dailyText}</strong>{' '}
            {compact && !all && dailyRange && <strong>{dailyRange} </strong>}
            <span className="small muted">
              {daily.source === 'recent'
                ? all
                  ? M.basisAll(daily.days)
                  : M.dailyBasisRecent(daily.days)
                : M.dailyBasisExample(daily.photos, all)}
            </span>
          </p>
        )
      )}
      {unknown && !regionNote && !none && <p className="small">{M.goodUnknown(ev?.split)}</p>}
      {!compact && <ForecastBasis forecast={f} projectId={projectId} />}
      <p className="small">{allBySampling ? M.samplingAll : f.held ? M.held : M.opened}</p>
      {ev && !compact && (
        <dl className="routing-breakdown" aria-label={M.breakdownTitle(ev.photos, ev.split)}>
          <div>
            <dt>
              {M.breakdownTitle(ev.photos, ev.split)} (
              {f.held ? countScope.held : countScope.allowed})
            </dt>
            <dd>
              <span className="routing-count pass">
                {/* 자동 합격이 보류된 동안 합격으로 센 사진은 자동 합격이 아니다 */}
                {all || (f.held && ev.passed > 0)
                  ? M.passCandidates(ev.passed)
                  : M.breakdownPass(ev.passed)}
              </span>
              <span className="routing-count fail">
                {all ? M.rejectCandidates(ev.rejected) : M.breakdownReject(ev.rejected)}
              </span>
              <span className="routing-count review">{reviewText(ev)}</span>
              {!all && (
                <span className="routing-count">
                  {f.held ? M.breakdownSample(ev.rejectSample) : M.breakdownAudit(ev.rejectSample)}
                </span>
              )}
            </dd>
          </div>
        </dl>
      )}

      {ev && !compact && (!all || allBySampling) && (
        <p className="small muted">
          {allBySampling ? M.samplingInherited : M.sampleSetting(f.auditPercent)}
        </p>
      )}
      {holdNotice && !rotated && holdNotice !== release.automaticPass && (
        <p className="small">
          <strong>{holdNotice}</strong>
          {/* 결과 확인에서는 근거 보기가 이 문장을 말한다 */}
          {compact && f.holdReason && neverOpens(f.holdReason) && (
            <> {offeredAdvice(automaticPass, f.holdReason, f.remedy)}</>
          )}
        </p>
      )}
      {unavailable && variant === 'dialog' && <p className="small">{E.field.deletedReview}</p>}
      {designationBlocked && variant !== 'dialog' && <p className="small">{designationBlocked}</p>}
      {learned && variant !== 'dialog' && (
        <p className="small" data-testid="routing-training">
          <strong>{record.trainingHold(learned)}</strong>
        </p>
      )}
      {automaticPass &&
        f.held &&
        !orientationHold &&
        f.holdReason !== 'rotated_pass_not_offered' &&
        (missing || (!designationBlocked && !holdNotice && !f.regionMismatch && !f.regionHold)) && (
          <div className="routing-missing">
            {/* 결과 화면은 같은 카드의 조건 표(PassProgress)가 남은 근거를 보인다. 두 번 적지 않는다. */}
            {!tabled && <h4 className="routing-sub">{M.missingTitle}</h4>}
            {tabled ? null : !missing ? (
              f.regionMismatch !== 'held' && <p className="small">{M.nothingMissing}</p>
            ) : (
              <ul className="routing-list small">
                {stored &&
                  (stored.certification?.reason === 'reevaluated' ? (
                    <li>{stored.certification.notice}</li>
                  ) : stored.defects === 0 || stored.missed == null ? (
                    <li>{M.storedUnmeasured(stored.minimum)}</li>
                  ) : (
                    <li>
                      {stored.misclassifiedDefects != null && (
                        <strong className={stored.misclassifiedDefects ? 'warn-text' : undefined}>
                          {classReview.count(stored.misclassifiedDefects)} ·{' '}
                        </strong>
                      )}
                      {stored.split === 'val' && <>{M.validationExcluded} </>}
                      {M.storedLine(stored.defects, stored.minimum, stored.missed, stored.units)}
                      {!!stored.missedLocations &&
                        ` · ${M.storedLocations(stored.missedLocations)}`}
                      <span className="muted">
                        {' — '}
                        {stored.met
                          ? M.storedMet
                          : stored.misclassifiedDefects
                            ? M.classBlocked
                            : stored.missed
                              ? M.storedMissed
                              : stored.missedLocations
                                ? M.storedMissedLocations
                                : (stored.certification?.notice ??
                                  M.storedNeed(stored.needed))}{' '}
                        {stored.certification?.basis}
                      </span>
                    </li>
                  ))}
                {field && (
                  <li>
                    {(!field.waiting || field.confirmed > 0 || field.missed > 0) &&
                      M.fieldLine(field.confirmed, field.missed)}
                    {unavailable ? (
                      <> {E.field.deletedCount}</>
                    ) : (
                      field.waiting && <> {M.fieldPending}</>
                    )}
                    {/* 필요한 묶음 수를 서버가 주지 않으면(다른 보류 사유) 갖추었다고 말하지 않는다 */}
                    {(field.met || (!unavailable && field.needed != null)) && (
                      <span className="muted">
                        {' — '}
                        {field.met ? M.fieldMet : M.fieldNeed(field.needed ?? 0)}
                      </span>
                    )}
                  </li>
                )}
              </ul>
            )}
            {fastest.length > 0 && (
              <>
                <h4 className="routing-sub">{M.fastestTitle}</h4>
                <ol className="routing-list small">
                  {fastest.map((step) => (
                    <li key={step}>
                      {step === 'add_defects_and_retrain'
                        ? M.fastest.add_defects_and_retrain(
                            f.defectPhotosToAdd ?? null,
                            stored?.minimum ?? 30,
                          )
                        : M.fastest[step]}
                    </li>
                  ))}
                </ol>
                {fastest.some(
                  (s) => s === 'add_defects_and_retrain' || s === 'retrain_without_misses',
                ) &&
                  field && <p className="small muted">{M.retrainResets}</p>}
              </>
            )}
            <p className="small muted">{M.never}</p>
          </div>
        )}
    </section>
  );
}
