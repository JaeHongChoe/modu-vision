import { assistantLocal as L } from '../messages.assistantLocal';
import { readableText } from '../domain/readableText';
import { removalNeedsAttention } from './removal';
import { copyNeedsAttention } from './operationApproval';
import { inspectionNotice } from './inspectionProgress';
import { jobNotice } from './jobProgress';
import { withLabels, type Timeline, type QuestionItem, type FinalItem } from './timeline';

export interface ReplyText {
  body: string;
  original?: string;
  originalNote?: string;
  note?: string;
  warning?: boolean;
}

/** 모델 문장을 고쳐 쓰면 이름표나 숫자가 변할 수 있다. 말투가 다른 답변은 원문으로 구별한다. */
function formal(text: string) {
  const sentences = text
    .normalize('NFC')
    .trim()
    // 이름표와 인용문은 말투를 판단할 때만 제외한다. 소수점은 문장 끝이 아니다.
    .replace(/‘[^’\n]*’|“[^”\n]*”|"[^"\n]*"|'[^'\n]*'|\x60[^\x60\n]*\x60/gu, '인용문')
    .split(/(?<=[?!。？！…])(?=[^?!。？！…])|(?<=\.)(?![\d.])|\n+/u)
    .map((s) => s.trim());
  const ending = /(?:니다|니까|시오)[.?!。？！…]*$/u;
  // 제목과 수량 행은 따로 허용한다. 확인하지 못한 문장은 원문에서 읽는다.
  const heading =
    /(?:결과|현황|요약|항목|수량|목록|안내|방법|절차|주의|순서|기준|단계|원인|대상|상태|내역|정보|권한|조치|제안|설정|문의|참고|예시|예|인용문)[:：]?$/u;
  const measure = /[\d.,]\s*(?:장|개|건|회|명|시간|분|초|일|주|개월|년|%|점|개소|대)[.)\]|]*$/u;
  return (
    sentences.some((s) => ending.test(s)) &&
    sentences.every(
      (s) => ending.test(s) || !/\p{L}/u.test(s) || heading.test(s) || measure.test(s),
    )
  );
}

function receipt(item: FinalItem) {
  if (item.replyKind === 'requested') return item.toolless ? L.fallbackAfterAction : L.dispatched;
  if (item.toolless) return L.finalToolless;
  if (item.replyKind === 'read_only') return L.readOnly;
  return undefined;
}

export function replyText(t: Timeline, item: QuestionItem | FinalItem, history = false): ReplyText {
  const question = item.kind === 'question';
  if (typeof item.text !== 'string' || !readableText(item.text) || item.invalid)
    return { body: question && !history ? L.invalidQuestion : L.unreadableRecord, warning: true };
  const note = question ? undefined : receipt(item);
  const value = withLabels(t, item.text);
  const common = note ? { note } : {};
  if (!question) {
    const removal = t.items.find(removalNeedsAttention);
    if (removal?.kind === 'step') {
      const body = removal.result?.complete === false ? L.removal.leftover : L.removal.unknown;
      return { body, ...(value !== body ? { original: value } : {}), warning: true };
    }
  }
  if (!question && t.items.some(copyNeedsAttention))
    return { body: L.operation.copyWarning, original: value, warning: true };
  if (!question && item.replyKind !== 'unconfirmed') {
    const inspection = inspectionNotice(t.items);
    const notice = inspection ?? jobNotice(t.items);
    if (notice)
      return {
        ...notice,
        ...(value !== notice.body
          ? {
              original: value,
              originalNote: inspection ? L.inspectionStatus.rawNotice : L.jobStatus.rawNotice,
            }
          : {}),
        ...common,
      };
  }
  if (!formal(item.text))
    return {
      body: question ? (history ? L.modelQuestionHistory : L.modelQuestion) : L.modelAnswer,
      original: value,
      warning: true,
      ...common,
    };
  return {
    body: value,
    ...common,
    ...(!question && (item.toolless || item.replyKind === 'unconfirmed') ? { warning: true } : {}),
  };
}
