import { describe, expect, it } from 'vitest';
import { ConfirmGate, MIN_DWELL_MS, dwellFor, photoKey } from './confirmGate';

function clock(start = 1000) {
  let t = start;
  return {
    now: () => t,
    tick: (ms: number) => {
      t += ms;
    },
  };
}

describe('ConfirmGate', () => {
  it('never allows less than 400 ms, only longer', () => {
    expect(dwellFor(undefined)).toBe(MIN_DWELL_MS);
    expect(dwellFor(0)).toBe(400);
    expect(dwellFor(120)).toBe(400);
    expect(dwellFor(Number.NaN)).toBe(400);
    expect(dwellFor(900)).toBe(900);
    const gate = new ConfirmGate(10);
    expect(gate.dwellMs).toBe(400);
    gate.setDwell(50);
    expect(gate.dwellMs).toBe(400);
  });

  it('refuses the evaluated 26 ms and 50 ms double press on the next, unseen photo', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    const first = photoKey(3, 1);
    const second = photoKey(4, 1);
    gate.show(first);
    c.tick(2000);
    const a = gate.press('KeyP', false, first);
    expect(a.ok).toBe(true);
    // 확정하자 다음 사진이 열린다 (26 ms 뒤 다 그려짐)
    gate.hide();
    c.tick(26);
    gate.show(second);
    c.tick(10);
    gate.release('KeyP');
    c.tick(14);
    // 첫 누름 50 ms 뒤 두 번째 누름
    const b = gate.press('KeyP', false, second);
    expect(b).toEqual({ ok: false, reason: 'early' });
    gate.release('KeyP');
    // 사진을 본 뒤에는 받는다
    c.tick(400);
    const later = gate.press('KeyP', false, second);
    expect(later.ok).toBe(true);
    if (later.ok) expect(later.token.visibleMs).toBeGreaterThanOrEqual(400);
  });

  it('ignores auto-repeat and needs the key released before the next confirmation', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    gate.show('a');
    c.tick(500);
    expect(gate.press('KeyF', false, 'a').ok).toBe(true);
    gate.show('b');
    c.tick(600);
    expect(gate.press('KeyF', true, 'b')).toEqual({ ok: false, reason: 'repeat' });
    // 반복 표시가 없는 브라우저에서도, 떼지 않았으면 받지 않는다
    expect(gate.press('KeyF', false, 'b')).toEqual({ ok: false, reason: 'held' });
    // 다른 확정 키도 앞의 키를 떼기 전에는 받지 않는다
    expect(gate.press('KeyP', false, 'b')).toEqual({ ok: false, reason: 'held' });
    gate.release('KeyP');
    expect(gate.point('b')).toEqual({ ok: false, reason: 'held' });
    gate.release('KeyF');
    expect(gate.press('KeyF', false, 'b').ok).toBe(true);
  });

  it('binds a press to the photo on screen and drops it if the photo changed', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    gate.show('a');
    c.tick(700);
    const r = gate.press('KeyP', false, 'a');
    expect(r.ok).toBe(true);
    gate.show('b');
    if (r.ok) expect(gate.stillShown(r.token)).toBe(false);
    // 화면에 없는 사진에 대한 입력은 받지 않는다
    gate.release('KeyP');
    c.tick(700);
    expect(gate.press('KeyP', false, 'a')).toEqual({ ok: false, reason: 'hidden' });
  });

  it('restarts the dwell when the photo is hidden and shown again, keeps it for the same photo', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    gate.show('a');
    c.tick(300);
    gate.show('a');
    c.tick(150);
    expect(gate.point('a').ok).toBe(true);
    gate.hide();
    gate.show('a');
    c.tick(100);
    expect(gate.point('a')).toEqual({ ok: false, reason: 'early' });
  });

  it('a new revision of the same photo is a different photo', () => {
    expect(photoKey(7, 1)).not.toBe(photoKey(7, 2));
  });

  it('takes a reject but no pass while only a part of the photo is on the screen', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    gate.show('a', false);
    c.tick(5000);
    expect(gate.point('a')).toEqual({ ok: false, reason: 'part' });
    expect(gate.point('a', { reject: false })).toEqual({ ok: false, reason: 'part' });
    const reject = gate.point('a', { reject: true });
    expect(reject.ok).toBe(true);
    if (reject.ok) expect(gate.stillShown(reject.token)).toBe(true);
  });

  it('counts the pass from the moment the whole photo came into view', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    gate.show('a', false);
    c.tick(5000);
    gate.whole(true);
    c.tick(399);
    expect(gate.point('a')).toEqual({ ok: false, reason: 'early' });
    c.tick(1);
    const pass = gate.point('a');
    expect(pass.ok && pass.token.visibleMs).toBe(400);
  });

  it('drops a pass already pressed when a part of the photo is covered, but keeps the reject', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    gate.show('a');
    c.tick(1000);
    const pass = gate.point('a');
    const reject = gate.point('a', { reject: true });
    gate.whole(false);
    expect(pass.ok && gate.stillShown(pass.token)).toBe(false);
    expect(reject.ok && gate.stillShown(reject.token)).toBe(true);
    // 다시 다 보여도 앞서 누른 합격은 되살아나지 않고 시간을 처음부터 잰다
    gate.whole(true);
    expect(pass.ok && gate.stillShown(pass.token)).toBe(false);
    expect(gate.point('a')).toEqual({ ok: false, reason: 'early' });
  });

  it('still asks for the photo and the dwell time before a reject', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    expect(gate.point('a', { reject: true })).toEqual({ ok: false, reason: 'hidden' });
    gate.show('a', false);
    c.tick(399);
    expect(gate.press('KeyF', false, 'a', { reject: true })).toEqual({
      ok: false,
      reason: 'early',
    });
  });
});
