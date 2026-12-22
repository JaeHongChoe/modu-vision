import { describe, expect, it } from 'vitest';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { announcements } from './announce';
import { replyText } from './reply';
import { A } from './testEvents';
import { emptyTimeline, foldEvents } from './timeline';
import type { ServerEvent } from './types';

function show(event: ServerEvent, history = false) {
  const timeline = foldEvents(emptyTimeline(), [event], { '삭제해요/02': A.good });
  const item = timeline.items[0];
  if (item?.kind !== 'question' && item?.kind !== 'final')
    throw Error('질문이나 답변이 필요합니다.');
  return {
    display: replyText(timeline, item, history),
    spoken: announcements({}, timeline).messages.join(' '),
  };
}

describe('서버의 작업 기록과 모델의 설명을 구분한다', () => {
  it.each([
    '계속 진행할까요?',
    '사진 한 장을 고르세요. 확인하십시오.',
    '확인했어\n사진을 첨부하십시오.',
    'Done.',
    '알겠습니다. 계속할게요!',
    '못 해요.권한을 확인하십시오.',
    '권한이 없어\n프로젝트 담당자에게 요청하십시오.',
    '담당자에게 물어봐\n저는 답변할 수 없습니다.',
    'Sure!\n먼저 권한을 확인하십시오.',
    '권한이 없어요!다시 확인하십시오.',
    '권한이 없어요… 현재 요청을 수행할 수 없습니다.',
  ])('격식에 맞지 않는 모델 안내는 원문을 따로 둔다 (%s)', (text) => {
    const { display, spoken } = show({ type: 'final', text, replyKind: 'read_only' });
    expect(display).toEqual({
      body: L.modelAnswer,
      original: text,
      warning: true,
      note: L.readOnly,
    });
    expect(spoken).toContain(L.modelAnswer);
    expect(spoken).toContain(L.readOnly);
    expect(spoken).not.toContain(text);
  });

  it('문장과 수치와 이름표 원문을 보존한다', () => {
    const text =
      '검증 결과\n검증 사진 41장 중 불량 2장을 놓쳤습니다. ' + A.good + ' 이름표를 확인하십시오.';
    const { display, spoken } = show({ type: 'final', text, replyKind: 'read_only' });
    const body = text.replace(A.good, '삭제해요/02');
    expect(display).toEqual({ body, note: L.readOnly });
    expect(spoken).toContain(body);
    expect(show({ type: 'question', text: '어떤 이름표가 양품입니까?' }).display).toEqual({
      body: '어떤 이름표가 양품입니까?',
    });
  });

  it.each([
    '“검사 완료”가 표시됩니까? 확인한 결과를 알려 주십시오.',
    '‘표시해요!’가 이름표입니다. 확인하십시오.',
    '검사 결과\n확인할 사진이 8장입니다.\n전체 18장 · 재검 8장',
    '수율은 9.1%입니다. 22장 중 2장만 합격했습니다.',
    '변경하지 않았습니다.담당자에게 요청하십시오.',
  ])('수치와 인용문이 있는 격식체 답변을 그대로 보여 준다 (%s)', (text) => {
    expect(show({ type: 'final', text, replyKind: 'read_only' }).display).toEqual({
      body: text,
      note: L.readOnly,
    });
  });

  it('모델 질문의 원문은 답변 전후 모두 별도로 표시한다', () => {
    const question = { type: 'question', text: '계속 진행할까요?' } as const;
    expect(show(question).display).toEqual({
      body: L.modelQuestion,
      original: question.text,
      warning: true,
    });
    expect(show(question).spoken).not.toContain(question.text);
    expect(show(question, true).display).toEqual({
      body: L.modelQuestionHistory,
      original: question.text,
      warning: true,
    });
  });

  it('이미 요청한 작업을 설명 전용 연결로 마친 경우 접수 여부를 안내한다', () => {
    const text = '이전 단계를 확인하십시오.';
    const dispatched = { type: 'final', text, replyKind: 'requested' } as const;
    expect(show(dispatched).display).toEqual({ body: text, note: L.dispatched });
    const { display, spoken } = show({ ...dispatched, toolless: true });
    expect(display.note).toBe(L.fallbackAfterAction);
    expect(spoken).not.toContain(L.finalToolless);
    expect(spoken).toContain(L.fallbackAfterAction);
    expect(M.past.states.done).toBe('응답 완료');
    expect(M.past.states.files).toBe('파일 첨부 대기');
  });

  it('실행이 확인되지 않은 응답을 성공으로 표시하지 않는다', () => {
    const text = '요청한 작업은 실행하지 않았습니다.';
    expect(show({ type: 'final', text, replyKind: 'unconfirmed' }).display).toEqual({
      body: text,
      warning: true,
    });
    expect(show({ type: 'final', text, toolless: true }).display).toEqual({
      body: text,
      note: L.finalToolless,
      warning: true,
    });
  });

  it('손상된 질문과 지난 답변은 원문 없이 복구 방법을 안내한다', () => {
    for (const text of [
      undefined,
      null,
      '  ',
      '\u3164\u2800',
      '\u0301',
      '\u115f\uffa0',
      { text: '외부 질문' },
      ['목록'],
    ]) {
      const question = { type: 'question', text: text as unknown as string } as const;
      expect(show(question).display).toEqual({ body: L.invalidQuestion, warning: true });
      expect(show(question).spoken).toContain(L.invalidQuestion);
      expect(show(question, true).display).toEqual({ body: L.unreadableRecord, warning: true });
      expect(show({ ...question, type: 'final' }).display).toEqual({
        body: L.unreadableRecord,
        warning: true,
      });
    }
    expect(
      show({ type: 'question', text: '복구하지 못했습니다.', reason: 'assistant_reply_format' })
        .display.body,
    ).toBe(L.invalidQuestion);
  });
});
