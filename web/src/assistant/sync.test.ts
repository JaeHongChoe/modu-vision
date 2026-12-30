import { describe, expect, it } from 'vitest';
import { invalidationsFor, shouldNavigate, startersFor } from './sync';
import { call, failed, ok } from './testEvents';
import type { ServerEvent } from './types';

it('사전 박스를 검수하거나 직접 고치면 사진 수정 번호와 무관하게 제안과 저장한 박스를 함께 다시 읽는다', () => {
  for (const event of [
    ok('review_prelabel', {
      photo: { revision: 0 },
      batch: { proposals: [{ status: 'rejected' }] },
    }),
    ok('review_prelabel', { photo: { revision: 1, reviewed: true } }),
    ok('put_annotation', {}),
    {
      type: 'error',
      tool: 'review_prelabel',
      reason: 'assistant_prelabel_unavailable',
      text: '대상 변경',
      status: 412,
    } as ServerEvent,
  ]) {
    expect(invalidationsFor([event], 'p')).toEqual(
      expect.arrayContaining([
        ['prelabelPhoto', 'p'],
        ['dataset', 'p'],
        ['results', 'p'],
        ['review-queue', 'p', 'label-claim'],
      ]),
    );
  }
  expect(invalidationsFor([ok('get_prelabel_photo', {})], 'p')).not.toContainEqual([
    'prelabelPhoto',
    'p',
  ]);
});

it('삭제 결과와 삭제 직전 충돌 모두 현재 검사·전송 대기와 프로젝트 목록을 갱신한다', () => {
  const error: ServerEvent = {
    type: 'error',
    tool: 'delete_project',
    text: '삭제 중단',
    reason: 'assistant_removal_changed',
    status: 412,
  };
  for (const event of [error, ok('delete_project', { deleted: 'p', complete: true })]) {
    expect(invalidationsFor([event], 'p')).toEqual(
      expect.arrayContaining([
        ['projects'],
        ['home'],
        ['operations-status', 'p'],
        ['decisions', 'p'],
        ['inspections', 'p'],
        ['webhook', 'p'],
        ['alertMail', 'p'],
        ['alertMailFailures', 'p'],
      ]),
    );
  }
});

it.each([
  [
    'field_settings',
    [
      ['fieldSettings', 'p'],
      ['access', 'p', 'second-check'],
      ['project', 'p'],
    ],
  ],
  [
    'review_settings',
    [
      ['fieldSettings', 'p'],
      ['access', 'p', 'second-check'],
      ['operations-status', 'p'],
    ],
  ],
  [
    'drift_thresholds',
    [
      ['drift', 'p'],
      ['operations-status', 'p'],
    ],
  ],
  ['set_retention', [['retention', 'p']]],
] as const)(
  '%s 성공·저장 전 변경 시 같은 프로젝트에서 관련 설정을 다시 읽는다',
  (tool, expected) => {
    for (const ev of [
      ok(tool, {}),
      { type: 'error', text: '저장하지 않았습니다.', tool, reason: 'assistant_settings_changed' },
    ] as const) {
      const keys = invalidationsFor([ev], 'p');
      for (const key of expected) expect(keys).toContainEqual(key);
      for (const key of expected) expect(invalidationsFor([ev], null)).not.toContainEqual(key);
    }
  },
);

it.each(['webhook_changed', 'webhook_missing'])(
  '%s이면 확인한 프로젝트 통보 설정을 다시 읽는다',
  (reason) => {
    const event: ServerEvent = { type: 'error', text: '거절했습니다.', reason };
    expect(invalidationsFor([event], 'first')).toContainEqual(['webhook', 'first']);
    expect(invalidationsFor([event], null)).not.toContainEqual(['webhook', null]);
  },
);

it('재색인 완료와 변경으로 인한 거절 뒤에 사진, 모델 및 보관 상태를 다시 읽습니다', () => {
  const tool = 'reindex_photos';
  for (const ev of [
    ok(tool, { indexed: 20 }),
    { type: 'error', text: '변경되었습니다.', tool, reason: 'assistant_reindex_changed' },
  ] as const) {
    const keys = invalidationsFor([ev], 'first');
    for (const key of [
      'dataset',
      'models',
      'results',
      'project',
      'retention',
      'disk',
      'search',
      'plan',
    ]) {
      expect(keys).toContainEqual([key, 'first']);
      expect(keys).not.toContainEqual([key, 'second']);
    }
    expect(keys).toContainEqual(['projects']);
    expect(keys).toContainEqual(['serverDisk']);
  }
});

describe('검사별 도우미 예시', () => {
  it('양품과 불량을 가르는 검사에서만 양품 이름표를 언급한다', () => {
    expect(startersFor('data', 'goodbad').some((s) => s.text.includes('양품 이름표'))).toBe(true);
    for (const [task, subject] of [
      ['kinds', '종류'],
      ['location', '박스'],
      ['segmentation', '영역'],
      ['anomaly', '양품'],
      ['reading', '읽을 영역'],
      ['enhancement', '사진 쌍'],
    ] as const) {
      const data = startersFor('data', task);
      expect(data.map((s) => s.text).join(' ')).toContain(subject);
      expect(data.some((s) => s.photos)).toBe(true);
      for (const where of ['data', 'train', 'result'] as const) {
        const items = startersFor(where, task);
        expect(items.length).toBeGreaterThan(0);
        for (const item of items) {
          expect(item.text).not.toContain('양품 이름표');
          expect(item.text).toMatch(/십시오\.$/);
        }
      }
    }
  });

  it('문자 읽기·사진 복원·운영에 맞는 단계를 안내하고 불러오는 중에는 예시를 숨긴다', () => {
    expect(startersFor('train', 'reading')[0]?.text).toContain('리더');
    expect(startersFor('train', 'enhancement')[0]?.text).toContain('복원');
    expect(startersFor('result', 'reading').find((s) => s.photos)?.text).toContain('읽');
    expect(startersFor('result', 'enhancement').find((s) => s.photos)?.text).toContain('복원');
    expect(startersFor('operate', 'kinds')[0]?.text).toContain('운영 모델');
    expect(startersFor('operate', 'kinds').every((s) => !s.photos)).toBe(true);
    expect(startersFor('start', 'location')).toEqual([]);
    expect(startersFor('data', undefined)).toEqual([]);
  });
});

const P = 'a1b2c3d4';
const keys = (events: ServerEvent[], project: string | null = P) =>
  invalidationsFor(events, project).map((k) => JSON.stringify(k));

describe('invalidationsFor: 도우미가 바꾼 것을 화면이 다시 읽는다', () => {
  it.each(['revision_required', 'revision_conflict'])(
    '%s 거절 뒤 열려 있는 사진 목록과 대기 목록도 최신 상태로 읽는다',
    (reason) => {
      expect(keys([{ type: 'error', status: 409, text: '저장 거절', reason }])).toEqual(
        expect.arrayContaining(
          ['dataset', 'results', 'organize', 'fieldPending', 'prelabelPhoto'].map((key) =>
            JSON.stringify([key, P]),
          ),
        ),
      );
    },
  );

  it('프로젝트를 만들면 목록과 새 프로젝트를 다시 읽는다', () => {
    expect(keys([call('create_project'), ok('create_project', { id: 'new00001' })], null)).toEqual([
      '["projects"]',
      '["project","new00001"]',
    ]);
  });

  it.each(['exclude_photos', 'restore_photos', 'purge_excluded'])(
    '%s 뒤에는 제외한 사진과 저장 공간을 갱신한다',
    (tool) => {
      expect(keys([ok(tool, {})])).toEqual(
        expect.arrayContaining(['organize', 'disk'].map((key) => JSON.stringify([key, P]))),
      );
    },
  );

  it.each(['create_snapshot', 'delete_snapshot'])(
    '%s 뒤 저장한 시점 목록과 비교 결과를 다시 읽는다',
    (tool) => {
      expect(keys([ok(tool, {})])).toContain(JSON.stringify(['organize', P]));
    },
  );

  it('사진·이름표를 바꾸면 사진 목록, 학습 준비 상태, 프로젝트를 다시 읽는다', () => {
    for (const tool of [
      'import_photos',
      'patch_photo',
      'bulk_move',
      'delete_photos',
      'create_label',
      'rename_label',
      'delete_label',
    ])
      expect(keys([ok(tool, {})])).toEqual(
        expect.arrayContaining([
          '["dataset","a1b2c3d4"]',
          '["plan","a1b2c3d4"]',
          '["project","a1b2c3d4"]',
          '["projects"]',
        ]),
      );
    expect(keys([ok('put_annotation', {})])).toContain('["results","a1b2c3d4"]');
  });

  it('양품 이름표를 바꾸면 결과(합격/불합격 해석)도 다시 읽는다', () => {
    expect(keys([ok('patch_project', { normalLabel: 'x' })])).toEqual(
      expect.arrayContaining(['["projects"]', '["project","a1b2c3d4"]', '["results","a1b2c3d4"]']),
    );
  });

  it('학습을 시작하면 프로젝트 상태와 작업을 다시 읽는다', () => {
    expect(keys([ok('start_training', { id: 'j', state: 'queued' })])).toEqual(
      expect.arrayContaining(['["project","a1b2c3d4"]', '["job"]', '["plan","a1b2c3d4"]']),
    );
  });

  it('1초마다 오는 진행 확인은 상태나 회차가 바뀔 때만 다시 읽게 한다', () => {
    const same = (epoch: number) =>
      ok('get_job', { id: 'j', state: 'running', stage: 'training', epoch });
    const one = keys([same(1)]);
    const repeated = keys([same(1), same(1), same(1)]);
    expect(repeated).toEqual(one);
    expect(one).toEqual(['["job"]', '["project","a1b2c3d4"]']);
  });

  it('학습이 끝나면 결과 화면이 읽는 것을 모두 다시 읽는다', () => {
    expect(keys([ok('get_job', { id: 'j', state: 'done' })])).toEqual(
      expect.arrayContaining([
        '["results","a1b2c3d4"]',
        '["samples","a1b2c3d4"]',
        '["inspections","a1b2c3d4"]',
        '["dataset","a1b2c3d4"]',
      ]),
    );
  });

  it('판정은 시험 사진 목록을, 결과 확인과 모델 비교는 시험 사용 기록도 다시 읽는다', () => {
    expect(keys([ok('predict', { verdict: 'OK' })])).toContain('["samples","a1b2c3d4"]');
    expect(keys([ok('model_results', { total: 1 })])).toEqual([
      '["results","a1b2c3d4"]',
      '["models","a1b2c3d4"]',
    ]);
    expect(keys([ok('compare_models', {})])).toEqual(['["models","a1b2c3d4"]']);
  });

  it('읽기만 한 단계와 실패한 단계는 아무것도 무효화하지 않는다', () => {
    expect(keys([ok('list_photos', {}), ok('get_project', {}), ok('list_projects', {})])).toEqual(
      [],
    );
    expect(keys([failed('import_photos', 409), call('delete_photos')])).toEqual([]);
  });

  it('실행이 끝나면(최종 답변·오류) 이 프로젝트가 읽는 것을 모두 다시 읽는다', () => {
    for (const type of ['final', 'error'] as const) {
      const out = keys([{ type, text: 'x' }]);
      expect(out).toEqual(
        expect.arrayContaining([
          '["projects"]',
          '["project","a1b2c3d4"]',
          '["dataset","a1b2c3d4"]',
          '["job"]',
          '["assistant","usage"]',
        ]),
      );
    }
    expect(keys([{ type: 'final', text: 'x' }], null)).toEqual([
      '["projects"]',
      '["job"]',
      '["assistant","usage"]',
    ]);
  });

  it('같은 키는 한 번만 낸다', () => {
    const out = keys([ok('import_photos', {}), ok('patch_photo', {}), ok('create_label', {})]);
    expect(new Set(out).size).toBe(out.length);
  });
});

describe('shouldNavigate: 사용자가 요청했고 방해가 되지 않을 때만 이동한다', () => {
  const base = { follow: true, busy: false, here: false, alreadyDone: false };
  it('요청한 경우에만', () => {
    expect(shouldNavigate(base)).toBe(true);
    expect(shouldNavigate({ ...base, follow: false })).toBe(false);
  });
  it('입력 중이거나 방금 조작했으면 이동하지 않는다', () => {
    expect(shouldNavigate({ ...base, busy: true })).toBe(false);
  });
  it('이미 그 화면이거나 이 단계로 이미 이동했으면 이동하지 않는다', () => {
    expect(shouldNavigate({ ...base, here: true })).toBe(false);
    expect(shouldNavigate({ ...base, alreadyDone: true })).toBe(false);
  });
});

describe('진행 사건', () => {
  it('같은 작업의 진행은 상태나 회차가 바뀔 때만 다시 읽고, 끝나면 결과까지 다시 읽는다', () => {
    const progress = (state: string, epoch: number) => ({
      type: 'progress' as const,
      text: '작업 진행 상태',
      progressId: 'j1',
      result: { id: 'j1', state, stage: 'training', epoch },
    });
    const keys = invalidationsFor([progress('running', 1)], 'p1').map((k) => k.join(':'));
    expect(keys).toEqual(['job', 'project:p1']);
    const done = invalidationsFor([progress('done', 5)], 'p1').map((k) => k.join(':'));
    expect(done).toContain('results:p1');
  });
});
