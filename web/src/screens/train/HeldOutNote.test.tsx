import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { HeldOutOutlook } from '../../api/generated';
import { fakeHeldOut } from '../../api/fake/heldOut';
import { testDefectsMissing } from '../../api/fake/routingForecast';
import { HeldOutNote } from './StartChecks';

const view = (outlook: HeldOutOutlook | undefined, anomaly = false, settingsPath?: string) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <HeldOutNote
        outlook={outlook}
        anomaly={anomaly}
        {...(settingsPath ? { settingsPath } : {})}
      />
    </MemoryRouter>,
  )
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ');

describe('첫 학습 전의 시험 불량 수', () => {
  it('지금 비율의 수, 필요한 수, 채우는 비율과 줄어드는 학습 불량을 수로만 적는다', () => {
    const outlook = fakeHeldOut(400, 120);
    expect(outlook.now.testDefects).toBe(18);
    const text = view(outlook, false, '/p/a/train/advanced/settings');
    expect(text).toContain(
      '지금 비율에서는 불량 사진 18장이 시험 사진이 됩니다. 자동 합격에는 시험 불량 사진 30장이 필요합니다. 시험 비율은 첫 학습 뒤에는 바꿀 수 없습니다.',
    );
    expect(text).toContain(
      '지금 비율로는 불량 사진이 모두 200장 있어야 시험 불량 사진 30장이 됩니다. 지금은 120장입니다.',
    );
    expect(text).toContain('학습 60% · 검증 15% · 시험 25%로 나누면 불량 사진 30장이 시험 사진이');
    expect(text).toContain(`학습 불량 사진 84장 → ${outlook.enough!.trainDefects}장`);
    expect(text).not.toMatch(/권장|추천|정하십시오/);
    expect(text).toContain('학습·검증·시험 비율 정하기');
  });
  it('시험 비율이 0일 때는 사진을 더 모은 뒤의 비율을 구분한다', () => {
    const text = view(fakeHeldOut(29, 15));
    expect(text).toContain('사진 30장부터 적용되는 기본 비율');
    expect(text).toContain('불량 사진이 모두 200장 필요합니다');
    expect(text).not.toContain('지금 비율로는 불량 사진이 모두');
  });
  it('이상 영역은 불량으로 학습하지 않으므로 양품과 검증 불량의 변화를 적는다', () => {
    const text = view(fakeHeldOut(200, 45, true), true);
    expect(text).toContain('불량 사진 22장이 시험 사진이 됩니다');
    expect(text).toContain('학습 양품 사진');
    expect(text).toContain('검증 불량 사진 23장 → 15장');
    expect(text).not.toContain('학습 불량 사진');
  });
  it('어떤 비율로도 모자라면 그렇게 적는다', () => {
    expect(view(fakeHeldOut(60, 12))).toContain(
      '불량 사진이 모두 12장이어서 어느 비율에서도 시험 불량 사진이 30장이 되지 않습니다.',
    );
    const text = view(fakeHeldOut(200, 32));
    expect(text).toContain(
      '검증 비율 15%를 유지하고 학습 비율을 시험 비율 이상으로 두면서 시험 불량 사진 30장을 채울 수 없습니다.',
    );
    expect(text).toContain('불량 사진이 모두 200장 있어야');
    expect(text).toContain('시험 비율을 높일수록 학습에 쓰는 사진이 줄어듭니다.');
  });
  it('학습 몫보다 시험 몫이 큰 비율은 안내하지 않는다', () => {
    expect(fakeHeldOut(400, 40).enough).toBeNull();
    const { ratios } = fakeHeldOut(400, 80).enough!;
    expect(ratios[0]).toBeGreaterThanOrEqual(ratios[2]!);
    expect(view(fakeHeldOut(400, 40))).not.toContain('나누면');
  });
  it('이미 충분하면 첫 문장만, 비율이 정해진 뒤에는 시험 불량이 모자랄 때만 자동 합격 조건과 같은 문장을 적는다', () => {
    const enough = fakeHeldOut(800, 220);
    expect(view(enough)).toContain('불량 사진 33장이 시험 사진이 됩니다');
    expect(view(enough)).not.toContain('나누면');
    expect(view(enough)).not.toContain('있어야');
    expect(view({ ...enough, changeable: false }).trim()).toBe('');
    expect(view(undefined).trim()).toBe('');
    expect(view(fakeHeldOut(400, 120, false, undefined, true)).trim()).toBe(testDefectsMissing(18));
    expect(view(fakeHeldOut(800, 220, false, undefined, true)).trim()).toBe('');
  });
});
