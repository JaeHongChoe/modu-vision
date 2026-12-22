import { describe, expect, it } from 'vitest';
import { weak } from './messages.weak';

describe('검사 전 규모별 검증 근거', () => {
  it.each([
    [50, '50장'],
    [51, '100장'],
    [101, '300장'],
    [301, '1,000장'],
  ])(
    '%i장 프로젝트에 가장 가까운 내부 평가 규모를 말하고 공개 자료 이름은 쓰지 않는다',
    (size, label) => {
      const text = weak.smallStudy.location(Number(size));
      expect(text).toContain(`내부 평가에서 사진 약 ${label}`);
      expect(text).toContain('선별 검사에 쓰기 어렵습니다');
      expect(text).not.toMatch(/VisA|공개/);
    },
  );

  it('가장 낮은 검증 불량 점수와 양품 수를 판정 결과와 구분한다', () => {
    const facts = { defects: 1, good: 2, goodSaved: 2 };
    const line = weak.sorting({ ...facts, threshold: 0.0301 });
    expect(line).toContain('최고 박스 확신도 기준');
    expect(weak.sorting(facts, 'segmentation')).toContain('영역 확률 기준');
    expect(line).toContain('가장 낮은 점수(3.01%)보다 점수가 낮은 양품은 2장 중 2장');
    expect(line).toContain('저장한 판정 기준과 별도로 점수만 비교');
    expect(line).not.toMatch(/모두 재검|합격 후보/);
    expect(weak.sorting({ ...facts, threshold: 0, goodSaved: 0 })).toContain('가장 낮은 점수(0%)');
    expect(weak.sorting({ ...facts, defects: 0 })).toBe('');
    expect(weak.sorting({ ...facts, threshold: 0, goodSaved: 0 })).toContain(
      '박스가 없는 사진은 이 비교에서만 0%로 계산합니다.',
    );
    expect(weak.sorting({ ...facts, threshold: 0, goodSaved: 0 }, 'segmentation')).toContain(
      '모델이 찾은 영역이 없는 사진은 점수를 0%로 두고 비교합니다.',
    );
    expect(weak.sorting({ ...facts, threshold: 0, goodSaved: 0 }, 'segmentation')).not.toContain(
      '박스',
    );
  });

  it('확인한 점의 제목과 문장은 수치를 잰 사진의 이름을 쓴다', () => {
    expect(weak.reliableTitle('시험')).toBe('시험에서 확인한 점');
    expect(weak.reliableTitle()).toBe('검증에서 확인한 점');
    expect(weak.item.photo(9, 10, '시험')).toContain('시험 불량 사진 10장 중 9장');
    expect(weak.item.noGood('시험')).toContain('시험 사진에 양품이 없어');
  });

  it('분할 안내와 양품 절감 경고를 구분한다', () => {
    expect(weak.smallStudy.segmentation(1000)).toContain('내부 평가에서 사진 약 1,000장');
    expect(weak.sorting({ defects: 5, good: 10, goodSaved: 2 })).toContain(
      '선별 검사에 쓰기 어렵습니다',
    );
    expect(weak.sorting({ defects: 5, good: 10, goodSaved: 3 })).not.toContain(
      '선별 검사에 쓰기 어렵습니다',
    );
    expect(weak.sorting({ defects: 5, good: 0, goodSaved: 0 })).toContain('양품 검증 사진이 없어');
  });
});

describe('사전 학습을 쓰지 않은 까닭은 학습 화면과 결과 화면이 같은 문장으로 말한다', () => {
  it('까닭마다 같은 앞 문장을 쓰고, 서버 설정으로 꺼진 경우를 학습 설정과 구별한다', async () => {
    const { pretrainedCause } = await import('./messages.weak');
    const { trainingState } = await import('./messages.trainingState');
    for (const cause of ['file_missing', 'hash_mismatch', 'disabled', 'server_disabled'] as const) {
      const lead = pretrainedCause[cause];
      expect(trainingState.pretrained[cause].startsWith(lead)).toBe(true);
      expect(weak.pretrainedFact[cause].startsWith(lead)).toBe(true);
      expect(weak.headline.pretrained[cause].startsWith(lead)).toBe(true);
    }
    expect(pretrainedCause.server_disabled).toContain('서버 설정');
    expect(pretrainedCause.disabled).toContain('학습 설정');
  });
});
