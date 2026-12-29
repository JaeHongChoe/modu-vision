import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { OverviewPassCriterion as PassCriterion } from '../../api/generated';
import { MemoryRouter } from 'react-router-dom';
import { testDefectsMissing } from '../../api/fake/routingForecast';
import { LeftOutPhotos } from '../../components/LeftOutPhotos';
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
  it('시험 불량을 모두 양품으로 오분류한 모델은 합격 후보가 0장이어도 오분류를 먼저 알린다', () => {
    const html = view(
      { facts: { split: 'test', defects: 4, missed: 0, misclassifiedDefects: 4 } },
      'one',
      'goodbad',
    );
    expect(html).toMatch(/불량을 양품으로 오분류 4장.*비교한 불량 사진 4장 · 놓친 불량 0장/s);
    expect(html).toContain('오분류한 불량을 모두 재검으로 보냅니다.');
    expect(html).toContain('재검으로 보낸 오분류도 저장 평가 기준을 충족하지 못합니다.');
    expect(html).not.toContain('놓친 불량 없음');
  });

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
  it('복원 전용 모델은 사진을 판정하는 것처럼 설명하지 않는다', () => {
    const html = renderToStaticMarkup(
      <SavedCriterion
        modelId="restored"
        task="enhancement"
        criterion={{ minimumDefects: 30, rule: 'held' }}
      />,
    );
    expect(html).toContain('최소 불량 사진 수 · 30장');
    expect(html).toContain('사진 복원 결과로 합격·불합격을 판정하지 않습니다.');
    expect(html).not.toContain('비교하고 한 장도 놓치지 않아야 합니다.');
  });
  it('대조할 수 없는 장수와 근거가 있는 저장 평가를 구별한다', () => {
    const incomplete = { split: 'test' as const, defects: 30, missed: 0, missedLocations: 0 };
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
      { rule: 'manager_exception', reason: '현재 운영 모델' },
      { rule: 'legacy_allowance', exceptionEnabled: true },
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
  });
  it('검증 사진으로 잰 평가는 놓친 불량이 없어도 기준을 충족하지 않고 그 까닭을 적는다', () => {
    const notice =
      '모델 선택에 쓴 검증 사진으로 측정한 결과는 자동 합격 근거로 인정하지 않습니다. 독립 시험 불량은 0장이며 최소 30장이 필요합니다. 시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. 시험 불량이 30장 이상 모인 뒤 새로 학습해 주십시오.';
    const facts = { split: 'val' as const, defects: 90, missed: 0, missedLocations: 0 };
    const held = view({
      facts,
      certification: { met: false, reason: 'validation_only', notice },
    });
    expect(held).toContain('검증 사진');
    expect(held).toContain(notice);
    expect(held).not.toContain('저장 평가 기준 충족');
    // 이전 서버가 검증 사진을 근거로 충족했다고 답하면 그대로 보이지 않는다.
    expect(view({ rule: 'stored_evaluation', facts })).toContain('대조할 수 없습니다.');
    const met = { rule: 'stored_evaluation' as const, facts: { ...facts, split: 'test' as const } };
    expect(view({ ...met, certification: { met: true, cohort: 'test' } })).toContain(
      '저장 평가 기준 충족',
    );
    for (const broken of [
      { ...met, facts: { ...met.facts, selectionMissed: 1 } },
      { ...met, certification: { met: false, reason: 'too_few' as const } },
    ])
      expect(view(broken)).toContain('대조할 수 없습니다.');
  });
  it('현재 판정 기준에서 다시 계산했거나 아직 측정하지 않은 평가는 그 사실을 적는다', () => {
    const facts = { split: 'test' as const, defects: 40, missed: 0, missedLocations: 0 };
    const criterion = { measured: 0.5, inUse: 0.4, counted: true };
    const basis = '저장 평가를 같은 시험 사진으로 현재 판정 기준에서 다시 계산했습니다.';
    const met = view({
      rule: 'stored_evaluation',
      facts: { ...facts, criterion },
      certification: { met: true, cohort: 'test', basis },
    });
    expect(met).toContain('저장 평가 기준 충족');
    expect(met).toContain(basis);
    const notice = '저장 평가는 판정 기준 50%에서 측정했고 현재 판정 기준은 40%입니다.';
    const held = view({
      facts: { ...facts, criterion: { ...criterion, counted: false } },
      certification: { met: false, cohort: 'test', reason: 'other_criterion', notice },
    });
    expect(held).toContain(notice);
    expect(held).not.toContain('저장 평가 기준 충족');
    expect(held).not.toContain('대조할 수 없습니다.');
  });
  it('같은 부품을 한 번씩 센 수가 모자라면 사진이 많아도 충족으로 보이지 않는다', () => {
    const facts = { split: 'test' as const, defects: 40, missed: 0, missedLocations: 0 };
    const notice = testDefectsMissing(40, 5);
    const held = view({
      facts: { ...facts, units: 5 },
      certification: { met: false, cohort: 'test', reason: 'too_few', notice },
    });
    expect(held).toContain(
      '독립 시험 불량은 40장이며 같은 부품을 한 번씩 세면 5건입니다. 최소 30건이 필요합니다.',
    );
    expect(held).not.toContain('저장 평가 기준 충족');
    expect(held).not.toContain('대조할 수 없습니다.');
    for (const units of [5, 41])
      expect(view({ rule: 'stored_evaluation', facts: { ...facts, units } })).toContain(
        '대조할 수 없습니다.',
      );
    expect(view({ rule: 'stored_evaluation', facts: { ...facts, units: 30 } })).toContain(
      '저장 평가 기준 충족',
    );
  });
  it('세지 않은 시험 사진은 사진 목록으로 연다', () => {
    const link = (count: number | null) =>
      renderToStaticMarkup(
        <MemoryRouter>
          <LeftOutPhotos projectId="p" modelId="job_1" count={count} />
        </MemoryRouter>,
      );
    expect(link(null)).toBe('');
    expect(link(2)).toContain('href="/p/p/data?left-out=job_1"');
    expect(link(2)).toContain('세지 않은 시험 사진 2장 보기');
  });
  it('이름표를 고친 뒤 다시 평가한 모델은 근거로 쓰지 않는 까닭을 적는다', () => {
    const notice =
      '이름표를 고친 뒤 다시 평가한 결과는 자동 합격의 저장 평가 근거로 쓰지 않습니다. 새로 학습하면 다시 판단합니다.';
    expect(
      view({ facts: null, certification: { met: false, reason: 'reevaluated', notice } }),
    ).toContain(notice);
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
  it('저장된 예외나 허용을 담은 기준은 합격 기준으로 보이지 않고 확인을 요청한다', () => {
    for (const input of [
      { rule: 'manager_exception' as const, reason: '\u200b' },
      { rule: 'legacy_allowance' as const, exceptionEnabled: true },
      {
        rule: 'stored_evaluation' as const,
        facts: { split: 'test' as const, defects: 30, missed: 0, missedLocations: 0 },
        exceptionEnabled: true,
        exceptionReason: '두 번째 확인',
      },
    ]) {
      const html = view(input);
      expect(html).toContain('대조');
      expect(html).not.toContain('기준 미충족 시 자동 합격 예외 허용');
      expect(html).not.toContain('담당자 서면 예외 허용');
      expect(html).not.toContain('두 번째 확인');
    }
  });
});
