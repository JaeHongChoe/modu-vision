import { describe, expect, it } from 'vitest';
import { friendlyMessage } from './api/errors';
import { modelPackage } from './messages';
import {
  correctionWarning,
  diskCapacity,
  diskRate,
  diskSize,
  projectRemovalWork,
  removalWarning,
  removalStatement,
  storageText,
} from './messages.lifecycle';

describe('프로젝트 삭제와 정정 통보', () => {
  it('삭제 전과 후에 각각 건수를 밝히고 직접 알리도록 안내한다', () => {
    const before = projectRemovalWork({ undeliveredCorrections: 2 });
    const after = correctionWarning(3, true);
    const message = '판정 번호 test-1 외 2건을 수신처에 직접 알려 주십시오.';
    expect(
      projectRemovalWork({ correctionMessage: message, undeliveredCorrections: 3 }).trim(),
    ).toBe(message);
    expect(before).toContain('2건을 보낼 수 없습니다');
    expect(after).toContain('3건을 보내지 못했습니다');
    for (const message of [before, after]) expect(message).toContain('수신처에 직접 알려');
  });

  it('응답이 없을 때는 승인 전 수량과 판정 번호를 그대로 보인다', () => {
    const row = { secondChecks: null, undecided: 2, correctionMessage: '판정 번호 abc.' };
    const before = removalStatement(row, 'lost');
    expect(before).toContain('승인 전에 확인한 내용');
    expect(before).toContain('두 번째 확인 대기 건수는 확인하지 못했습니다.');
    expect(before).toContain('판정하지 않은 재검 2장');
    expect(before).toContain(row.correctionMessage);
    expect(removalStatement({ ...row, secondChecks: 0 })).toContain('두 번째 확인 대기 0장');
  });

  it('알 수 없는 건수와 0건을 구별한다', () => {
    for (const n of [null, undefined]) {
      expect(projectRemovalWork({ undeliveredCorrections: n })).toContain('확인할 수 없습니다');
      expect(correctionWarning(n, true)).toContain('확인할 수 없습니다');
    }
    expect(projectRemovalWork({ undeliveredCorrections: 0 })).toBe('');
    expect(correctionWarning(0, true)).toBe('');
  });
});

describe('여유 공간 비교', () => {
  const minimumFreeBytes = 5 * 1024 ** 3;
  const totalBytes = minimumFreeBytes * 8;
  const capacity = (freeBytes: number) => diskCapacity({ totalBytes, freeBytes, minimumFreeBytes });
  const refusal = (freeBytes: number) =>
    friendlyMessage('disk_nearly_full', '', { freeBytes, minimumFreeBytes });

  it('작은 파일과 빈 파일을 구별하고 모델 크기는 0.1 MiB까지 비교한다', () => {
    expect(diskSize(0)).toBe('0 B');
    expect(diskSize(1024 ** 2 - 1)).toBe('1 MiB 미만');
    expect(diskSize(1024 ** 2)).toBe('1.0 MiB');
    expect(modelPackage.size(20)).toBe('20 B');
    expect(modelPackage.size(1024)).toBe('1 KiB');
    expect(modelPackage.size(157.25 * 1024 ** 2)).toBe('157.3 MiB');
    expect(modelPackage.size(1024 ** 3)).toBe('1,024.0 MiB');
    expect(modelPackage.size(NaN)).toBe('미측정');
  });

  it('한 바이트라도 다르면 같은 용량이 더 작다고 표시하지 않는다', () => {
    expect(capacity(minimumFreeBytes - 1)).toMatchObject({
      free: '5,368,709,119바이트',
      minimum: '5,368,709,120바이트',
      lowSpace: true,
    });
    expect(capacity(minimumFreeBytes)).toMatchObject({
      free: '5.0 GiB',
      minimum: '5.0 GiB',
      lowSpace: false,
    });
    expect(capacity(minimumFreeBytes + 1)).toMatchObject({
      free: '5,368,709,121바이트',
      minimum: '5,368,709,120바이트',
      lowSpace: false,
    });
  });

  it('507 거절 시 현재 용량 부족과 저장 후 남길 용량 부족을 구분한다', () => {
    expect(refusal(minimumFreeBytes - 1)).toContain('5,368,709,119바이트');
    expect(refusal(minimumFreeBytes - 1)).toContain('5,368,709,120바이트보다 적습니다.');
    expect(refusal(minimumFreeBytes)).toContain('작업 후 최소 여유 공간이 5.0 GiB 이상');
    expect(refusal(minimumFreeBytes + 1)).not.toContain('보다 적습니다');
    expect(refusal(1)).toContain('여유 공간은 1 MiB 미만입니다.');
    expect(refusal(-1)).not.toMatch(/0 Mi?B/);
    expect(refusal(NaN)).not.toContain('NaN');
  });

  it('공간 부족 원인과 수치는 유지하고 역할에 맞는 요청 대상을 한 번만 안내한다', () => {
    for (const free of [NaN, minimumFreeBytes - 1, minimumFreeBytes, minimumFreeBytes + 1]) {
      const detail = refusal(free);
      const owner = storageText(true, detail);
      const staff = storageText(false, detail);
      expect(owner).toContain('직접 정리할 수 없으면 설치 관리자에게 공간 확보를 요청하십시오.');
      expect(owner).not.toContain('서버 관리자에게');
      expect(staff).toContain('서버 관리자에게 공간 확보를 요청하십시오.');
      expect(staff).not.toContain('설치 관리자에게');
      if (Number.isFinite(free)) {
        expect(staff).toBe(detail);
        expect(owner).toBe(
          detail.replace('서버 관리자에게', '직접 정리할 수 없으면 설치 관리자에게'),
        );
      }
    }
  });

  it('사용량이 조금이라도 있거나 남으면 0%나 100%로 단정하지 않는다', () => {
    expect(diskRate(capacity(0).ratio)).toBe('100.0%');
    expect(diskRate(capacity(1).ratio)).toBe('99.9% 초과');
    expect(diskRate(capacity(minimumFreeBytes).ratio)).toBe('87.5%');
    expect(diskRate(capacity(totalBytes - 1).ratio)).toBe('0.1% 미만');
    expect(diskRate(capacity(totalBytes).ratio)).toBe('0.0%');
    expect(diskRate(capacity(totalBytes + 1).ratio)).toBe('미확인');
    expect(capacity(NaN)).toMatchObject({ lowSpace: null, free: '미확인' });
  });
});

describe('사진 원본을 확인하지 못했을 때', () => {
  it('끝난 모델의 평가에서는 바뀐 사진과 할 일을, 그 밖에는 사진 폴더 확인을 안내한다', () => {
    const evaluated = friendlyMessage('photo_integrity', '서버 문장', { evaluationPhoto: 'a.png' });
    expect(evaluated).toBe(
      '학습 후 사진이 없어졌거나 바뀌어 결과를 다시 계산할 수 없습니다: a.png. 다시 학습하십시오.',
    );
    const original = { evaluationPhoto: 'a.png', changed: 'original' };
    expect(friendlyMessage('photo_integrity', '서버 문장', original)).toBe(
      '서버에 보관한 사진 원본이 없거나 내용이 달라 결과를 계산할 수 없습니다: a.png. 관리자에게 사진 폴더 확인과 재색인을 요청하십시오.',
    );
    for (const details of [undefined, { photoIds: ['p_1'] }])
      expect(friendlyMessage('photo_integrity', '서버 문장', details)).toContain('재색인');
  });
});

it('삭제로 풀리는 보류만 구분한다', () => {
  expect(removalWarning({ unidentified: 0, fileNames: 0, pictures: 0 })).toBe('');
  const text = removalWarning({ unidentified: 2, fileNames: 3, pictures: 1 });
  expect(text).toContain('프로젝트 전체의 합격을 보류한 기록 2건');
  expect(text).toContain('같은 파일 이름의 합격을 보류한 기록 3건');
  expect(text).toContain('같은 사진의 합격을 보류한 기록 1건');
  expect(removalWarning(null)).toContain('확인할 수 없습니다');
});
