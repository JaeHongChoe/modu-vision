import { expect, it } from 'vitest';
import { inputAlerts } from './inputAlerts';

it('오늘 집계와 같은 서버 날짜로 마지막 사진과 연속 중복 경고를 표시한다', () => {
  const row = {
    id: 'device',
    state: 'running' as const,
    inputStopped: true,
    modelMismatch: false,
    lastPhotoAt: '2026-12-01T03:14:00Z',
    modelId: null,
    expectedIntervalSeconds: 30,
  };
  const duplicateFrames = {
    consecutive: 0,
    lastAlertAt: '2026-12-01T03:12:00Z',
    skipped: 3,
    recentNames: [],
  };
  const status = { activeModelId: null, watches: [{ ...row, duplicateFrames }], lineKeys: [row] };
  const clock = { timeZone: 'UTC-06:00', legacy: false };
  const alerts = inputAlerts(status, undefined, true, clock);
  expect(alerts).toHaveLength(2);
  expect(alerts[0]?.text).toContain('2026-11-30 21:12');
  for (const alert of alerts) {
    expect(alert.text).toContain('마지막 사진 · 2026-11-30 21:14');
    expect(alert.text).toContain('현장 시간대 UTC-06:00');
  }
  expect(inputAlerts(status)[0]?.text).toContain('2026-12-01 03:14 (UTC)');
});

it('shows stopped input and model mismatch independently for each source', () => {
  const row = {
    id: 'one',
    state: 'running' as const,
    inputStopped: true,
    modelMismatch: true,
    lastPhotoAt: null,
    modelId: null,
    expectedIntervalSeconds: 30,
  };
  const alerts = inputAlerts({
    activeModelId: null,
    watches: [row],
    lineKeys: [{ ...row, inputStopped: false }],
  });
  expect(alerts.map((a) => a.text)).toEqual([
    '실시간 검사 one · 예상 간격(30초) 안에 사진을 접수하지 못했습니다. 장비의 저장 상태와 입력 폴더를 확인하십시오. 현재 운영 모델과 검사 모델이 다릅니다.',
    '라인 one · 현재 운영 모델과 검사 모델이 다릅니다.',
  ]);
  const modelId = 'job_ab12cdef0123456789';
  const named = inputAlerts(
    {
      activeModelId: 'job_new',
      watches: [],
      lineKeys: [{ ...row, modelId, displayName: '입고 라인' }],
    },
    () => '분류 경량형 (모델 번호 ab12cd)',
  );
  expect(named[0]?.text).toContain('입고 라인');
  expect(named[0]?.text).toContain('검사 모델 · 분류 경량형 (모델 번호 ab12cd)');
  expect(named[0]?.text).not.toContain(modelId);
});

it('이름과 번호 앞 여덟 글자가 같은 장비의 라인 입력 경고도 키 번호로 구분한다', () => {
  const row = {
    state: 'stopped' as const,
    inputStopped: false,
    modelMismatch: false,
    lastPhotoAt: null,
    modelId: null,
    expectedIntervalSeconds: 30,
    canResume: true,
    stopReason: '장비 점검',
    displayName: '최종 검사 장비',
  };
  const ids = ['00000000a', '00000000b', '123456789'];
  const alerts = inputAlerts({
    activeModelId: null,
    watches: [],
    lineKeys: ids.map((id) => ({ ...row, id })),
  });
  expect(alerts).toHaveLength(3);
  ids.forEach((id, i) => {
    expect(alerts[i]?.text).toContain(row.displayName);
    expect(alerts[i]?.text).toContain(i === 2 ? id.slice(0, 8) : id);
    expect(alerts[i]?.resume).toEqual({ id, line: true, number: 0 });
  });
});

it('판정에는 답하지만 사진 도착을 기록하지 못한 라인을 알린다', () => {
  const row = {
    id: 'first',
    state: 'running' as const,
    inputStopped: false,
    modelMismatch: false,
    lastPhotoAt: null,
    modelId: null,
    expectedIntervalSeconds: 30,
    activityIssue: '이 라인의 최근 사진 도착 시각을 기록하지 못했습니다.',
  };
  const status = { activeModelId: null, watches: [], lineKeys: [row] };
  expect(inputAlerts(status).map((a) => a.text)).toEqual([`라인 first · ${row.activityIssue}`]);
  expect(inputAlerts({ ...status, lineKeys: [{ ...row, activityIssue: null }] })).toEqual([]);
});

it('중지 사유는 남기고 권한과 관계없이 재개하라고 하던 안내는 분리한다', () => {
  const row = {
    id: 'first',
    state: 'stopped' as const,
    inputStopped: false,
    modelMismatch: false,
    lastPhotoAt: null,
    modelId: null,
    expectedIntervalSeconds: 30,
    canResume: true,
    stopReason: '모델이 변경되었습니다. 운영 모델을 확인한 뒤 라인 입력을 재개하십시오.',
  };
  const labels = inputAlerts({ activeModelId: null, watches: [], lineKeys: [row] });
  expect(labels.map((a) => a.text)).toEqual(['라인 first · 모델이 변경되었습니다.']);
  expect(labels[0]?.resume).toEqual({ id: 'first', line: true, number: 0 });
  const independent = inputAlerts({ activeModelId: null, watches: [row], lineKeys: [] });
  expect(independent[0]?.text).toContain(row.stopReason);
});

it('단일 설치의 장비 미도착은 폴더 감시 및 팀 서버의 안내와 구별한다', () => {
  const row = {
    id: 'device',
    state: 'running' as const,
    inputStopped: true,
    modelMismatch: false,
    lastPhotoAt: null,
    modelId: null,
    expectedIntervalSeconds: 30,
  };
  const status = { activeModelId: null, watches: [row], lineKeys: [row] };
  const [watch, line] = inputAlerts(status, undefined, false);
  expect(watch?.soloMonitor).toBe(false);
  expect(watch?.text).toBe(
    '실시간 검사 device · 예상 간격(30초) 안에 사진을 접수하지 못했습니다. 장비의 저장 상태와 입력 폴더를 확인하십시오.',
  );
  expect(line?.soloMonitor).toBe(true);
  expect(line?.text).toContain('혼자 쓰는 설치에서는 장비의 사진을 받을 수 없습니다.');
  expect(line?.text).not.toContain('장비가 사진을 보내고');
  const team = inputAlerts(status, undefined, true);
  expect(team.every((item) => !item.soloMonitor)).toBe(true);
  expect(team[1]?.text).toContain('장비가 사진을 보내고 있는지 확인하십시오.');
});

it('확인을 기다리는 사본 정리와 쓰지 못한 사본을 출력 폴더와 장수로 알린다', () => {
  const row = {
    id: 'device',
    state: 'stopped' as const,
    inputStopped: false,
    modelMismatch: false,
    lastPhotoAt: null,
    modelId: null,
    expectedIntervalSeconds: 30,
    stopReason: '서버에 해당 폴더가 없습니다.',
    copiesWaiting: {
      name: '보관함',
      output: '/srv/out',
      cause: 'unavailable' as const,
      since: '2026-12-01T03:12:00Z',
      count: 7,
    },
  };
  const alerts = inputAlerts({
    activeModelId: null,
    watches: [row],
    lineKeys: [],
    storageIssues: ['copies_confirm', 'copies_not_written', 'backups_unreadable'],
    copyQuestions: [{ name: '보관함', output: '/srv/out', count: 1_250, total: 1_260 }],
  }).map((alert) => alert.text);
  expect(alerts).toHaveLength(3);
  expect(alerts[0]).toContain(
    '출력 폴더 ‘보관함’에 검사 사본을 쓰지 못했습니다. 출력 폴더를 열거나 쓸 수 없습니다. 폴더 경로와 공유 연결, 서비스 계정의 쓰기 권한을 확인하십시오. 기다리는 사본 7장.',
  );
  expect(alerts[1]).toContain('지울 사본 1,250장');
  expect(alerts[2]).toContain('가장 최근 백업');
  const stopReason =
    '출력 폴더 ‘보관함’에 검사 사본을 쓰지 못했습니다. 공유 폴더와의 연결이 끊겼습니다. 공유 서버와 출력 폴더의 연결 상태를 확인하십시오.';
  const [specific] = inputAlerts({
    activeModelId: null,
    watches: [{ ...row, stopReason }],
    lineKeys: [],
  });
  expect(specific?.text).toContain(`${stopReason} 기다리는 사본 7장.`);
  expect(specific?.text).not.toContain('다시 시작');
});

it('저장 문제의 알림은 문제의 이름으로 구분하고, 폴더마다 있는 알림만 폴더를 붙인다', () => {
  const keys = inputAlerts({
    activeModelId: 'model-1',
    watches: [],
    lineKeys: [],
    storageIssues: ['model_files_changed', 'copies_confirm'],
    copyQuestions: ['/srv/a', '/srv/b'].map((output) => ({
      name: '보관함',
      output,
      count: 7,
      total: 7,
    })),
  }).map((alert) => alert.key);
  // 운영 현황은 위의 알림이 이미 말한 파일 변경을 이 이름으로 뺀다.
  expect(keys).toEqual(['model_files_changed', 'copies_confirm /srv/a', 'copies_confirm /srv/b']);
});
