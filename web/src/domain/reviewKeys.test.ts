import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { keyName, shortcutKey, writesText } from './reviewKeys';

const key = (key: string, code: string, shiftKey = false) => ({ key, code, shiftKey });

// 단위 시험에는 문서가 없다. 읽는 성질만 갖춘 요소로 대신하고, 실제 칸은 e2e/review-walk가 본다.
class Element_ {
  isContentEditable = false;
  inside: Element_ | null = null;
  closest() {
    return this.isContentEditable ? this : this.inside;
  }
}
class Input_ extends Element_ {
  constructor(public type: string) {
    super();
  }
}
class TextArea_ extends Element_ {}
class Select_ extends Element_ {
  constructor(public matches: () => boolean) {
    super();
  }
}
beforeAll(() => {
  vi.stubGlobal('HTMLElement', Element_);
  vi.stubGlobal('HTMLInputElement', Input_);
  vi.stubGlobal('HTMLTextAreaElement', TextArea_);
  vi.stubGlobal('HTMLSelectElement', Select_);
});
afterAll(() => vi.unstubAllGlobals());

const asTarget = (element: Element_) => element as unknown as EventTarget;
const input = (type: string) => new Input_(type);

/** 요소에 초점이 있을 때의 누름 */
const on = (target: Element_, pressed: ReturnType<typeof key>) =>
  shortcutKey({ ...pressed, target: asTarget(target) });

describe('단축키의 이름', () => {
  it('한글 입력 상태에서도 키의 자리로 읽는다', () => {
    for (const written of ['p', 'P', 'Process', 'ㅔ', 'ㅖ'])
      expect(keyName(key(written, 'KeyP'))).toBe('p');
    for (const written of ['f', 'Process', 'ㄹ']) expect(keyName(key(written, 'KeyF'))).toBe('f');
    expect(keyName(key('Process', 'Digit3'))).toBe('3');
    expect(keyName(key('Process', 'BracketRight'))).toBe(']');
  });

  it('이동 키가 된 숫자판과 Shift를 누른 숫자는 숫자가 아니다', () => {
    expect(keyName(key('1', 'Numpad1'))).toBe('1');
    expect(keyName(key('End', 'Numpad1'))).toBe('end');
    expect(keyName(key('!', 'Digit1', true))).toBe('!');
    expect(keyName(key('{', 'BracketLeft', true))).toBe('{');
  });

  it('자리를 모르는 누름은 글자로 읽는다', () => {
    expect(keyName(key('F', ''))).toBe('f');
    expect(keyName(key('Escape', 'Escape'))).toBe('escape');
  });
});

describe('조절 칸에 초점이 있을 때', () => {
  it('확인란, 막대, 닫힌 고르기 칸, 단추에서는 글자를 받는다', () => {
    const select = new Select_(() => false);
    for (const target of [
      input('checkbox'),
      input('radio'),
      input('range'),
      select,
      new Element_(),
    ])
      for (const pressed of [key('p', 'KeyP'), key('Process', 'KeyP')])
        expect(on(target, pressed)).toBe('p');
  });

  it('그 칸이 쓰는 키는 칸에 남긴다', () => {
    for (const target of [input('checkbox'), input('range')])
      for (const own of [' ', 'Enter', 'ArrowLeft', 'ArrowRight', 'Home', 'End'])
        expect(on(target, key(own, own))).toBeNull();
    expect(on(new Element_(), key('ArrowRight', 'ArrowRight'))).toBe('arrowright');
  });

  it('글자를 쓰는 칸에서는 쓰는 중이든 아니든 받지 않는다', () => {
    const select = new Select_(() => true);
    const editable = new Element_();
    editable.isContentEditable = true;
    for (const target of [
      input('text'),
      input('search'),
      input('number'),
      new TextArea_(),
      select,
      editable,
    ])
      for (const pressed of [key('p', 'KeyP'), key('Process', 'KeyP'), key('ㅔ', 'KeyP')])
        expect(on(target, pressed)).toBeNull();
    const inside = new Element_();
    inside.inside = editable;
    expect(writesText(asTarget(inside))).toBe(true);
  });

  it('열렸는지 알 수 없는 고르기 칸은 열린 것으로 본다', () => {
    const select = new Select_(() => {
      throw new SyntaxError('unknown pseudo-class');
    });
    expect(on(select, key('p', 'KeyP'))).toBeNull();
  });
});
