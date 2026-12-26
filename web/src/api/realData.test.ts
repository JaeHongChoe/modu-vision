import { describe, expect, it } from 'vitest';
import { exchange } from '../messages.site';
import { friendlyMessage } from './errors';
import { SessionError, accountError, validUsername } from './session';
import { detectionResults } from './http/detectionMapping';
import type { DetectionDataset } from './types';

// 실제 자료가 드러낸 거절을 화면이 한국어로 말하는지 확인한다.

it('원래 이름표를 그대로 쓸 때와 이름을 합칠 때의 안내를 구별한다', () => {
  expect(exchange.collision('얼룩', '얼룩')).toBe('기존 ‘얼룩’ 이름표를 그대로 사용합니다.');
  expect(exchange.collision('새 얼룩', '얼룩')).toBe(
    '‘새 얼룩’ 이름표를 기존 ‘얼룩’ 이름표와 합칩니다.',
  );
});

it('같게 보이는 철자와 지원하지 않는 이름표 형식을 한국어 한 문장으로 말한다', () => {
  expect(exchange.spelling('긁힘·', 1, '긁힘')).toBe(
    '‘긁힘·’ 이름표 1개는 ‘긁힘’ 이름표와 같게 보입니다.',
  );
  expect(friendlyMessage('label_spellings', 'server')).toContain('같게 보이는 이름표가 있어');
  const refused = friendlyMessage('invalid_labels', '서버 문장', {
    relativePath: 'export.json',
    reason: 'unsupported_format',
  });
  expect(refused).toBe(
    '이 형식은 지원하지 않습니다. 해당 도구에서 COCO 또는 YOLO로 내보낸 뒤 그 파일을 가져오십시오.',
  );
  expect(friendlyMessage('invalid_labels', '', { relativePath: 'a.xml' })).toContain('a.xml');
});

it('사진 한 장과 묶음 전체의 전송 한도를 구별한다', () => {
  expect(friendlyMessage('too_large', '크기 초과')).toContain('50 MiB');
  const message = friendlyMessage('too_large', '크기 초과', {
    scope: 'upload',
    limitBytes: 256 * 1024 ** 2,
  });
  expect(message).toContain('256 MiB');
  expect(message).toContain('서버에 등록한 폴더');
  expect(message).not.toContain('50 MiB');
});

describe('이름표 가져오기: 쓸 수 없는 클래스 이름', () => {
  it("'/'가 든 이름을 짚고 고치는 법을 말한다", () => {
    const text = friendlyMessage(
      'invalid_label',
      "쓸 수 없는 이름표입니다: '스크래치/찍힘'. 1~64자, / \\ : 없이, 점으로 시작하지 않게 정하십시오.",
    );
    expect(text).toContain("이름표 '스크래치/찍힘'");
    expect(text).toContain("'/'");
    expect(text).toContain('classes.txt');
    expect(text).not.toContain('invalid_label');
  });
  it('지금 서버는 details.label로 이름을 준다 (문장에서 읽지 않는다)', () => {
    const text = friendlyMessage(
      'invalid_label',
      '이름표는 제어 문자 없이 1~100자로 입력하십시오.',
      { label: '긁힘\n찍힘' },
    );
    expect(text).toContain("이름표 '긁힘·찍힘'");
    expect(text).toContain('1~100자');
    expect(text).toContain('classes.txt');
    expect(friendlyMessage('invalid_label', '…', { label: '  ' })).toContain('빈 이름표');
  });
  it('이름을 읽을 수 없으면 일반 문장', () => {
    expect(friendlyMessage('invalid_label', '이름표는 글자여야 합니다.')).toBe(
      '이름표 이름을 확인하십시오.',
    );
  });
});

describe('관리자가 정하지 않은 주소에서 로그인', () => {
  const refused = (code: string, details?: Record<string, unknown>) =>
    accountError(new SessionError(403, 'Forbidden', code, details), 'login');
  it('권한이 아니라 주소가 까닭임을 말하고 접속할 주소를 모두 알려 준다', () => {
    expect(
      refused('address_not_allowed', {
        addresses: ['https://vision.example.internal:8443', 'https://192.0.2.10:8443'],
      }),
    ).toBe(
      '이 주소로는 로그인할 수 없습니다. 관리자가 설정한 주소로 접속하십시오: ' +
        'https://vision.example.internal:8443, https://192.0.2.10:8443',
    );
  });
  it('주소가 오지 않았거나 주소가 아닌 값이면 문장만 보인다', () => {
    for (const details of [undefined, { addresses: 'x' }, { addresses: [1, 'javascript:0'] }])
      expect(refused('address_not_allowed', details)).toBe(
        '이 주소로는 로그인할 수 없습니다. 관리자가 설정한 주소로 접속하십시오.',
      );
  });
  it('서버가 주소를 확인하지 못한 때와 권한이 없는 때는 문장이 다르다', () => {
    expect(refused('address_unconfirmed')).toContain('접속 주소를 확인하지 못했습니다');
    expect(refused('forbidden')).toBe('관리자만 볼 수 있는 화면입니다.');
  });
});

describe('로그인 아이디: 영문자·숫자와 일부 기호만', () => {
  it('규칙은 서버 검증과 같다', () => {
    expect(validUsername('inspector-demo')).toBe(true);
    expect(validUsername('검사자-시연')).toBe(false);
    expect(validUsername('ab')).toBe(false);
  });
  it('서버의 영어 거절을 한국어로', () => {
    expect(
      accountError(new SessionError(422, 'Username must contain 3 to 80 safe characters')),
    ).toContain('한글');
    expect(accountError(new SessionError(422, 'Username is unavailable'))).toContain('이미');
    expect(accountError(new Error('500'))).toContain('요청을 처리할 수 없습니다');
  });
  it('서버의 거절 코드로 정한다 (문장이 바뀌어도 깨지지 않는다)', () => {
    expect(accountError(new SessionError(422, '', 'invalid_username'))).toContain('한글');
    expect(accountError(new SessionError(409, '', 'username_taken'))).toContain('이미');
    expect(accountError(new SessionError(422, '', 'invalid_display_name'))).toContain('표시 이름');
    expect(accountError(new SessionError(409, '', 'last_administrator'))).toContain(
      '마지막 관리자',
    );
    expect(accountError(new SessionError(404, '', 'unknown_user'))).toContain('찾을 수 없습니다');
  });
});

describe('검출 결과가 0에 가까우면 제목이 그렇게 말한다', () => {
  const dataset: DetectionDataset = {
    kind: 'detection',
    classes: ['긁힘'],
    photos: [],
    annotations: {},
    readiness: {} as DetectionDataset['readiness'],
  };
  it('하나도 찾지 못함 + 사전 학습 없음', () => {
    const r = detectionResults(
      {
        split: 'val',
        usedForSelection: true,
        totalPhotos: 19,
        perClass: { 긁힘: { found: 0, missed: 21, false: 30 } },
        trainingOptions: { pretrained: false },
        mistakes: [],
      },
      dataset,
    );
    expect(r.headline.before).toBe('모델이 검증 사진의 불량 21곳 중 하나도 찾지 못했습니다');
    // 이전 서버(사유 없음): 다음 할 일 하나는 사전 학습 파일 확인
    expect(r.dense?.next).toBe('pretrainedOff');
    expect(r.dense?.unreliable.map((i) => i.kind)).toEqual(['object', 'falseMarks']);
    expect(r.weak).toBe(true);
  });
  it('계약 값(validationRecall, pretrainedWeights)이 있으면 그것으로 읽는다', () => {
    const r = detectionResults(
      {
        split: 'val',
        usedForSelection: true,
        totalPhotos: 24,
        defectivePhotos: 19,
        photosWithMatchedDefect: 5,
        perClass: { 긁힘: { found: 0, missed: 21, false: 30 } },
        validationRecall: {
          photo: { hit: 0, total: 19, rate: 0 },
          object: { hit: 0, total: 62, rate: 0 },
        },
        pretrainedWeights: { used: false, reason: 'file_missing' },
        mistakes: [],
      },
      dataset,
    );
    // 종류별 합(21)이 아니라 서버의 정답 박스 수(62)
    expect(r.headline.before).toBe('모델이 검증 사진의 불량 62곳 중 하나도 찾지 못했습니다');
    expect(r.dense?.photo).toEqual({ hit: 0, total: 19, rate: 0 });
    expect(r.dense?.next).toBe('pretrainedFile');
  });
  it('충분히 찾으면 이전처럼 평가 문장', () => {
    const r = detectionResults(
      {
        split: 'val',
        usedForSelection: false,
        totalPhotos: 10,
        perClass: { 긁힘: { found: 9, missed: 1, false: 0 } },
        mistakes: [],
      },
      dataset,
    );
    expect(r.headline.before).toContain('평가했습니다');
    expect(r.weak).toBeUndefined();
  });
});
