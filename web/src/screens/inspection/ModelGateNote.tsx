import { hasTrainedModel, modelInputBlocked } from '../../domain/tasks';
import { Button } from '../../components/Button';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  refreshInspectionPolicy,
  useResults,
  useResultsChecking,
  type Project,
} from '../../api';
import { numberedModelTitle } from '../../domain/modelNames';
import { gateForbids, modelGate, type ModelGate } from '../../domain/nextStep';
import { operation as O, overview } from '../../messages.operation';
import type { PassEvidence } from '../../api/passEvidence';
import { evidence as E } from '../../messages.evidence';
import { useRelease } from '../../api/release';
import { inspection as M, result } from '../../messages';
import { release } from '../../messages.release';
import { matchesResultModel, useResultModel } from '../result/useResultModel';
import { segmentationReading } from '../result/SegmentationReview';

/**
 * 검사 시작 화면이 읽는 결과 화면의 판단: 검사 금지(약한 위치, 승인된 사전 학습 파일 없음), 처음부터 학습, 보류.
 * 결과를 아직 받지 못했으면 pending이고, 그동안 시작 단추는 막는다.
 */
export function useModelGate(project: Project) {
  const qc = useQueryClient();
  const knownHold = modelInputBlocked(project);
  const trained = hasTrainedModel(project) && !knownHold;
  const results = useResults(project.id, trained);
  const checking = useResultsChecking(project.id);
  const { items, usedId: id, choice, models } = useResultModel(project, trained);
  const selected = items.find((item) => item.id === id);
  const r = results.data;
  const changed = !matchesResultModel(project, models.data, r?.selection);
  const evidence = r?.passEvidence ?? project.passEvidence ?? null;
  const reading =
    r?.dense ??
    (r?.segmentation ? segmentationReading(r.segmentation, evidence?.reason).reading : null);
  return {
    choice,
    name: id ? numberedModelTitle(selected ?? { id }) : null,
    blocked: knownHold || (trained && r?.inputFormatBlocked === true),
    hasModel: trained && !r?.inputFormatBlocked,
    gate: modelGate({ reading, evidence }),
    criterion: evidence?.passCriterion,
    pending:
      trained &&
      (results.isPending ||
        (changed && (results.isFetching || models.isFetching)) ||
        (results.isFetching && (!results.isFetchedAfterMount || results.isError))),
    checking,
    failed: trained && (results.isError || changed),
    failureMessage: changed
      ? M.gateUnavailable
      : results.error instanceof ApiError && results.error.code === 'training_history_unavailable'
        ? results.error.message
        : M.gateUnavailable,
    retry: () => void refreshInspectionPolicy(qc, project.id),
  };
}

/** 모델 결과를 읽는 동안과 읽지 못했을 때도 시작 단추 옆에 이유와 복구 수단을 둔다. */
export function GateStatus({
  state,
  otherwise,
}: {
  state: ReturnType<typeof useModelGate>;
  otherwise: string;
}) {
  if (state.pending)
    return (
      <span className="why" role="status">
        {state.checking ? result.checking : M.gateChecking}
      </span>
    );
  if (state.failed)
    return (
      <div className="row" role="alert">
        <span className="why">{state.failureMessage}</span>
        <Button size="sm" onClick={state.retry}>
          {M.gateRetry}
        </Button>
      </div>
    );
  return <span className="why">{gateForbids(state.gate) ? M.gateBlocked : otherwise}</span>;
}

/** 검사 시작 첫 카드의 한 줄. 결과 화면 제목·자동 합격과 같은 말이다. */
export function ModelGateLine({
  gate,
  criterion,
  sorting,
}: {
  gate: ModelGate;
  sorting: boolean;
  criterion?: PassEvidence['passCriterion'];
}) {
  const { automaticPass } = useRelease();
  // 종류 분류에서는 합격 기준만 제외한다. 검사 금지와 사전 학습 안내는 그대로 적용한다.
  if (sorting && !gateForbids(gate)) {
    return gate === 'scratch' ? (
      <p className="small" role="status">
        {O.sorting.scratch}
      </p>
    ) : null;
  }
  if (!gate && !criterion) return null;
  const storedHeld = gate === 'held' && criterion?.rule === 'stored_evaluation';
  const status = storedHeld
    ? automaticPass
      ? M.gate.storedHeld
      : M.gate.storedMet
    : gate === 'held' && !automaticPass
      ? null
      : gate === 'scratch'
        ? E.summary.held.scratch_initialization
        : gate && M.gate[gate];
  return (
    <p className={gateForbids(gate) ? 'use-verdict bad' : 'small'} role="status">
      {status}
      {!automaticPass && !gateForbids(gate) && (
        <span className={status ? 'note-line' : undefined}>{release.automaticPass}</span>
      )}
      {automaticPass &&
        !sorting &&
        criterion &&
        !storedHeld &&
        !(gate && criterion.rule === 'held') && (
          <span className="note-line">
            {gate === 'held' && criterion.rule === 'manager_exception'
              ? overview.passCriterion.storedException
              : overview.passCriterion[criterion.rule]}
          </span>
        )}
      {!sorting && criterion?.reason && (
        <span className="note-line">
          {overview.passCriterion.reason} · {criterion.reason}
        </span>
      )}
    </p>
  );
}
