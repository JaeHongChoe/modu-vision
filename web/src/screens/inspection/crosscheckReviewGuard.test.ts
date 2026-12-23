import { expect, it } from 'vitest';
import { createHttpApi } from '../../api/http';
import { trendPoints } from '../../domain/trends';
import { ConfirmGate } from './confirmGate';

it('400 ms가 되기 전에는 반올림으로 합격 키를 받지 않는다', () => {
  let now = 0;
  const gate = new ConfirmGate(400, () => now);
  gate.show('a');
  now = 399.75;
  expect(gate.press('KeyP', false, 'a').ok).toBe(false);
});

it('사진이 가려졌다 다시 나타나면 앞서 누른 단추의 입력을 버린다', () => {
  let now = 0;
  const gate = new ConfirmGate(400, () => now);
  gate.show('a');
  now = 550;
  const down = gate.point('a');
  const key = gate.press('KeyP', false, 'a');
  expect(down.ok && key.ok).toBe(true);
  gate.hide();
  gate.show('a');
  expect(down.ok && gate.stillShown(down.token)).toBe(false);
  expect(key.ok && gate.stillShown(key.token)).toBe(false);
});

it('놓친 불량을 양품으로 바꿀 때 적은 사유를 변경 요청에 담는다', async () => {
  const reason = '표면의 반사광임을 확인했습니다.';
  let sent: unknown;
  const api = createHttpApi({
    fetch: async (_, init) => {
      sent = JSON.parse(String(init?.body));
      // 변경 요청만 검사하고 결과 다시 읽기는 시작하지 않는다.
      return new Response('{}', { status: 409 });
    },
  });
  await api
    .resolveWrongPhoto('p', 'a', 'relabel', { label: 'OK', revision: 2 }, reason)
    .catch(() => undefined);
  expect(sent).toMatchObject({ label: 'OK', revision: 2, reason });
});

it('한국 시각 월요일에는 UTC 자정 양쪽의 검사가 같은 주에 들어간다', () => {
  const local = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' });
  const days = ['2026-12-20T14:59Z', '2026-12-20T23:59Z', '2026-12-21T00:01Z'].map((t) => ({
    day: local.format(new Date(t)),
    total: 1,
    passed: 0,
    failed: 0,
    pending: 1,
    routed: 1,
    yieldRate: null,
    reviewRate: 1,
  }));
  expect(trendPoints(days, 'week').map((w) => [w.from, w.total])).toEqual([
    ['2026-12-20', 1],
    ['2026-12-21', 2],
  ]);
});
