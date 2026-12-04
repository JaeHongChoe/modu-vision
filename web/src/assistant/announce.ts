import { assistant as M } from '../messages';
import { describeStep } from './describe';
import { withLabels, type Timeline, type TimelineItem } from './timeline';

/**
 * 스크린리더에 알릴 문장을 고른다. 목록 전체를 다시 읽게 하지 않고, 이전 상태와 달라진 항목만 짧게 알린다.
 * 반환: 새 서명표와 알릴 문장들 (순서대로).
 */
export type Signatures = Record<string, string>;

function signature(item: TimelineItem): string {
  switch (item.kind) {
    case 'step':
      return `step:${item.status}`;
    case 'question':
      return `question:${item.answer === null ? 'open' : 'answered'}`;
    case 'approval':
      return `approval:${item.decision ?? 'open'}`;
    case 'files':
      return `files:${item.attached === null ? 'open' : 'attached'}`;
    default:
      return item.kind;
  }
}

function sentence(item: TimelineItem, t: Timeline): string | null {
  switch (item.kind) {
    case 'step': {
      if (item.tool === 'get_job' && item.status === 'running') return null;
      const text = describeStep(item, t);
      if (item.status === 'running') return M.stepAnnounceStart(text.title);
      const head =
        item.status === 'done' ? M.stepAnnounceDone(text.title) : M.stepAnnounceFailed(text.title);
      return [head, text.lines[0]].filter(Boolean).join(' ');
    }
    case 'question':
      return item.answer === null ? `${M.question.heading}. ${withLabels(t, item.text)}` : null;
    case 'approval':
      return item.decision === null
        ? `${M.approval.heading}. ${withLabels(t, item.text)}`
        : item.decision === 'approved'
          ? M.approval.approved
          : M.approval.rejected;
    case 'files':
      return item.attached === null
        ? `${M.files.heading}. ${M.files.lead(item.purpose)}`
        : M.files.attached;
    case 'final':
      return `${M.final.heading}. ${withLabels(t, item.text)}`;
    case 'error':
      return item.text;
    default:
      return null;
  }
}

export function announcements(
  previous: Signatures | null,
  t: Timeline,
): { next: Signatures; messages: string[] } {
  const next: Signatures = {};
  const messages: string[] = [];
  for (const item of t.items) {
    const sig = signature(item);
    next[item.id] = sig;
    // 처음 받은 기록(다시 열기·이어 보기)은 한꺼번에 읽지 않는다.
    if (previous === null || previous[item.id] === sig) continue;
    const text = sentence(item, t);
    if (text) messages.push(text);
  }
  // 한 번에 너무 많이 읽지 않도록 마지막 세 개만
  return { next, messages: messages.slice(-3) };
}
