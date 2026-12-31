import { describe, expect, it } from 'vitest';
import {
  ConfirmGate,
  LastAct,
  MIN_DWELL_MS,
  QUESTION_READ_MS,
  dwellFor,
  photoKey,
  keepsEarly,
} from './confirmGate';

it('다음 사진을 그리는 동안의 이른 누름은 그 사진이 나온 뒤에도 말하고, 사진을 떠나면 지운다', () => {
  expect(keepsEarly(null, '2@0')).toBe(true);
  expect(keepsEarly('2@0', '2@0')).toBe(true);
  expect(keepsEarly('1@0', null)).toBe(false);
  expect(keepsEarly('1@0', '2@0')).toBe(false);
});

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

  it('only Enter and the button confirm a pass that was asked again, not the letter key', () => {
    const c = clock();
    const gate = new ConfirmGate(MIN_DWELL_MS, c.now);
    gate.show('a');
    c.tick(500);
    const confirms = (code: string) => {
      const r = gate.press(code, false, 'a');
      gate.release(code);
      return r.ok && r.token.confirms;
    };
    expect(['KeyP', 'KeyA', 'Digit1'].map(confirms)).toEqual([false, false, false]);
    expect(['Enter', 'NumpadEnter', 'Space'].map(confirms)).toEqual([true, true, true]);
    const pointed = gate.point('a');
    expect(pointed.ok && pointed.token.confirms).toBe(true);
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

describe('LastAct: 방금 기록한 자리의 다른 단추', () => {
  /** (100, 100)에서 act를 포인터로 눌러 기록한 창 */
  const after = (act = 'OK', type = 'mouse') => {
    const c = clock();
    const last = new LastAct(c.now);
    last.down(type, 100, 100);
    last.click(1);
    last.acted(act);
    return { c, last };
  };

  it('refuses another act pressed at the place of the last one, however often and however late', () => {
    for (const type of ['mouse', 'pen']) {
      const { c, last } = after('closure', type);
      last.shown(true);
      for (let i = 0; i < 5; i++) {
        c.tick(60_000);
        last.down(type, 100, 100);
        expect(last.refuses('OK')).toBe('mouse');
      }
    }
  });

  it('refuses nothing when only two of the three conditions hold', () => {
    // 포인터로 기록한 것이 아니다: 키로 기록했다 (포인터는 앞서 같은 자리를 눌렀다)
    const byKey = after();
    byKey.last.key();
    byKey.last.acted('OK');
    byKey.last.down('mouse', 100, 100);
    expect(byKey.last.refuses('NG')).toBeNull();
    // 아직 기록한 것이 없다: 누르기만 했다
    const none = new LastAct();
    none.down('mouse', 100, 100);
    none.down('mouse', 100, 100);
    expect(none.refuses('NG')).toBeNull();
    // 자리를 떠났다
    const moved = after().last;
    moved.down('mouse', 109, 100);
    expect(moved.refuses('NG')).toBeNull();
    // 같은 일이다
    const same = after().last;
    same.down('mouse', 100, 100);
    expect(same.refuses('OK')).toBeNull();
  });

  it('ends with a move of more than 8 px, also when the pointer comes back', () => {
    const { last } = after();
    last.move('mouse', 108, 100);
    last.down('mouse', 100, 100);
    expect(last.refuses('NG')).toBe('mouse');
    last.move('mouse', 109, 100);
    last.move('mouse', 100, 100);
    last.down('mouse', 100, 100);
    expect(last.refuses('NG')).toBeNull();
  });

  it('counts a drag that left the place before the button was let go', () => {
    const last = new LastAct();
    last.down('mouse', 100, 100);
    last.move('mouse', 120, 100);
    last.click(1);
    last.acted('OK');
    last.down('mouse', 120, 100);
    expect(last.refuses('NG')).toBeNull();
  });

  it('takes keys and presses of assistive technology', () => {
    const { last } = after();
    last.down('mouse', 100, 100);
    last.key();
    expect(last.refuses('NG')).toBeNull();
    last.down('mouse', 100, 100);
    last.click(0);
    expect(last.refuses('NG')).toBeNull();
  });

  it('does not count the press that only arms a button', () => {
    const { last } = after('NG');
    last.move('mouse', 300, 300);
    // 합격의 첫 누름은 기록이 아니므로 acted를 부르지 않는다: 두 번째 누름도, 그 자리의 불합격도 받는다
    last.down('mouse', 300, 300);
    expect(last.refuses('OK')).toBeNull();
    last.down('mouse', 300, 300);
    expect(last.refuses('OK')).toBeNull();
    expect(last.refuses('NG')).toBeNull();
  });

  it('takes a touch at that place once the sentence has been in view for the reading time', () => {
    const { c, last } = after('OK', 'touch');
    c.tick(60_000);
    last.down('touch', 110, 110);
    expect(last.refuses('NG')).toBe('touch');
    last.shown(true);
    c.tick(QUESTION_READ_MS - 1);
    last.down('touch', 100, 100);
    expect(last.refuses('NG')).toBe('touch');
    c.tick(1);
    last.down('touch', 100, 100);
    expect(last.refuses('NG')).toBeNull();
    // 문장이 사라진 뒤의 두 번째 누름(한 번 더 눌러야 하는 합격)도 받는다. 또 다른 단추는 받지 않는다.
    last.shown(false);
    last.down('touch', 100, 100);
    expect(last.refuses('NG')).toBeNull();
    expect(last.refuses('undo')).toBe('touch');
  });

  it('forgets a touch taken after the reading time when another photo is opened', () => {
    // 불합격을 터치로 기록했고, 다음 사진의 합격은 안내를 읽은 뒤의 첫 누름으로만 받았다 (한 번 더 눌러야 한다)
    const { c, last } = after('NG', 'touch');
    last.turned();
    last.down('touch', 100, 100);
    expect(last.refuses('OK')).toBe('touch');
    last.shown(true);
    c.tick(QUESTION_READ_MS);
    last.down('touch', 100, 100);
    expect(last.refuses('OK')).toBeNull();
    last.shown(false);
    // 같은 사진의 두 번째 누름은 받는다
    last.down('touch', 100, 100);
    expect(last.refuses('OK')).toBeNull();
    // 키로 다른 사진을 열었다: 그 자리는 다시 마지막으로 기록한 불합격의 자리다
    last.key();
    last.turned();
    last.down('touch', 100, 100);
    expect(last.refuses('OK')).toBe('touch');
    expect(last.refuses('NG')).toBeNull();
  });

  it('starts the reading time again when the sentence went out of view', () => {
    const { c, last } = after('OK', 'touch');
    last.shown(true);
    c.tick(900);
    last.shown(false);
    last.shown(true);
    c.tick(900);
    last.down('touch', 100, 100);
    expect(last.refuses('NG')).toBe('touch');
  });

  it('takes a touch elsewhere at once: more than 24 px away', () => {
    const { last } = after('OK', 'touch');
    last.down('touch', 124, 100);
    expect(last.refuses('NG')).toBe('touch');
    last.down('touch', 125, 100);
    expect(last.refuses('NG')).toBeNull();
  });
});
