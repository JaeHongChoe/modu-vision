/**
 * 낱말 끝소리에 맞춘 조사. 이름표·프로젝트 이름·파일 이름처럼 화면이 채우는 값 뒤에 쓴다.
 * 한글이나 숫자로 끝나면 맞는 조사 하나를 고르고, 끝소리를 알 수 없는 글자(영문, 기호)이면 '을(를)'처럼 둘을 함께 적는다.
 */
export type Josa = '을/를' | '은/는' | '이/가' | '와/과' | '으로/로' | '이라고/라고';

const UNKNOWN: Record<Josa, string> = {
  '을/를': '을(를)',
  '은/는': '은(는)',
  '이/가': '이(가)',
  '와/과': '와(과)',
  '으로/로': '(으)로',
  '이라고/라고': '(이)라고',
};
/** [받침 있음, 받침 없음] */
const FORMS: Record<Josa, [string, string]> = {
  '을/를': ['을', '를'],
  '은/는': ['은', '는'],
  '이/가': ['이', '가'],
  '와/과': ['과', '와'],
  '으로/로': ['으로', '로'],
  '이라고/라고': ['이라고', '라고'],
};
/** 숫자를 읽었을 때의 끝소리: 영·일·삼·육·칠·팔은 받침이 있고, 그중 일·칠·팔은 ㄹ이다. */
const DIGIT_FINAL = '1101001110';
const DIGIT_RIEUL = '0100000110';

/** 끝소리: 받침 없음 'open', ㄹ 받침 'rieul', 그 밖의 받침 'closed', 알 수 없으면 null */
function ending(word: string): 'open' | 'rieul' | 'closed' | null {
  // 닫는 따옴표·괄호는 소리가 없으므로 건너뛴다.
  const last = word
    .normalize('NFC')
    .replace(/['"’”)\]\s]+$/u, '')
    .slice(-1);
  if (!last) return null;
  if (last >= '0' && last <= '9') {
    const d = Number(last);
    return DIGIT_RIEUL[d] === '1' ? 'rieul' : DIGIT_FINAL[d] === '1' ? 'closed' : 'open';
  }
  const code = last.charCodeAt(0) - 0xac00;
  if (code < 0 || code > 11171) return null;
  const final = code % 28;
  return final === 0 ? 'open' : final === 8 ? 'rieul' : 'closed';
}

/** 낱말 뒤에 붙일 조사만 돌려준다 (낱말과 조사 사이에 따옴표가 올 때 쓴다). */
export function particle(word: string, pair: Josa): string {
  const end = ending(word);
  if (end === null) return UNKNOWN[pair];
  const [closed, open] = FORMS[pair];
  if (pair === '으로/로') return end === 'closed' ? closed : open;
  return end === 'open' ? open : closed;
}

/** 낱말에 조사를 붙여 돌려준다. */
export function josa(word: string, pair: Josa): string {
  return word + particle(word, pair);
}
