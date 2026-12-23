// 불러 주거나 옮겨 적을 때 헷갈리는 글자(0·o, 1·l·i)는 쓰지 않는다.
const LETTERS = 'abcdefghjkmnpqrstuvwxyz23456789';
const GROUPS = 4;
const SIZE = 4;

/** 고르게 뽑은 글자 하나. 나머지로 줄이면 앞쪽 글자가 더 자주 나오므로 남는 범위는 버린다. */
function letter(): string {
  const limit = 256 - (256 % LETTERS.length);
  const byte = new Uint8Array(1);
  do crypto.getRandomValues(byte);
  while (byte[0]! >= limit);
  return LETTERS[byte[0]! % LETTERS.length]!;
}

/**
 * 관리자가 전달할 임시 비밀번호 (예: k7mq-2hxr-w9cd-t4vn). 약 79비트의 난수다.
 * 서버의 규칙(backend/password_policy.py)에 맞는다: 12자 이상이고, 묶음이 서로 달라 되풀이가 아니며,
 * 묶음 사이의 '-' 때문에 차례대로 이은 글자나 흔한 낱말이 될 수 없다. 로그인 아이디가 우연히 들어가면 다시 만든다.
 * 값은 돌려주기만 한다. 기록하거나 저장하지 않는다.
 */
export function temporaryPassword(username = ''): string {
  const name = username.toLowerCase();
  for (;;) {
    const groups = Array.from({ length: GROUPS }, () =>
      Array.from({ length: SIZE }, letter).join(''),
    );
    const value = groups.join('-');
    if (new Set(groups).size < GROUPS || new Set(value).size < 6) continue;
    if (name.length >= 3 && value.includes(name)) continue;
    return value;
  }
}
