import { useNamedModel } from './useResultModel';
import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApi, useCapabilities, useProject, type Project } from '../../api';
import { useRoutingForecast } from '../../api/routingForecast';
import { Button } from '../../components/Button';
import { PretrainedAdminLink, usePretrainedNeedsText } from '../../components/PretrainedPath';
import type { DenseReading } from '../../domain/denseReading';
import { inspectionBlock } from '../../domain/nextStep';
import { adviceOf, outdatedStep, stepOf, type UseStep } from '../../domain/resultUse';
import { apply as M, common } from '../../messages';
import { enhancement as EM } from '../../messages.enhancement';
import { result2 as R2 } from '../../messages.result2';
import { applyBar as AB } from '../../messages.review';
import { inspectionNeedsPretrained } from '../../messages.weak';
import { operatingStopped } from '../operation/FilesChangedNotice';
import { Reevaluate } from './EvaluationOrientationNotice';
import { ModelNote, RECORDS } from './ModelNote';

const D = R2.decision;

/**
 * 첫 카드의 단추: 채운 단추는 하나이고, 서버가 판단과 함께 고른 걸음을 따른다.
 * 놓친 불량이 있으면 검사보다 모델 개선이 먼저이고, 검사할 수 없는 모델에는 검사 단추를 두지 않는다.
 */
export function ApplyBar({
  projectId,
  missed,
  sorting = false,
  reading = null,
  outdated = false,
}: {
  projectId: string;
  /** 저장한 평가의 놓친 불량. 서버의 판단이 없을 때만 쓴다 */
  missed?: number | undefined;
  sorting?: boolean;
  /** 검출·분할 결과의 판단. 검사 금지이면 폴더 검사를 두지 않는다 */
  reading?: DenseReading | null;
  /** 저장한 평가가 지금의 조건과 다르다 */
  outdated?: boolean;
}) {
  const pinned = useNamedModel();
  const project = useProject(projectId).data;
  const navigate = useNavigate();
  const caps = useCapabilities();
  const forecast = useRoutingForecast(
    projectId,
    sorting || pinned ? null : (project?.activeModelId ?? project?.latestModelId),
  );
  const needsPretrained = usePretrainedNeedsText(inspectionNeedsPretrained);
  if (pinned || !project) return null;
  const checking = forecast.isFetching || forecast.isError;
  const changed = !sorting && (forecast.data?.regionMismatch || forecast.data?.regionHold);
  const measured = forecast.data?.regionEvaluation;
  const orientation = !sorting && !measured && forecast.data?.evaluationOrientation;
  const block = inspectionBlock(reading);
  const advice = checking || sorting ? null : adviceOf(project, forecast.data);
  // 사전 학습 파일이 없어 막힌 모델은 파일 등록이 먼저다. 저장한 평가를 쓸 수 없다는 말은 그보다 앞선다.
  // 저장한 결과가 검사를 금지하면 검사하라는 걸음도 따르지 않는다.
  const use =
    (block === 'pretrainedFile' && advice?.step !== 'evaluate' && advice?.step !== 'records') ||
    (block && advice && stepOf(advice).kind === 'inspect')
      ? null
      : advice;
  const lost = checking ? 0 : changed || orientation ? (measured?.missed ?? 0) : missed;
  const untrained = !!reading?.pretrained && reading.pretrained !== 'used';
  // 카드가 `다시 평가 필요`나 `다시 학습 필요`라고 하면 단추도 그 일을 한다.
  const outdatedNext = sorting ? null : outdatedStep(project, forecast.data);
  // 서버가 권한 일이 언제나 먼저다. 서버의 답이 없을 때만 저장한 평가로 고른다.
  const step: UseStep = use
    ? stepOf(use)
    : outdatedNext
      ? checking
        ? { kind: 'none' }
        : outdatedNext
      : block
        ? { kind: untrained ? 'advanced' : 'misses' }
        : untrained || lost
          ? { kind: untrained ? 'advanced' : 'misses' }
          : { kind: checking ? 'none' : 'inspect' };
  const forbidden = block !== null;
  const usable = !forbidden && use?.code !== 'not_usable' && !untrained;
  // 할 일이 바뀌면 단추도 새것이다: 누르는 사이에 바뀐, 보지 않은 일이 같은 단추로 눌리지 않는다.
  const go = (label: string, path: string, primary = true) => (
    <Button
      key={path + label}
      variant={primary ? 'primary' : 'default'}
      size="big"
      onClick={() => navigate(`/p/${projectId}/${path}`)}
    >
      {label}
    </Button>
  );
  const inspect = (primary: boolean) => (
    <Button
      key="inspect"
      variant={primary ? 'primary' : 'default'}
      size="big"
      disabled={!caps.inspection}
      onClick={() => navigate(`/p/${projectId}/operate/inspect`)}
    >
      {caps.inspection ? M.startInspection : common.buttonSoon(M.startInspection)}
    </Button>
  );
  let action: ReactNode;
  if (operatingStopped(project)) action = null;
  else if (step.kind === 'none') action = null;
  else if (step.kind === 'evaluate')
    action = <Reevaluate projectId={projectId} modelId={forecast.data?.modelId ?? null} filled />;
  else if (step.kind === 'records')
    action = (
      <Button variant="primary" size="big" onClick={openRecords}>
        {D.openRecords}
      </Button>
    );
  else if (block === 'pretrainedFile') action = <PretrainedAdminLink button />;
  else if (step.kind === 'photos') action = go(step.label, 'data');
  else if (step.kind === 'settings') action = go(D.openSettings, 'train/advanced/settings');
  else if (step.kind === 'install') action = <PretrainedAdminLink button />;
  else if (step.kind === 'advanced') action = go(D.improveAdvanced, 'train/advanced');
  else if (step.kind === 'misses') action = go(forbidden ? D.improveAdd : AB.addAndRetrain, 'data');
  else action = inspect(true);
  return (
    <ModelNote
      project={project}
      part="actions"
      pretrainedBlocked={block === 'pretrainedFile'}
      readiness={{
        lead: block === 'pretrainedFile' ? needsPretrained : '',
        caution: checking || step.kind !== 'inspect' || (!!use && use.code !== 'usable'),
        forbidden,
        unfit: use?.code === 'not_usable',
        improves: step.kind !== 'inspect',
        outdated,
        action,
        // 판정을 멈춘 모델로는 검사를 시작하라고 하지 않는다 (V15)
        secondary:
          usable && !operatingStopped(project) && step.kind !== 'inspect' ? inspect(false) : null,
      }}
    />
  );
}

/** 같은 화면 맨 아래에 접혀 있는 평가 기록을 펼치고 그리로 옮긴다. */
function openRecords() {
  const fold = document.querySelector<HTMLDetailsElement>(`#${RECORDS} > details`);
  if (!fold) return;
  fold.open = true;
  fold.scrollIntoView({ block: 'start', behavior: 'instant' });
  fold.querySelector('summary')?.focus({ preventScroll: true });
}

/** 결과 화면의 맨 아래: 지정 이력과 모델 기록. 단추는 첫 카드에 있다. */
export function ModelRecords({ project }: { project: Project }) {
  const pinned = useNamedModel();
  const hasSite = Boolean(useApi().site);
  const navigate = useNavigate();
  if (pinned) return null;
  return (
    <ModelNote
      project={project}
      part="records"
      record
      foldedActions={
        hasSite &&
        project.task !== 'anomaly' && (
          <Button size="sm" onClick={() => navigate(`/p/${project.id}/result/enhancement`)}>
            {EM.impactOpen}
          </Button>
        )
      }
    />
  );
}
