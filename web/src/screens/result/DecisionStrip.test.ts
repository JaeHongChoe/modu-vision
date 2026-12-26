import { describe, expect, it } from 'vitest';
import { denseMissedFigure, missedFigure, partBound } from './DecisionStrip';

describe('사진별 판단과 부품별 근거', () => {
  it('평가 사진과 현장 부품의 분모를 손실 없이 함께 적고 상한을 소수 첫째 자리로 올립니다', () => {
    const note = partBound({ field: {}, defects: 110, misses: 0, upper95: 0.0437 });
    const figure = missedFigure(0, 79, '장', note);
    expect(figure?.value).toBe('0 / 79장');
    expect(figure?.note).toBe(
      '현장 불량 부품 110개 중 놓침 0개 · 놓칠 수 있는 비율 4.4% 이하(95% 신뢰)',
    );
    expect(partBound({ defects: 6, misses: 1, upper95: 0.757 })).toContain(
      '독립 확인 불량 부품 6개 중 놓침 1개',
    );
  });
  it('분모 또는 놓친 수를 모르면 상한을 붙이지 않고 측정하지 않은 불량을 0장으로 적지 않습니다', () => {
    expect(partBound({ defects: null, misses: 0, upper95: 0.3 })).toBeNull();
    expect(partBound({ defects: 10, misses: null, upper95: 0.3 })).toBeNull();
    expect(missedFigure(0, 0, '장', null)?.value).toBe('측정 불가');
    expect(missedFigure(3, undefined, '장', null)?.line).toContain('전체 불량 수는 알 수 없습니다');
    expect(missedFigure(undefined, undefined, '장', null)).toBeNull();
  });
});

describe('검출·분할의 판단 요약: 놓친 불량은 하나, 위치 수는 다른 이름', () => {
  it('큰 숫자는 합격으로 볼 불량 사진이고, 위치를 찾지 못한 불량 사진은 제 이름의 한 줄이다', () => {
    const figure = denseMissedFigure({ missed: 2, defects: 27, missedLocations: 3 }, null);
    expect(figure?.value).toBe('2 / 27장');
    expect(figure?.locations).toBe('위치를 찾지 못한 불량 사진 3장');
    expect(figure?.places).toBeNull();
    expect(figure?.bad).toBe(true);
  });

  it('놓친 불량이 없어도 위치를 찾지 못한 사진이 있으면 나쁜 쪽으로 표시한다', () => {
    const figure = denseMissedFigure({ missed: 0, defects: 27, missedLocations: 4 }, null);
    expect(figure?.line).toBe('평가에서 놓친 불량 없음');
    expect(figure?.locations).toBe('위치를 찾지 못한 불량 사진 4장');
    // 나쁨 표시는 0장이 아니라 이 수의 것이다
    expect(figure?.places).toBe(4);
    expect(figure?.bad).toBe(true);
  });

  it('위치 수를 재지 않은 결과는 놓친 불량만 적는다', () => {
    const figure = denseMissedFigure({ missed: 0, defects: 5, missedLocations: null }, null);
    expect(figure?.locations ?? null).toBeNull();
    expect(figure?.bad).toBe(false);
  });
});
