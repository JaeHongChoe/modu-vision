import { describe, expect, it } from 'vitest';
import { invalidationsFor, shouldNavigate } from './sync';
import { call, failed, ok } from './testEvents';
import type { ServerEvent } from './types';

const P = 'a1b2c3d4';
const keys = (events: ServerEvent[], project: string | null = P) =>
  invalidationsFor(events, project).map((k) => JSON.stringify(k));

describe('invalidationsFor: 도우미가 바꾼 것을 화면이 다시 읽는다', () => {
  it('프로젝트를 만들면 목록과 새 프로젝트를 다시 읽는다', () => {
    expect(keys([call('create_project'), ok('create_project', { id: 'new00001' })], null)).toEqual([
      '["projects"]',
      '["project","new00001"]',
    ]);
  });

  it('사진·이름표를 바꾸면 사진 목록, 학습 준비 상태, 프로젝트를 다시 읽는다', () => {
    for (const tool of [
      'import_photos',
      'patch_photo',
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

  it('정상 이름표를 바꾸면 결과(합격/불합격 해석)도 다시 읽는다', () => {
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

  it('판정은 시험 사진 목록을, 결과 확인은 결과를 다시 읽는다', () => {
    expect(keys([ok('predict', { verdict: 'OK' })])).toContain('["samples","a1b2c3d4"]');
    expect(keys([ok('model_results', { total: 1 })])).toEqual(['["results","a1b2c3d4"]']);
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
        ]),
      );
    }
    expect(keys([{ type: 'final', text: 'x' }], null)).toEqual(['["projects"]', '["job"]']);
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
