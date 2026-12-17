import { num } from './domain/num';

// maxlength는 붙여 넣은 끝을 자르고 보조 평면 문자를 두 자리로 센다.
// 실제로 보낼 문자열의 길이를 서버와 같은 단위로 확인한다.
export function lengthWarning(value: string, limit: number) {
  if (value.length <= limit) return null;
  let count = value.length;
  for (const char of value) if (char.length === 2) count--;
  return count > limit ? `현재 ${num(count)}자입니다. ${num(limit)}자 이하로 줄이십시오.` : null;
}
