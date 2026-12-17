/**
 * 화면 본문에 나오면 안 되는 내부 식별자: 서버 작업 번호(job_…), 학습 레시피 식별자, 학습 엔진 이름.
 * 모델은 modelTitle(표시 이름)과 modelNumber(짧은 번호)로만 부른다. 관리자의 지원 문의용 접힘은 닫혀 있을 때
 * 화면 글자에 들어가지 않으므로 이 검사에 걸리지 않는다. 시험(단위·브라우저)이 함께 쓴다.
 */
const PATTERNS: RegExp[] = [
  /\bjob_[0-9a-z]/,
  /\banomalib[_/]/i,
  /\bfrozen_(?:resnet|classifier)/,
  /\befficientnet_b\d/,
  /\b(?:oriented_)?yolox_(?:tiny|s)\b/,
  /\brfdetr_/,
  /\bsegnext_[ts]\b/,
  /\bpatch_(?:resnet|dinov2)/,
  /\b(?:wide_)?resnet\d+(?:_\d)?\.(?:a1|racm)_in1k\b/,
  /\bgetitune\b/i,
  /\bpatchcore\b/,
];

/** 글 속의 내부 식별자 (없으면 빈 목록) */
export function rawIdentifiersIn(text: string): string[] {
  const found: string[] = [];
  for (const line of text.split('\n')) {
    if (PATTERNS.some((p) => p.test(line))) found.push(line.trim());
  }
  return found;
}
