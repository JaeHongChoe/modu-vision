import { afterEach, expect, it } from 'vitest';
import { Http } from './http/client';
import { ApiError } from './types';
import {
  clearStartCheck,
  currentStartCheck,
  reportStartCheck,
  updateStartCheck,
} from './startCheck';

function answer(status: number, body: unknown) {
  return new Http({
    fetch: async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
  });
}

afterEach(clearStartCheck);

it('업그레이드 확인 중이라는 503을 받으면 그 프로젝트와 진행 정도를 알리고 서버 문장을 보인다', async () => {
  const http = answer(503, {
    code: 'upgrade_check_running',
    message: '업그레이드 확인을 진행하는 중입니다.',
    details: { done: 2, total: 7 },
  });
  const failure = await http.get('/projects/ab12cd34/review?kind=line').catch((e: unknown) => e);
  expect(failure).toBeInstanceOf(ApiError);
  expect((failure as ApiError).code).toBe('upgrade_check_running');
  expect((failure as ApiError).message).toBe('업그레이드 확인을 진행하는 중입니다.');
  expect(currentStartCheck()).toMatchObject({ project: 'ab12cd34', done: 2, total: 7 });
});

it('다른 503이나 프로젝트 밖의 요청은 알리지 않는다', async () => {
  const other = answer(503, {
    code: 'decision_change_pending',
    message: '잠시 뒤 다시 시도하십시오.',
  });
  await other.get('/projects/ab12cd34/review').catch(() => undefined);
  const outside = answer(503, { code: 'upgrade_check_running', message: '확인 중' });
  await outside.get('/projects').catch(() => undefined);
  const refused = answer(409, { code: 'upgrade_check_running', message: '확인 중' });
  await refused.get('/projects/ab12cd34').catch(() => undefined);
  expect(currentStartCheck()).toBeNull();
});

it('첫 화면 요약이 받은 503은 본문이 밝힌 프로젝트를 알린다', async () => {
  const home = answer(503, {
    code: 'upgrade_check_running',
    message: '업그레이드 확인을 진행하는 중입니다.',
    details: { done: 1, total: 4, project: 'ef56ab78' },
  });
  await home.get('/home').catch(() => undefined);
  expect(currentStartCheck()).toMatchObject({ project: 'ef56ab78', done: 1, total: 4 });
});

it('처음 알게 된 시각은 유지하고 진행 정도만 고친다. 끝나면 지운다', () => {
  reportStartCheck('/projects/ab12cd34/decisions', { done: '3', total: -1 });
  const first = currentStartCheck();
  // 숫자가 아닌 값은 모르는 것으로 둔다.
  expect(first).toMatchObject({ project: 'ab12cd34', done: null, total: null });
  reportStartCheck('/projects/ab12cd34', { done: 1, total: 7 });
  updateStartCheck(5, 7);
  expect(currentStartCheck()).toEqual({ project: 'ab12cd34', done: 5, total: 7, at: first!.at });
  clearStartCheck();
  expect(currentStartCheck()).toBeNull();
});

it('같은 숫자라도 집계 단계가 달라지면 단위와 설명을 바꾼다', () => {
  const path = '/projects/p1/review';
  reportStartCheck(path, { done: 1, total: 2, recount: '판정 기록' });
  reportStartCheck(path, { done: 1, total: 2, recount: '부품 묶음' });
  expect(currentStartCheck()?.recount).toBe('부품 묶음');
  updateStartCheck(1, 2, '다음 기준의 판정 기록');
  expect(currentStartCheck()?.recount).toBe('다음 기준의 판정 기록');
  updateStartCheck(1, 2);
  expect(currentStartCheck()?.recount).toBeUndefined();
});
