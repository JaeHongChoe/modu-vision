import { formatEventTime } from '../domain/format';
import { queue as Q } from '../messages.access';
import { assistantLocal as L } from '../messages.assistantLocal';
import { question as EQ } from '../messages.secondlabel';
import type { Verification } from './decisionApproval';
import type { ApprovalItem } from './timeline';

const R = L.reviewItem;
const readable = (v: unknown): v is string =>
  typeof v === 'string' &&
  !!v.trim() &&
  !/[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(v.replace(/[\n\r\t]/g, ''));
const record = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;

type Holder = { who: string; at: string; mine: boolean };

/** 지금 맡은 사람. 없으면 null, 읽을 수 없으면 undefined */
function holderOf(raw: unknown): Holder | null | undefined {
  if (raw === null) return null;
  const { who, at, mine } = record(raw) ?? {};
  const stamp = typeof at === 'string' ? formatEventTime(at) : null;
  return readable(who) && stamp && typeof mine === 'boolean' ? { who, at: stamp, mine } : undefined;
}

/**
 * 확인할 일의 항목을 맡거나 풀거나 넘겨받는 카드와 질문을 끝내는 카드. 서버가 이 사람의 목록에서 읽은 내용만 쓴다.
 * 두 사람 확인에서 먼저 확인한 사람과 그 의견은 서버가 보내지 않으며, 카드도 말하지 않는다. 하나라도 읽을 수 없으면 null이다.
 */
export function reviewItemChange(
  { target }: Pick<ApprovalItem, 'target'>,
  person: (name: string) => string,
): { lines: string[]; verification?: Verification } | null {
  const view = record(target.reviewItem);
  if (!view || typeof view.listed !== 'boolean' || typeof view.kind !== 'string') return null;
  const list = Object.hasOwn(Q.kinds, view.kind)
    ? Q.kinds[view.kind as keyof typeof Q.kinds]
    : null;
  const holder = holderOf(view.holder);
  if (!list || holder === undefined) return null;
  const name = readable(view.photoName) ? view.photoName : R.noName;
  const lines = [
    ...(view.listed ? [R.photo(name)] : []),
    R.list(list),
    ...('inspection' in view
      ? [R.inspection(readable(view.inspection) ? view.inspection : R.noInspection)]
      : []),
    ...(readable(view.partId) ? [R.part(view.partId)] : []),
  ];
  const held = holder
    ? R.holder(holder.mine ? R.me : R.person(person(holder.who)), holder.at)
    : R.nobody;
  switch (target.action) {
    case 'claim':
      if (!view.listed || (holder && !holder.mine)) return null;
      return { lines: [...lines, held, holder ? R.already : R.claim] };
    case 'release':
      if (!holder) return null;
      return {
        lines: [
          ...lines,
          ...(view.listed ? [] : [R.unlisted]),
          held,
          holder.mine ? R.release : R.releaseOther(R.person(person(holder.who))),
        ],
      };
    case 'takeover':
      if (!view.listed || !holder || holder.mine) return null;
      return { lines: [...lines, held, R.takeover(R.person(person(holder.who)))] };
    case 'resolve': {
      const { text, askedBy, askedAt } = record(view.question) ?? {};
      const stamp = typeof askedAt === 'string' ? formatEventTime(askedAt) : null;
      const { photoId } = view;
      if (
        view.kind !== 'expert' ||
        !view.listed ||
        !holder?.mine ||
        !readable(text) ||
        !readable(askedBy) ||
        !stamp ||
        typeof photoId !== 'string' ||
        !/^[\w-]+$/.test(photoId) ||
        !target.project_id
      )
        return null;
      return {
        lines: [...lines, EQ.asked(person(askedBy), stamp), EQ.askedText(text), ...R.resolve],
        verification: {
          title: R.preview,
          photo: name,
          url: `/api/v2/projects/${encodeURIComponent(target.project_id)}/photos/${encodeURIComponent(photoId)}/preview`,
          confirm: R.verify,
        },
      };
    }
    default:
      return null;
  }
}
