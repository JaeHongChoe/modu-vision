import { accounts as M } from '../messages';

// 브라우저의 필수 입력·길이·형식 검사와 초점 이동은 그대로 두고 안내만 화면 언어에 맞춥니다.
function message(field: HTMLInputElement): string | null {
  const v = field.validity;
  // 새 사용자의 임시 비밀번호는 전달할 수 있게 보이는 글자 칸이다. 칸의 종류가 아니라 이름으로 고른다.
  if (/^(current_|new_|confirm_)?password$/.test(field.name)) {
    if (v.valueMissing) return M.passwordRequired;
    if (v.tooShort) return M.weak.too_short;
    if (v.tooLong) return M.weak.too_long;
  }
  if (field.name === 'username') {
    if (v.valueMissing) return M.usernameRequired;
    if (v.patternMismatch || v.tooShort || v.tooLong) return M.usernameInvalid;
  }
  if (field.name === 'display_name' && v.valueMissing) return M.displayNameRequired;
  return null;
}

/** 로그인, 비밀번호 변경, 사용자 등록과 재설정의 공통 입력 안내입니다. 입력한 값은 읽지 않습니다. */
export function localizeAccountInputs() {
  const controller = new AbortController();
  const options = { signal: controller.signal, capture: true };
  const localized = new WeakSet<HTMLInputElement>();
  const clear = (field: EventTarget | null) => {
    if (field instanceof HTMLInputElement && localized.delete(field)) field.setCustomValidity('');
  };
  // invalid는 상위 요소로 전파되지 않으므로 캡처 단계에서 처리합니다.
  document.addEventListener(
    'invalid',
    ({ target }) => {
      if (!(target instanceof HTMLInputElement) || target.validity.customError) return;
      const text = message(target);
      if (text) {
        target.setCustomValidity(text);
        localized.add(target);
      }
    },
    options,
  );
  for (const event of ['input', 'change']) {
    document.addEventListener(event, ({ target }) => clear(target), options);
  }
  document.addEventListener(
    'reset',
    ({ target }) => {
      if (target instanceof HTMLFormElement) {
        for (const field of target.elements) clear(field);
      }
    },
    options,
  );
  return () => controller.abort();
}
