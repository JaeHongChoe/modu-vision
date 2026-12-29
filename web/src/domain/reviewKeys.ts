/**
 * 확인 화면의 단축키를 읽는 한곳. 글자·숫자·대괄호는 찍히는 글자(key)가 아니라 키의 자리(code)로 안다:
 * 한글 입력 상태의 P는 key가 'Process'이거나 'ㅔ'이고 code만 그대로다.
 */
type Pressed = Pick<KeyboardEvent, 'key' | 'code' | 'shiftKey'>;

/** 누른 키의 이름: 'p', '1', '[', 'arrowleft', 'escape' … (code가 없는 누름은 key로 읽는다) */
export function keyName(e: Pressed): string {
  const letter = /^Key([A-Z])$/.exec(e.code);
  if (letter) return letter[1]!.toLowerCase();
  const digit = /^(Digit|Numpad)(\d)$/.exec(e.code);
  // 숫자판은 NumLock이 꺼져 있으면 이동 키(End, Home …)이고, Shift를 누른 숫자는 기호다.
  if (digit && !e.shiftKey && (digit[1] === 'Digit' || /^(\d|Process)$/.test(e.key)))
    return digit[2]!;
  if (e.code === 'BracketLeft' && !e.shiftKey) return '[';
  if (e.code === 'BracketRight' && !e.shiftKey) return ']';
  return e.key.toLowerCase();
}

/** 글자를 쓰지 않는 입력 칸 */
const PRESSED_INPUTS = /^(checkbox|radio|range|button|submit|reset|image|file|color)$/;

/** 고르는 창이 열렸는가. 물어볼 수 없는 브라우저에서는 열린 것으로 보고 글자를 받지 않는다. */
function listOpen(select: HTMLSelectElement): boolean {
  try {
    return select.matches(':open');
  } catch {
    return true;
  }
}

/** 지금 이 자리에 글자를 쓸 수 있는가: 글자 칸, 여러 줄 칸, 열린 고르기 칸, 고칠 수 있는 요소 */
export function writesText(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (
    target.isContentEditable ||
    target.closest('[contenteditable]:not([contenteditable="false"])')
  )
    return true;
  if (target instanceof HTMLTextAreaElement) return true;
  if (target instanceof HTMLInputElement) return !PRESSED_INPUTS.test(target.type);
  return target instanceof HTMLSelectElement && listOpen(target);
}

const OWN = /^( |enter|arrow(left|right|up|down)|home|end|pageup|pagedown)$/;

/** 초점이 있는 입력 칸(확인란, 막대, 고르기 칸)이 스스로 쓰는 키인가 */
const ownKey = (target: EventTarget | null, name: string): boolean =>
  (target instanceof HTMLInputElement || target instanceof HTMLSelectElement) && OWN.test(name);

/** 화면의 단축키로 받을 키의 이름. 글자를 쓰는 자리이거나 초점이 있는 칸이 쓰는 키면 null */
export function shortcutKey(e: Pressed & Pick<KeyboardEvent, 'target'>): string | null {
  const name = keyName(e);
  return writesText(e.target) || ownKey(e.target, name) ? null : name;
}

/** 위에 열린 창이나 메뉴가 키를 받는다. 사진 뷰어 자체가 그 창 안에 있을 수도 있다. */
export function pageCovered(scope?: Element): boolean {
  const layers = document.querySelectorAll(
    'dialog[open], [role="dialog"], [role="alertdialog"], [role="menu"]',
  );
  const top = layers[layers.length - 1];
  return !!top && (!scope || !top.contains(scope));
}

/** 사진 편집기는 닫힌 선택 칸에서도 글자 키를 가로채지 않는다. */
export function editorKeysBlocked(target: EventTarget | null): boolean {
  return pageCovered() || writesText(target) || target instanceof HTMLSelectElement;
}
