import { watchHistory } from '../../messages.inspect';
import { Link, useParams } from 'react-router-dom';
import {
  type Calibration,
  type RejectSafety,
  useCalibration,
  useRejectSafety,
} from '../../api/calibration';
import type { RejectStop } from '../../api/generated';
import { formatEventTime } from '../../domain/format';
import { Pill } from '../../components/Tag';
import type { InspectionRun } from '../../api';
import { WarningBox } from '../../components/Warning';
import { ReadFailure } from '../StorageReadNotice';
import { calibration as M } from '../../messages.calibration';
import { rejectRefit as R } from '../../messages.smallrows';
import { recordedModelName } from '../../domain/modelNames';
import { operatePath } from './paths';

/** 알림을 보낸 순간의 표본 수를 그 뒤에 확인한 표본 수와 섞지 않는다. */
function evidence(
  item: RejectSafety,
  trigger: RejectStop | null,
  current: boolean,
  at: string | null,
) {
  if (!item.suspended) return M.noticeCalibration;
  const matches =
    current && at && trigger?.modelId === item.modelId && trigger.suspendedAt === item.suspendedAt;
  const original =
    matches &&
    trigger.samples != null &&
    trigger.overturned != null &&
    (item.samplesAtStop == null ||
      (item.samplesAtStop === trigger.samples && item.overturnedAtStop === trigger.overturned))
      ? M.noticeTrigger(trigger.samples, trigger.overturned, item.pendingAtStop)
      : trigger?.modelId === item.modelId && current
        ? M.noticeTriggerUnknown
        : current && item.samplesAtStop && item.overturnedAtStop != null
          ? M.noticeTrigger(item.samplesAtStop, item.overturnedAtStop, item.pendingAtStop)
          : null;
  return [
    original,
    !current && M.noticePrevious,
    M.noticeSample(item.samples, item.overturned, current),
  ]
    .filter(Boolean)
    .join(' ');
}

/**
 * 기준을 다시 맞추려면 더 확인해야 하는 사진 수. 서버의 `ready`는 확인한 사진 수만 보므로 두 수를 따로 견준다.
 * 이 모델에서 기준 맞춤을 쓸 수 없거나 아직 읽지 못했으면 아무 말도 하지 않는다.
 */
export function refitNeeds(c: Calibration | undefined) {
  if (!c?.available) return null;
  const photos = Math.max(0, c.minimumPhotos - c.confirmed);
  const rejects = Math.max(0, c.minimumRejectCandidates - c.confirmedRejectCandidates);
  return { photos, rejects, possible: c.ready && !photos && !rejects };
}

/**
 * 자동 불합격 중지 알림. 불합격 표본에서 양품이 기준보다 많이 나왔거나(calibration.py의 안전 장치),
 * 기준 맞춤에서 확인 없는 불합격을 멈춘 모델이 있으면 보인다. `modelId`를 주면 그 모델만 본다.
 */
export function useRejectSafetyNotice({
  projectId,
  modelId,
  activeModelId,
  activeRejectStop,
  canDesignate = false,
  withAction = true,
  compact = false,
}: {
  projectId?: string;
  modelId?: string;
  activeModelId?: string | null;
  activeRejectStop?: RejectStop | null | undefined;
  canDesignate?: boolean;
  withAction?: boolean;
  compact?: boolean;
}) {
  const params = useParams();
  const id = projectId ?? params.projectId ?? '';
  const query = useRejectSafety(id);
  const items = (query.data?.items ?? [])
    .filter((i) => !modelId || i.modelId === modelId)
    .sort((a, b) => Number(b.modelId === activeModelId) - Number(a.modelId === activeModelId));
  const showsDetail = !compact || query.isError;
  const fit = useCalibration(
    id,
    withAction && showsDetail && items.some((i) => i.modelId === activeModelId)
      ? activeModelId
      : null,
  );
  // 조회에 실패했으면 전에 읽은 수를 지금의 수로 말하지 않는다.
  const refit = fit.isSuccess ? fit.data : undefined;
  const needs = refitNeeds(refit);
  const trigger =
    activeRejectStop && activeRejectStop.modelId === activeModelId ? activeRejectStop : null;
  // 운영 현황과 표본 집계의 새로 고침 주기가 다르다. 조회가 늦어져도 이미 확인한 중지를 감추지 않는다.
  const missing = trigger && !items.some((i) => i.modelId === trigger.modelId && i.suspended);
  if (query.isLoading && !modelId && !missing)
    return {
      loading: (
        <p className="small muted" aria-live="polite">
          {M.noticeLoading}
        </p>
      ),
    };
  if (!items.length && !query.isError && !missing) return null;
  if (compact && !query.isError && !missing)
    return {
      loading: (
        <p className="held-note" role="status">
          <Pill tone="warn">{M.noticeTitle}</Pill> {M.short}
        </p>
      ),
    };
  const action = (inRow: boolean) =>
    withAction &&
    items.some((item) => item.modelId === activeModelId) && (
      <Link className={inRow ? 'btn sm' : 'btn'} to={operatePath(id, 'model/calibration')}>
        {canDesignate && (!refit || needs?.possible) ? M.noticeAction : M.noticeView}
      </Link>
    );
  return {
    title: items.length || missing ? M.noticeTitle : M.noticeFailed,
    count: items.length + Number(!!missing) || 1,
    action: action(true),
    render: (inRow: boolean) => (
      <div className="stack" data-testid="reject-safety-notice" role="status">
        {query.isError && (
          <ReadFailure
            error={modelId ? undefined : query.error}
            message={M.noticeFailed}
            onRetry={() => void query.refetch()}
          />
        )}
        {missing && (
          <WarningBox
            tone="warn"
            title={M.noticeModel(true, recordedModelName(null, trigger.modelId), inRow)}
            body={M.noticeUnconfirmed}
          />
        )}
        {items.map((item) => {
          const at = item.suspended ? formatEventTime(item.suspendedAt, true) : null;
          const title = modelId
            ? M.noticeTitle
            : activeModelId === undefined
              ? M.noticeUnknown(recordedModelName(null, item.modelId), inRow)
              : M.noticeModel(
                  item.modelId === activeModelId,
                  recordedModelName(null, item.modelId),
                  inRow,
                );
          return (
            <WarningBox
              key={item.modelId}
              tone="warn"
              title={at ? title + ' · ' + M.noticeTime(at) : title}
              body={evidence(item, trigger, query.isSuccess, at)}
            >
              {withAction && item.modelId === activeModelId ? (
                <>
                  {refit && needs && (needs.photos > 0 || needs.rejects > 0) && (
                    <div className="stack-sm refit-needs" data-testid="reject-refit-needs">
                      {needs.photos > 0 && <p>{R.photos(needs.photos)}</p>}
                      {needs.rejects > 0 && <p>{R.rejects(needs.rejects)}</p>}
                      <p className="small muted">
                        {R.counts(
                          refit.confirmed,
                          refit.minimumPhotos,
                          refit.confirmedRejectCandidates,
                          refit.minimumRejectCandidates,
                        )}
                      </p>
                    </div>
                  )}
                  {!inRow && action(false)}
                </>
              ) : undefined}
            </WarningBox>
          );
        })}
      </div>
    ),
  };
}

export function RejectSafetyNotice(props: Parameters<typeof useRejectSafetyNotice>[0]) {
  const notice = useRejectSafetyNotice(props);
  return notice?.loading ?? notice?.render?.(false) ?? null;
}

/** 검사 당시 자동 불합격이 중지되어 있었거나, 중지 때문에 재검에 보낸 사진이 있다. */
export const hasRejectStop = (run: InspectionRun) =>
  !run.trial &&
  run.mode !== 'sorting' &&
  (!!run.policy?.automaticRejectHeld || !!run.heldRejectReviewCount);

/** 접수 기록과 사진별 사유에만 근거한다. 나중에 풀리거나 다른 모델을 지정해도 이 숫자는 바뀌지 않는다. */
export function RejectStopWords({ run, compact }: { run: InspectionRun; compact?: boolean }) {
  const count = run.heldRejectReviewCount ?? 0;
  return (
    <>
      <Pill tone="warn">{M.historical}</Pill>
      {!compact && (
        <span>
          {count ? M.during(count) : run.modelSwitches?.length ? watchHistory.suspended : M.atStart}
        </span>
      )}
    </>
  );
}

export function RunRejectNotice({ run, compact }: { run: InspectionRun; compact?: boolean }) {
  if (!hasRejectStop(run)) return null;
  return (
    <p className="held-note">
      <RejectStopWords run={run} {...(compact ? { compact } : {})} />
    </p>
  );
}
