import { describe, expect, it } from 'vitest';
import {
  denseReading,
  pretrainingBlocks,
  recordedPretraining,
  registrationHelps,
  type DenseInput,
} from './denseReading';
import { decisionLimits, inspectionBlock, pretrainedForbids, serverTrialOnly } from './nextStep';
import { weak as W } from '../messages.weak';

const recall = (photo: [number, number] | null, object: [number, number]) => ({
  photo: photo ? { hit: photo[0], total: photo[1], rate: photo[0] / photo[1] } : null,
  object: { hit: object[0], total: object[1], rate: object[0] / object[1] },
});

describe('검출·영역 분할의 10초 읽기 (서버 계약)', () => {
  it('사전 학습 파일을 쓴 사실과 운영에 필요한 승인 기록을 구별한다', () => {
    const weights = { model: 'patch_resnet18', pretrainedWeights: { used: true, reason: null } };
    expect(pretrainingBlocks(weights)).toBe(false);
    expect(recordedPretraining(weights)).toBe('used');
    const blocked = { ...weights, pretrainedRequired: true };
    expect(pretrainingBlocks(blocked)).toBe(true);
    expect(recordedPretraining(blocked)).toBe('approval_missing');
    expect(registrationHelps(recordedPretraining(blocked))).toBe(false);
    expect(denseReading(blocked)?.next).toBe('pretrainedApproval');
    expect(pretrainedForbids(denseReading(blocked))).toBe(true);
    expect(
      recordedPretraining({ ...blocked, pretrainedWeights: { used: false, reason: 'disabled' } }),
    ).toBe('disabled');
  });

  it('수치를 잰 사진이 시험 사진이면 그렇다고 기록하고, 기록이 없으면 검증 사진으로 본다', () => {
    const measured = { validationRecall: recall([18, 18], [18, 18]) };
    expect(denseReading(measured)?.split).toBe('val');
    expect(denseReading({ ...measured, split: 'test' })?.split).toBe('test');
  });

  it('데모처럼 사진 단위도 낮고 결함 대부분을 놓치고 없는 표시가 많다', () => {
    const d = denseReading({
      validationRecall: recall([3, 19], [4, 62]),
      pretrainedWeights: { used: true, reason: null },
      insufficientLocalization: true,
      perClass: {
        긁힘: { found: 2, missed: 38, false: 96 },
        찍힘: { found: 2, missed: 20, false: 52 },
      },
    });
    expect(d?.recall).toBe('low');
    expect(d?.reliable).toEqual([]);
    expect(d?.unreliable.map((i) => i.kind)).toEqual(['photo', 'object', 'falseMarks']);
    expect(d?.next).toBe('recall');
    expect(d?.weak).toBe(true);
  });
  it('검사할 수 있는지는 서버의 답을 따른다: 이 화면의 기준으로 다시 정하지 않는다', () => {
    const read = (
      photo: [number, number],
      reason: 'few_located' | 'few_photos' | null,
      pretrainedWeights: DenseInput['pretrainedWeights'] = { used: true, reason: null },
    ) =>
      denseReading({
        validationRecall: recall(photo, [21, 51]),
        pretrainedWeights,
        inspectionRefusal: reason && { reason },
      });
    // 측정한 모델: 불량 사진 43장 중 16장
    expect(inspectionBlock(read([16, 43], 'few_photos'))).toBe('recall');
    expect(inspectionBlock(read([40, 43], 'few_located'))).toBe('recall');
    expect(read([40, 43], 'few_located')?.recall).toBe('low');
    expect(inspectionBlock(read([16, 43], null))).toBe(null);
    // 사전 학습 없이 학습해 다음 할 일이 파일이나 설정이어도 서버가 거절한 모델로는 검사를 시작하지 않는다
    for (const cause of ['server_disabled', 'disabled', 'hash_mismatch', null]) {
      const scratch = { used: false, reason: cause };
      expect(inspectionBlock(read([16, 43], 'few_photos', scratch))).toBe('recall');
      expect(serverTrialOnly(read([16, 43], 'few_photos', scratch))).toBe(false);
      expect(inspectionBlock(read([16, 43], null, scratch))).toBe(null);
      expect(serverTrialOnly(read([16, 43], null, scratch))).toBe(true);
    }
  });
  it('서버에서 사전 학습이 꺼져 있으면 모델이 무엇을 놓쳤든 다음 할 일과 첫 카드의 까닭은 그것이다 (R792)', () => {
    const off = { pretrainedWeights: { used: false, reason: 'server_disabled' } };
    const facts: DenseInput[] = [
      // 호스트 실행의 사실: 불량을 놓쳤고 박스 수가 한도를 넘어 평가를 마치지 못했다
      { ...off, incomplete: true, validationRecall: recall([0, 8], [0, 8]) },
      { ...off, validationRecall: recall([0, 8], [0, 8]), insufficientLocalization: true },
      {
        ...off,
        validationRecall: recall([2, 8], [2, 8]),
        inspectionRefusal: { reason: 'few_photos' },
      },
      { ...off, validationRecall: recall([8, 8], [5, 8]) },
      { ...off, validationRecall: recall([8, 8], [8, 8]) },
    ];
    for (const one of facts) {
      const d = denseReading(one)!;
      expect(d.next).toBe('pretrainedServer');
      expect(W.next[d.next!]).toContain('서버 실행 설정에서 사전 학습을 켠 뒤');
      expect(decisionLimits(d)).toMatchObject({ boxLimit: false, pretrained: true });
      // 순서가 바뀌어도 평가를 마치지 못했거나 위치가 약한 모델은 여전히 검사 금지다
      expect(inspectionBlock(d)).toBe(facts.indexOf(one) < 3 ? 'recall' : null);
    }
    // 사전 학습 파일로 학습한 모델의 한도 초과는 전과 같다
    const used = denseReading({ incomplete: true, pretrainedWeights: { used: true } })!;
    expect(used.next).toBe('boxLimit');
    expect(decisionLimits(used)).toMatchObject({ boxLimit: true, pretrained: false });
  });
  it('회전 박스 전용 실험 모델은 위치 적중률과 관계없이 운영할 수 없으며 사전 학습을 켜라고 하지 않는다', () => {
    const config = {
      model: 'oriented_yolox_tiny',
      pretrainedWeights: { used: false, reason: 'disabled' },
    };
    expect(recordedPretraining(config)).toBe('unsupported');
    expect(recordedPretraining({ ...config, model: 'yolox_tiny' })).toBe('disabled');
    expect(
      recordedPretraining({ model: 'rfdetr_nano_obb', pretrainedWeights: { used: true } }),
    ).toBe('used');
    for (const hit of [0, 15, 18]) {
      const d = denseReading({
        ...config,
        validationRecall: recall([hit, 18], [hit, 18]),
        perClass: { 흠집: { found: hit, missed: 18 - hit, false: 48 } },
      });
      expect(d?.pretrained).toBe('unsupported');
      expect(d?.next).toBe(hit === 0 ? 'recall' : 'falseMarks');
      expect(pretrainedForbids(d)).toBe(true);
      expect(serverTrialOnly(d)).toBe(hit !== 0);
      expect(inspectionBlock(d)).toBe(hit === 0 ? 'recall' : null);
    }
  });

  it('사전 학습 없이 학습했다는 기록은 다음 할 일과 별도로 지정 제한에 반영한다', () => {
    for (const reason of ['disabled', 'hash_mismatch', 'server_disabled', 'file_missing', null]) {
      const d = denseReading({
        pretrainedWeights: { used: false, reason },
        validationRecall: recall([18, 18], [18, 18]),
      });
      expect(pretrainedForbids(d)).toBe(true);
      expect(serverTrialOnly(d)).toBe(reason !== 'file_missing');
      const truncated = denseReading({
        pretrainedWeights: { used: false, reason },
        incomplete: true,
      });
      expect(pretrainedForbids(truncated)).toBe(true);
      expect(serverTrialOnly(truncated)).toBe(false);
    }
    expect(
      pretrainedForbids(
        denseReading({
          pretrainedWeights: { used: true },
          validationRecall: recall([2, 2], [2, 2]),
        }),
      ),
    ).toBe(false);
  });

  it('사전 학습 파일이 없어 처음부터 학습: 다음 할 일은 관리자에게 파일 설치', () => {
    const d = denseReading({
      validationRecall: recall([0, 19], [0, 62]),
      pretrainedWeights: { used: false, reason: 'file_missing' },
    });
    expect(d?.recall).toBe('zero');
    expect(d?.pretrained).toBe('file_missing');
    expect(d?.next).toBe('pretrainedFile');
  });
  it('사전 학습으로 보통 결과: 불량 사진 알아보기는 믿을 수 있고 위치는 믿기 어렵다', () => {
    const d = denseReading({
      validationRecall: recall([16, 19], [35, 62]),
      pretrainedWeights: { used: true, reason: null },
      perClass: {
        긁힘: { found: 22, missed: 18, false: 9 },
        찍힘: { found: 13, missed: 9, false: 6 },
      },
    });
    expect(d?.recall).toBeNull();
    expect(d?.reliable.map((i) => i.kind)).toEqual(['photo']);
    expect(d?.unreliable.map((i) => i.kind)).toEqual(['object', 'falseMarks']);
    expect(d?.unreliable[1]).toEqual({ kind: 'falseMarks', count: 15, noisy: false });
    expect(d?.next).toBe('checkLocations');
    expect(d?.weak).toBe(false);
  });
  it('위치를 모두 찾았어도 중복 등 추가 표시와 양품 부재를 확인합니다', () => {
    const d = denseReading({
      validationRecall: recall([7, 7], [7, 7]),
      validationGood: 0,
      perClass: { a: { found: 7, missed: 0, false: 1 } },
    });
    expect(d?.reliable.map((i) => i.kind)).toEqual(['photo', 'object']);
    expect(d?.unreliable).toEqual([
      { kind: 'falseMarks', count: 1, noisy: false },
      { kind: 'noGood' },
    ]);
    expect(W.readingGuide).toContain('70%');
    expect(W.readingGuide).toContain('80%');
    expect(W.readingGuide).toContain('자동 합격 기준과 별개');
  });
  it('사유마다 다른 문장: 파일 없음, 해시 불일치, 끔', () => {
    const facts = (['file_missing', 'hash_mismatch', 'disabled'] as const).map((reason) => {
      const d = denseReading({
        validationRecall: recall([2, 10], [2, 30]),
        pretrainedWeights: { used: false, reason },
      });
      expect(d?.pretrained).toBe(reason);
      return [W.pretrainedFact[reason], W.next[d!.next!]];
    });
    expect(new Set(facts.map((f) => f[0])).size).toBe(3);
    expect(new Set(facts.map((f) => f[1])).size).toBe(3);
  });
  it('끈 사전 학습이라도 결과가 좋으면 다음 할 일이 없다. 사진 단위가 없는 이전 평가도 읽는다', () => {
    const d = denseReading({
      validationRecall: { photo: null, object: { hit: 9, total: 10, rate: 0.9 } },
      pretrainedWeights: { used: false, reason: 'disabled' },
    });
    expect(d?.next).toBeNull();
    expect(d?.weak).toBe(false);
    expect(d?.photo).toBeNull();
  });
  it('계약 값이 없는 이전 서버는 종류별 수로 계산하고, 정답도 기록도 없으면 읽지 않는다', () => {
    const d = denseReading({
      perClass: { a: { found: 0, missed: 12 }, b: { found: 0, missed: 7 } },
    });
    expect(d?.object).toEqual({ hit: 0, total: 19, rate: 0 });
    expect(d?.recall).toBe('zero');
    expect(denseReading({ perClass: {} })).toBeNull();
    expect(denseReading({})).toBeNull();
  });
  it('"거의 찾지 못함"의 기준은 서버가 정한다: 사유가 없으면 숫자만으로 제목을 바꾸지 않는다', () => {
    const base = { validationRecall: recall([1, 10], [1, 11]) };
    expect(denseReading(base)?.recall).toBeNull();
    expect(denseReading({ ...base, insufficientLocalization: false })?.recall).toBeNull();
    expect(denseReading({ ...base, insufficientLocalization: true })?.recall).toBe('low');
  });
});

it('위치 적중 목표의 경계에서 사진 단위 판정을 구분한다', () => {
  expect(denseReading({ validationRecall: recall([7, 10], [7, 10]) })?.reliable[0]?.kind).toBe(
    'photo',
  );
  expect(denseReading({ validationRecall: recall([6, 10], [7, 10]) })?.unreliable[0]?.kind).toBe(
    'photo',
  );
});
