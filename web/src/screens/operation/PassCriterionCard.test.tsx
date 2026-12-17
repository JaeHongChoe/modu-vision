import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { OverviewPassCriterion as PassCriterion } from '../../api/generated';
import { SavedCriterion } from './PassCriterionCard';

const view = (
  criteria: Partial<PassCriterion>,
  modelId: string | null = 'one',
  task: 'location' | 'goodbad' = 'location',
) =>
  renderToStaticMarkup(
    <SavedCriterion
      modelId={modelId}
      task={task}
      criterion={{ minimumDefects: 30, rule: 'held', ...criteria }}
    />,
  );
describe('운영 현황의 저장 평가', () => {
  it('비교 불량이 1장인 경우 놓친 사진과 위치를 찾지 못한 사진이 겹칠 수 있다', () => {
    const html = view({ facts: { split: 'val', defects: 1, missed: 1, missedLocations: 1 } });
    expect(html).toContain('비교한 불량 사진 1장 · 놓친 불량 1장 · 검증 사진');
    expect(html).toContain('위치를 찾지 못한 불량 사진 1장');
    expect(html).toContain('같은 사진이 두 수에 모두');
    expect(html).not.toContain('1곳');
  });
  it('시험 사진에 위치 확인 수가 없으면 0장으로 표시하지 않는다', () => {
    const html = view({ facts: { split: 'test', defects: 7, missed: 0 } });
    expect(html).toContain('시험 사진');
    expect(html).toContain('위치를 찾지 못한 불량 사진 수가 없습니다.');
    expect(html).not.toContain('위치를 찾지 못한 불량 사진 0장');
    expect(view({ facts: { defects: 1, missed: 0 } })).toContain('평가 사진 구분 미상');
  });
  it('아직 지정하지 않은 모델과 비교 결과가 없는 운영 모델을 구별한다', () => {
    expect(view({}, null)).toContain('아직 운영 모델이 없습니다.');
    expect(view({}, null)).not.toContain('미측정');
    expect(view({})).toContain('미측정');
  });
  it('복원 전용 모델에 저장한 예외를 밝히되 사진을 판정하는 것처럼 설명하지 않는다', () => {
    const html = renderToStaticMarkup(
      <SavedCriterion
        modelId="restored"
        task="enhancement"
        criterion={{ minimumDefects: 30, rule: 'manager_exception', reason: '기존 모델 기록' }}
      />,
    );
    expect(html).toContain('최소 불량 사진 수 · 30장');
    expect(html).toContain('사진 복원 결과로 합격·불합격을 판정하지 않습니다.');
    expect(html).toContain('저장된 예외 설정');
    expect(html).toContain('기존 모델 기록');
    expect(html).not.toContain('비교하고 한 장도 놓치지 않아야 합니다.');
  });
  it('대조할 수 없는 장수와 근거가 있는 저장 평가를 구별한다', () => {
    const incomplete = { defects: 30, missed: 0, missedLocations: 0 };
    for (const entry of [
      { minimumDefects: null },
      { minimumDefects: Number.MAX_SAFE_INTEGER + 1 },
      { minimumDefects: 0 },
      { facts: { defects: 7, missed: 8 } },
      { facts: { defects: 7, missed: 0, total: 3 } },
      { facts: { defects: 7, missed: 0, missedLocations: -1 } },
      { facts: { defects: 7, missed: 0, missedLocations: 8 } },
      { facts: { defects: 7, missed: 0, total: 8, overcalls: 2 } },
      { facts: { defects: -1, missed: 0 } },
      { facts: { defects: 7, missed: 0.2 } },
      { facts: { defects: 7, missed: null } },
      { facts: incomplete },
      { exceptionEnabled: true },
      { rule: 'manager_exception', exceptionEnabled: false, reason: '시험' },
      { rule: 'manager_exception', exceptionEnabled: true, reason: ' ' },
      { rule: 'stored_evaluation', facts: null },
      { rule: 'stored_evaluation', facts: { ...incomplete, missed: 1 } },
      { rule: 'stored_evaluation', facts: { ...incomplete, missedLocations: 1 } },
      { rule: 'stored_evaluation', facts: { ...incomplete, defects: 29 } },
      { rule: 'unknown' },
    ]) {
      const html = view(entry as Partial<PassCriterion>);
      expect.soft(html, JSON.stringify(entry)).toContain('대조');
      expect.soft(html).not.toContain('저장 평가 기준 충족');
      expect.soft(html).not.toContain('담당자 서면 예외 허용');
    }
    expect(view({ rule: 'stored_evaluation', facts: incomplete }, null)).toContain('대조');
    expect(view({ rule: 'manager_exception', reason: '현재 운영 모델' })).toContain(
      '담당자 서면 예외 허용',
    );
  });
  it('이전 설치에서 저장한 큰 장수는 서버가 보낸 십진수 원문 없이는 표시하지 않는다', () => {
    const saved = { minimumDefects: 2 ** 53, minimumDefectsExact: '9007199254740993' };
    expect(view(saved)).toContain('9,007,199,254,740,993장 이상');
    expect(view(saved)).not.toContain('9,007,199,254,740,992장');
    for (const minimumDefectsExact of [
      undefined,
      '',
      '9007199254740994',
      '3e16',
      '09007199254740993',
      '9,007,199,254,740,993',
      90,
      {},
    ]) {
      const input = { ...saved, minimumDefectsExact };
      expect(view(input as Partial<PassCriterion>)).toContain('대조할 수 없습니다.');
    }
    const smaller = { minimumDefects: 30, minimumDefectsExact: '9007199254740993' };
    expect(view(smaller)).toContain('대조할 수 없습니다.');
  });
  it('이전 기준이 브라우저의 수 표현 범위를 넘으면 정확한 장수를 펼쳐 볼 수 있다', () => {
    const raw = '1' + '0'.repeat(310);
    const legacy = { minimumDefects: Number(raw), minimumDefectsExact: raw };
    const html = view(legacy);
    expect(html).toContain('최소 장수 전체 보기 (311자리)');
    expect(html).toContain(raw);
    expect(html).not.toContain('Infinity');
    for (const input of [
      { minimumDefects: Infinity },
      { ...legacy, minimumDefectsExact: '9007199254740992' },
      { ...legacy, minimumDefects: NaN },
      { ...legacy, minimumDefects: -Infinity },
      { ...legacy, minimumDefectsExact: 'e'.repeat(311) },
    ])
      expect(view(input)).toContain('대조할 수 없습니다.');
  });
  it('이전 설치에 사유가 보이지 않는 예외가 있으면 허용 사실과 사유 확인을 함께 안내한다', () => {
    const input = { rule: 'manager_exception' as const, reason: '\u200b' };
    const spatial = view(input);
    expect(spatial).toContain('저장된 예외 설정 · 저장 평가에 담당자 서면 예외 허용');
    expect(spatial).toContain('저장 평가 기준 미충족 시 자동 합격 예외 허용');
    expect(spatial).toContain('저장된 사유에 읽을 수 있는 문자가 없습니다.');
    const html = view(input, 'one', 'goodbad');
    expect(html).toContain('저장된 예외 설정 · 담당자 서면 예외 허용');
    expect(html).toContain('담당자 서면 예외 허용');
    expect(html).toContain('저장된 사유에 읽을 수 있는 문자가 없습니다.');
  });
  it('저장 평가를 충족해도 남아 있는 담당자 예외를 빠뜨리지 않는다', () => {
    const html = view({
      rule: 'stored_evaluation',
      facts: { split: 'val', defects: 30, missed: 0, missedLocations: 0 },
      exceptionEnabled: true,
      exceptionReason: '두 번째 확인',
    });
    expect(html).toContain('저장 평가 기준 충족');
    expect(html).toContain('기준 미충족 시 자동 합격 예외 허용');
    expect(html).toContain('두 번째 확인');
    expect(view({ rule: 'legacy_allowance', exceptionEnabled: true })).toContain(
      '기준 미충족 시 자동 합격 예외 허용',
    );
  });
});
