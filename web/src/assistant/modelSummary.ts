import { assistantLocal as L } from '../messages.assistantLocal';
import { assistant as M } from '../messages';
import { labelName, type Timeline } from './timeline';

type Fields = Record<string, unknown>;
const count = (n: unknown) =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0 ? n : null;
const formatCount = (n: number) => n.toLocaleString('ko-KR');
const fields = (value: unknown): Fields | null =>
  !!value && typeof value === 'object' && !Array.isArray(value) ? (value as Fields) : null;
const cohort = (split: unknown) => (split === 'test' ? '시험' : split === 'val' ? '검증' : '평가');

function missLines(facts: Fields | null, unit: string, warnings: number[]) {
  const defects = count(facts?.defects),
    missed = count(facts?.missed),
    total = count(facts?.total);
  if (
    !facts ||
    !defects ||
    missed === null ||
    missed > defects ||
    (facts.total != null && (total === null || total < defects))
  ) {
    warnings.push(0);
    return ['평가한 불량 수와 놓친 불량 수를 확인하지 못했습니다.'];
  }
  if (missed) warnings.push(0);
  const lines = [
    `${unit} 불량 사진 ${formatCount(defects)}장 중 놓친 불량 ${formatCount(missed)}장`,
  ];
  const locations = count(facts.missedLocations);
  if (locations !== null && locations <= defects) {
    if (locations) warnings.push(lines.length);
    lines.push(
      `불량 위치를 찾지 못한 사진 ${formatCount(locations)}장 (불량 사진 ${formatCount(defects)}장 중)`,
    );
  }
  const over = count(facts.overcalls);
  if (over !== null && total !== null && total > defects && over <= total - defects)
    lines.push(
      `양품 사진 ${formatCount(total - defects)}장 중 불량으로 판정한 사진 ${formatCount(over)}장`,
    );
  return lines;
}

/** 저장된 평가 사진 수와 운영 기준은 다르다. 100장으로 잘릴 수 있는 예시 목록은 총계로 쓰지 않는다. */
export function modelSummary(result: Fields, labels: Pick<Timeline, 'aliases' | 'aliasOrder'>) {
  const r = M.results;
  const facts = fields(result.evaluationFacts);
  const selected = result.usedForSelection === true || result.usedForSelection === 1;
  const unit = cohort(result.split ?? facts?.split ?? (selected ? 'val' : null));
  const title = L.evaluationTitle[unit];
  const lines: string[] = [],
    warningLines: number[] = [];
  if ('evaluationFacts' in result)
    lines.push(...missLines(facts, facts?.split ? cohort(facts.split) : unit, warningLines));
  const total = count(result.total) ?? count(result.totalPhotos);
  const correct = count(result.correct);
  if (total !== null && total > 0 && correct !== null && correct <= total) {
    const rounded = Math.round((correct / total) * 100);
    const pct =
      rounded === 100 && correct < total
        ? '99% 초과'
        : rounded === 0 && correct > 0
          ? '1% 미만'
          : `${rounded}%`;
    lines.push(r.accuracy(correct, total, pct, unit));
  } else if (total !== null) lines.push(`${unit} 사진 ${formatCount(total)}장`);
  for (const [label, entry] of Object.entries(fields(result.perClass) ?? {})) {
    const c = fields(entry);
    if (c)
      lines.push(
        r.detectFound(labelName(labels, label), count(c.found), count(c.missed), count(c.false)),
      );
  }
  if (Array.isArray(result.mistakes)) {
    const errors =
      total !== null && correct !== null && correct <= total
        ? total - correct
        : count(result.mistakeCount);
    if (errors !== null) lines.push(r.mistakes(errors));
    else if (result.mistakes.length >= 100)
      lines.push(`틀린 사진 ${formatCount(result.mistakes.length)}장 이상`);
    else lines.push(r.mistakes(result.mistakes.length));
  }
  if (selected)
    lines.push(
      unit === '검증'
        ? r.selectionUsed
        : `모델 선정에 쓴 ${unit} 사진이므로 실제보다 좋게 보일 수 있습니다.`,
    );
  if (result.stale === true || result.stale === 1)
    lines.push('학습 후 자료가 바뀌었습니다. 저장된 평가 시점의 결과입니다.');
  return { title, lines, ...(warningLines.length ? { warningLines } : {}) };
}
