import { describe, expect, it } from 'vitest';
import { fieldVerdict, field } from './messages.field';
import { operation } from './messages.operation';

describe('운영 모델 지정에서 고정한 사진의 결과', () => {
  const full = {
    defects: 11,
    missed: 0,
    heldMissed: 0,
    goods: 11,
    overcalls: 11,
    total: 22,
    trial: 0,
    review: 0,
    unavailable: 0,
  };
  it('놓친 불량이 없어도 양품을 전부 불합격으로 본 결과를 따로 표시합니다', () => {
    const text = operation.dialog.fieldResult(full);
    expect(text).toContain('불량 11장 중 놓친 불량 0장');
    expect(text).toContain('양품 11장 중 과검출 11장');
    expect(text).toContain('재검 0장');
  });
  it('비교할 양품이 없거나 판정하지 못하면 과검출을 0으로 단정하지 않습니다', () => {
    const text = operation.dialog.fieldResult({
      ...full,
      goods: 0,
      overcalls: null,
      unavailable: 11,
      trial: 1,
      missed: 1,
      heldMissed: 1,
      review: 1,
    });
    expect(text).toContain('과검출 미측정');
    expect(text).not.toContain('과검출 0장');
    expect(text).toContain('판정 불가 11장');
    expect(text).toContain('비운영 검사 1장');
    expect(text).toContain('이 중 1장은 재검으로 보류');
    expect(
      operation.dialog.fieldResult({ ...full, goods: 0, overcalls: null, total: 11 }),
    ).toContain('비교할 양품이 없습니다');
  });
});

it('자동 합격 예외를 허용할 당시 현장 불량을 확인하기 전이면 놓침을 측정하지 않았습니다', () => {
  expect(operation.history.approvedField(0, 0)).toBe('당시 현장 불량 부품 0개 · 놓친 불량 미측정');
  expect(operation.history.approvedField(1040, 0)).toBe(
    '당시 현장 불량 부품 1,040개 중 놓친 불량 0개',
  );
});

describe('검사 출처와 종류 이름', () => {
  it.each(['NG', 'OK', 'REVIEW', 'constructor', '__proto__', 'unknown', '합격'])(
    '분류한 이름 %s을 그대로 씁니다',
    (name) => {
      expect(fieldVerdict(name, true)).toBe(`분류 · ${name}`);
      expect(fieldVerdict(`분류 · ${name}`)).toBe(`분류 · ${name}`);
    },
  );
  it('분류 여부를 알 수 없으면 판정으로 번역하지 않습니다', () => {
    expect(fieldVerdict('REVIEW', null)).toBe('REVIEW');
    expect(fieldVerdict('__proto__')).toBe('__proto__');
    expect(fieldVerdict('constructor')).toBe('constructor');
    expect(fieldVerdict('REVIEW', false)).toBe('재검');
    expect(fieldVerdict(null, false)).toBe('판정 없음');
  });
  it('긴 파일 이름 앞에 비운영 검사임을 표시합니다', () => {
    expect(field.send.option('사진.png', '불합격', true)).toBe(
      '비운영 검사 · 현장 판정 아님 · 사진.png · 불합격',
    );
    expect(field.send.option('사진.png', '분류 · NG', false)).toBe('사진.png · 분류 · NG');
  });
});

it('이전 서버가 제안 여부를 보내지 않으면 기존 이름표나 새 제안이 있다고 단정하지 않습니다', () => {
  const text = field.send.sent('불합격', '검사자', undefined);
  expect(text).toContain('검토할 제안이 있는지 확인');
  expect(text).not.toContain('기존 이름표');
  expect(text).not.toContain('이름표 후보로 보냈습니다');
  expect(field.send.destination(undefined)).toBe('사진과 이름표');
  expect(field.send.destination(true)).toBe('이름표 검토');
  expect(field.send.destination(false)).toBe('기존 이름표 보기');
});
