import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { passEvidenceFromPolicy } from '../../api/passEvidence';
import { opened } from '../../api/release.fixture';
import { ReadOnlyEvidence } from './ReadOnlyEvidence';
import { supportsOpenSummary } from './evidenceSample';
import { fieldUpper95 } from '../../domain/sequentialGate';

const show = (changes: Record<string, unknown>) => {
  const e = passEvidenceFromPolicy({
    independentDefects: 3,
    independentMisses: 0,
    missRateUpper95: 0.09101,
    ...changes,
  });
  if (!e) throw new Error('근거 없음');
  return renderToStaticMarkup(
    opened(
      <MemoryRouter>
        <ReadOnlyEvidence label="근거 보기" evidence={e} />
      </MemoryRouter>,
    ),
  );
};

describe('운영 현황의 열람용 근거', () => {
  it('자동 합격을 열지 않는 버전은 확인한 수만 남기고 상한과 목표를 말하지 않는다', () => {
    const e = passEvidenceFromPolicy({
      independentDefects: 6,
      independentMisses: 1,
      fieldEvidence: { caught: 5, missed: 1, approximateUnits: false },
      missRateUpper95: 0.6,
    });
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <ReadOnlyEvidence label="근거 보기" evidence={e!} />
      </MemoryRouter>,
    );
    expect(html).toContain('5개 막음 · 1개 놓침');
    expect(html).not.toMatch(/신뢰 상한|놓친 불량 비율 목표/);
  });
  it('현장 묶음을 따로 센 경우에는 중복 가능성과 확인 경로를 보인다', () => {
    const grouped = show({
      independentDefects: 6,
      independentMisses: 6,
      fieldEvidence: { caught: 0, missed: 6, approximateUnits: false },
      missRateUpper95: 1,
    });
    expect(grouped).toContain('현장에서 확인한 불량');
    expect(grouped).toContain('부품 6개 (0개 막음 · 6개 놓침)');
    expect(grouped).toContain('하위 폴더 이름이나 부품 번호');
    expect(grouped).toContain('현장 확인을 묶는 기준');
    expect(grouped).toContain('95% 신뢰 상한 100%');
    const nearby = show({
      independentDefects: 5,
      missRateUpper95: 0.577632606311012,
      fieldEvidence: { caught: 5, missed: 0, approximateUnits: true },
    });
    expect(nearby).toContain('비슷한 사진끼리 묶어 센 수');
    expect(nearby).toContain('부품 5개 (모두 막음)');
    expect(nearby).toContain('95% 신뢰 상한 57.8%');
  });
  it('이전 응답의 독립 검증 수와 현장 확인 0개를 구별한다', () => {
    expect(show({})).toContain('부품 3개 (모두 막음)');
    expect(show({ independentDefects: 32 })).toContain('95% 신뢰 상한 9.2%');
    expect(show({ missRateUpper95: 0.6315968501359613 })).toContain('95% 신뢰 상한 63.2%');
    expect(show({})).toContain('계산할 수 없음');
    const empty = show({ independentDefects: 0, fieldEvidence: { caught: 0, missed: 0 } });
    expect(empty).toContain('아직 없음');
    expect(empty).not.toContain('모두 막음');
    expect(empty).toContain('계산할 수 없음');
  });
  it('손상된 현장 확인 수를 이전 응답의 독립 검증 수나 0으로 표시하지 않는다', () => {
    for (const changes of [
      { fieldEvidence: null },
      { fieldEvidence: { caught: 3, missed: null } },
      { fieldEvidence: { caught: null, missed: 1 } },
      { fieldEvidence: { caught: 3, missed: -1 } },
      { fieldEvidence: { caught: -1, missed: 2 } },
      { fieldEvidence: { caught: 1.5, missed: 2 } },
      { fieldEvidence: { caught: Number.MAX_SAFE_INTEGER, missed: 1 } },
      { fieldEvidence: { caught: 4, missed: 0 } },
      { fieldEvidence: { caught: 2, missed: 1 } },
      { independentMisses: 4 },
      { independentDefects: 1.5 },
      { independentMisses: null },
    ]) {
      const html = show(changes);
      expect(html).toContain('미측정');
      expect(html).toContain('계산할 수 없음');
      expect(html).not.toMatch(/개 막음|개 놓침|모두 막음|신뢰 상한|아직 없음/);
    }
  });
  it('확인한 미검 비율보다 작은 상한은 계산 근거로 보이지 않는다', () => {
    const html = show({ independentMisses: 1, missRateUpper95: 0.1 });
    expect(html).toContain('1개 놓침');
    expect(html).toContain('계산할 수 없음');
    expect(html).not.toContain('신뢰 상한');
  });
  it('현장 근거의 수와 맞지 않는 상한은 표시하지 않는다', () => {
    const html = show({ fieldEvidence: { caught: 3, missed: 0 }, missRateUpper95: 0.02 });
    expect(html).toContain('부품 3개 (모두 막음)');
    expect(html).toContain('계산할 수 없음');
    expect(html).not.toContain('신뢰 상한');
  });
  it('상한을 올림한 뒤에도 저장된 목표와 비교한 결과가 달라지지 않는다', () => {
    const upper = fieldUpper95(0, 120)!;
    const view = (target: number) =>
      show({
        independentDefects: 120,
        fieldEvidence: { caught: 120, missed: 0 },
        missRateUpper95: upper,
        missRateTarget: target,
      });
    expect(view(0.05)).toContain('95% 신뢰 상한 4.1%');
    expect(view(0.0405)).toContain('95% 신뢰 상한 4.05%');
    expect(view(0.0405)).toContain('4.05% 이하');
    expect(view(0.04043)).toContain('95% 신뢰 상한 4.043%');
    expect(view(0.04)).toContain('95% 신뢰 상한 4.1%');
    expect(view(upper)).toContain('95% 신뢰 상한 4.042782559026982%');
    expect(view(upper)).toContain('4.042782559026982% 이하');
  });
  it('양수인 미검률 상한이 0%로 내려가지 않는다', () => {
    expect(show({ independentDefects: 400000000000000, missRateUpper95: 1e-14 })).toContain(
      '95% 신뢰 상한 0.1%',
    );
  });
  it('목표가 없으면 기본값을 추측하지 않고 상한과 함께 읽는 방법을 보인다', () => {
    const summary = show({
      missRateTarget: 0.05,
      fieldEvidence: { caught: 3, missed: 0 },
      missRateUpper95: fieldUpper95(0, 3),
    });
    expect(summary).toContain('놓친 불량 비율 목표');
    expect(summary).toContain('5% 이하');
    expect(show({ missRateTarget: 0.0425 })).toContain('4.25% 이하');
    for (const missRateTarget of [undefined, null, true, -0.1, 0.9]) {
      const damaged = show({ missRateTarget, fieldEvidence: null });
      expect(damaged).toContain('놓친 불량 비율 목표</dt><dd>미측정');
      expect(damaged).not.toContain('5% 이하');
      expect(damaged).toContain('입력 사진과 판정 기록을 대조하십시오.');
      expect(damaged).not.toContain('합격 후보도 사람이 확인하십시오.');
    }
  });
  it('목표와 허용 근거가 맞을 때만 검증으로 허용했다고 안내한다', () => {
    const raw = {
      reason: null,
      verified: true,
      missRateTarget: 0.05,
      reviewAllNormal: false,
      additionalZeroMissDefectsNeeded: 0,
      independentDefects: 97,
      independentMisses: 0,
      missRateUpper95: fieldUpper95(0, 97),
      fieldEvidence: { caught: 97, missed: 0 },
    };
    const summary = (changes: Record<string, unknown>, target?: number) => {
      const evidence = passEvidenceFromPolicy({ ...raw, ...changes });
      if (!evidence) throw new Error('근거 없음');
      return supportsOpenSummary(evidence, target);
    };
    expect(summary({}, 0.05)).toBe(true);
    expect(summary({}, 0.02)).toBe(false);
    for (const changes of [
      { reason: undefined },
      { reason: false },
      { reason: true },
      { reason: {} },
      { reason: 7 },
      { reason: '' },
      { reason: 'miss_bound_exceeded' },
      { verified: false },
      { verified: null },
      { verified: undefined },
      { missRateTarget: null },
      { missRateTarget: 0.7 },
      { reviewAllNormal: true },
      { reviewAllNormal: null },
      { reviewAllNormal: undefined },
      { additionalZeroMissDefectsNeeded: 2 },
      { passCriterion: { rule: 'held' } },
      { closedAgainReason: 'confirmed_pass_miss' },
      {
        independentDefects: 96,
        fieldEvidence: { caught: 96, missed: 0 },
        missRateUpper95: fieldUpper95(0, 96),
      },
      { fieldEvidence: null },
      { fieldEvidence: undefined },
      { fieldEvidence: { caught: 97, missed: 1 } },
    ])
      expect(summary(changes)).toBe(false);
  });
  it('범위 밖의 상한을 0%나 100%로 바꾸지 않는다', () => {
    for (const missRateUpper95 of [-0.1, 0, 1.1, null, true, '0.1']) {
      const html = show({ missRateUpper95 });
      expect(html).toContain('부품 3개 (모두 막음)');
      expect(html).toContain('계산할 수 없음');
      expect(html).not.toContain('신뢰 상한');
    }
  });
});
