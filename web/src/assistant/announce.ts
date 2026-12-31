import { assistant as M } from '../messages';
import { approvalPreview } from './approvalPreview';
import { describeStep } from './describe';
import { startJobKind } from './jobProgress';
import { inspectionSnapshot, isInspectionReading, isInspectionStart } from './inspectionProgress';
import { stepFile } from './downloads';
import { removalNeedsAttention } from './removal';
import { copyNeedsAttention } from './operationApproval';
import { replyText } from './reply';
import { cancelledAdvice } from './stopAdvice';
import type { RunState } from './types';
import { filePrompt } from './filePrompt';
import { isRevisionError } from './sync';
import { assistantLocal as L } from '../messages.assistantLocal';
import { withLabels, type Timeline, type TimelineItem } from './timeline';

/**
 * 스크린리더에 알릴 문장을 고른다. 목록 전체를 다시 읽게 하지 않고, 이전 상태와 달라진 항목만 짧게 알린다.
 * 반환: 새 서명표와 알릴 문장들 (순서대로).
 */
export type Signatures = Record<string, string>;

function signature(item: TimelineItem): string {
  switch (item.kind) {
    case 'step':
      if (item.result?.readProblem === 'disk_nearly_full') return 'storage';
      if (item.tool === 'get_job' && item.status !== 'failed')
        return 'job:' + (item.progress?.state ?? item.status);
      if (isInspectionReading(item.tool) && item.result) {
        const s = inspectionSnapshot(item.result);
        const terminal =
          s.state === 'completed' ||
          s.state === 'needs_review' ||
          s.state === 'aborted' ||
          s.state === 'failed';
        const counts =
          terminal || s.state === 'paused'
            ? [s.pending, s.blocked, s.progress?.left, s.queue].join(':')
            : '';
        return `inspection:${item.status}:${s.state}:${s.inconsistent}:${counts}`;
      }
      return `step:${item.status}`;
    case 'question':
      return `question:${item.answer === null ? 'open' : 'answered'}`;
    case 'approval':
      return `approval:${item.notExecuted ?? item.decision ?? 'open'}`;
    case 'files':
      return `files:${item.attached === null ? 'open' : 'attached'}`;
    default:
      return item.kind;
  }
}

function sentence(item: TimelineItem, t: Timeline, project: string | null): string | null {
  switch (item.kind) {
    case 'step': {
      if (item.result?.readProblem === 'disk_nearly_full')
        return describeStep(item, t).lines.join(' ');
      if (
        item.tool === 'get_job' &&
        item.status !== 'failed' &&
        (item.status === 'running' ||
          item.progress?.state === 'running' ||
          item.progress?.state === 'queued')
      )
        return null;
      const text = describeStep(item, t);
      if (item.status === 'running')
        return isInspectionStart(item.tool) || startJobKind(item.tool) || item.tool === 'cancel_job'
          ? L.sendingRequest(text.title)
          : M.stepAnnounceStart(text.title);
      if (text.accepted) return [text.title + '.', ...text.lines].join(' ');
      if (
        text.attention &&
        (item.tool === 'get_job' || item.tool === 'cancel_job' || startJobKind(item.tool))
      )
        return [text.title, text.attention + '.', ...text.lines].join(' ');
      const file = stepFile(item, project, t);
      if (file === null) return L.download.unavailable;
      if (file)
        return [
          file.kind.receive(file.format.toUpperCase()),
          L.download.ready + '.',
          L.download.prepare,
        ].join(' ');
      if (
        removalNeedsAttention(item) ||
        (item.tool === 'revoke_inference_key' && item.status === 'done') ||
        (item.tool === 'operation_trends' && item.status === 'done')
      )
        return [text.title, ...text.lines].join(' ');
      if (copyNeedsAttention(item))
        return [text.title, L.operation.checkCount + '.', ...text.lines].join(' ');
      if ((isInspectionReading(item.tool) && item.status === 'done') || text.attention)
        return [text.title, ...text.lines].join(' ');
      const head =
        item.status === 'done' ? M.stepAnnounceDone(text.title) : M.stepAnnounceFailed(text.title);
      if (
        ['list_inspections', 'inspection_results', 'decisions', 'search_decisions'].includes(
          item.tool,
        )
      )
        return [head, ...text.lines].join(' ');
      // 권한·충돌·공간 부족의 원인과 조치는 끝맺음에서 알린다. 결과와 오류가 따로 올 수 있다.
      if (
        item.status === 'failed' &&
        (item.httpStatus === 403 ||
          item.httpStatus === 409 ||
          item.httpStatus === 412 ||
          item.httpStatus === 507)
      )
        return head;
      return [head, ...text.lines.filter((_, i) => i === 0 || text.warningLines?.includes(i))].join(
        ' ',
      );
    }
    case 'question':
      return item.answer === null ? `${M.question.heading}. ${replyText(t, item).body}` : null;
    case 'approval': {
      if (item.notExecuted) return M.approval[item.notExecuted];
      if (item.decision !== null)
        return item.decision === 'approved' ? M.approval.approved : M.approval.rejected;
      // 확인할 수 없는 대상은 화면의 경고가 직접 알린다. 실행을 권하거나 명단을 읽지 않는다.
      const preview = approvalPreview(item, project);
      if (preview.warning) return null;
      if (item.tool === 'cancel_job' && preview.lines)
        return [
          M.approval.heading + '.',
          L.jobApproval.ask,
          item.target.projectName,
          ...preview.lines,
        ].join(' ');
      if ((item.tool === 'delete_project' || item.tool === 'revoke_inference_key') && preview.lines)
        return [M.approval.heading + '.', item.target.projectName, ...preview.lines].join(' ');
      if (preview.verification)
        return [
          M.approval.heading + '.',
          item.text,
          ...(preview.lines ?? []),
          L.decision.verifyInstruction,
        ].join(' ');
      return `${M.approval.heading}. ${item.tool === 'patch_project' ? L.project.approve : withLabels(t, item.text)}`;
    }
    case 'files': {
      const { heading, lead } = filePrompt(item.purpose);
      return item.attached === null
        ? `${heading}. ${lead}`
        : item.purpose === 'import_labels'
          ? L.requestFiles.labelsAttached
          : M.files.attached;
    }
    case 'final': {
      const reply = replyText(t, item);
      return [M.final.heading + '.', reply.body, reply.note].filter(Boolean).join(' ');
    }
    case 'error':
      if (
        isRevisionError(item.code) ||
        item.code === 'disk_nearly_full' ||
        item.status === 412 ||
        item.status === 507
      )
        return null;
      return item.text;
    default:
      return null;
  }
}

export function announcements(
  previous: Signatures | null,
  t: Timeline,
  project: string | null = null,
  state?: RunState,
): { next: Signatures; messages: string[] } {
  const next: Signatures = {};
  const messages: string[] = [];
  for (const item of t.items) {
    const sig = signature(item);
    next[item.id] = sig;
    // 처음 받은 기록(다시 열기·이어 보기)은 한꺼번에 읽지 않는다.
    if (previous === null || previous[item.id] === sig) continue;
    const text =
      state === 'cancelled' && item.kind === 'final'
        ? M.endings.cancelled.title + '. ' + (cancelledAdvice(t) ?? M.endings.cancelled.body)
        : sentence(item, t, project);
    if (text) messages.push(text);
  }
  // 한 번에 너무 많이 읽지 않도록 마지막 세 개만
  return { next, messages: messages.slice(-3) };
}
