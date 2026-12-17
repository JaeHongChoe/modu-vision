import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { isInspectionReading, isInspectionStart } from './inspectionProgress';
import type { ApprovalItem, Timeline, pendingRequest } from './timeline';

const advice = L.stopAdvice;

function inspectionAdvice(tool: string, approval?: ApprovalItem) {
  if (
    tool === 'start_watch' ||
    tool === 'watch_control' ||
    (tool === 'cancel_inspection' && approval?.target.inspection?.watch === true)
  )
    return advice.watch;
  if (isInspectionStart(tool) || isInspectionReading(tool)) return advice.inspection;
  return undefined;
}

function lastStep(timeline?: Timeline) {
  const step = timeline?.items.findLast((item) => item.kind === 'step');
  if (!step || step.status === 'failed') return undefined;
  if (
    isInspectionReading(step.tool) &&
    ['aborted', 'failed', 'completed'].includes(String(step.result?.state))
  )
    return undefined;
  return step;
}

/** 도우미 요청과 서버 작업은 따로 중지한다. 학습을 실제로 중지할 수 있는 단계에서만 단추 이름을 안내한다. */
export function stopAdvice(
  timeline: Timeline | undefined,
  pending: ReturnType<typeof pendingRequest> | null,
  trainingJob: string | null,
) {
  if (pending?.kind === 'approval') {
    if (pending.tool === 'cancel_job') return L.jobApproval.pending;
    if (pending.tool === 'delete_project') return L.removal.stop;
    return inspectionAdvice(pending.tool, pending) ?? M.stopNote;
  }
  const step = lastStep(timeline);
  if (!step) return M.stopNote;
  if (step.tool === 'get_job' && step.job === 'training' && trainingJob) return advice.training;
  return inspectionAdvice(step.tool) ?? M.stopNote;
}

/** 승인 도중 도우미만 멈춘 경우, 검사 중지 요청이 승인되었다고 말하지 않는다. */
export function cancelledAdvice(timeline: Timeline) {
  // 서버는 미응답 승인 뒤에도 중단 사실을 final로 기록한다.
  const end = timeline.items.at(-1);
  const prior = end?.kind === 'final' ? timeline.items.at(-2) : end;
  if (prior?.kind === 'approval') {
    if (prior.tool === 'cancel_job' && prior.decision === null) return L.jobApproval.cancelled;
    if (prior.tool === 'cancel_inspection' && prior.decision === null)
      return advice.noApproval + ' ' + inspectionAdvice(prior.tool, prior);
    return undefined;
  }
  const last = lastStep(timeline);
  return last && inspectionAdvice(last.tool);
}
