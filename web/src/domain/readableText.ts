/** 공백·제어 문자·결합 문자나 한글 채움 문자·빈 점자만으로 이름이나 검토 근거를 만들지 않는다. */
export function readableText(text: string) {
  return /[\p{L}\p{N}\p{P}\p{S}]/u.test(text.replace(/[\u115f\u1160\u2800\u3164\uffa0]/gu, ''));
}

/** 제어 문자와 줄바꿈, 문자 방향을 바꾸는 표시를 장비 이름으로 쓰지 않는다. */
export function unsafeNameBreak(value: string) {
  return /[\p{Cc}\p{Zl}\p{Zp}\p{Bidi_Control}]/u.test(value);
}
