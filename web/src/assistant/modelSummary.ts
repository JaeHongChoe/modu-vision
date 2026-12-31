import { assistantLocal as L } from '../messages.assistantLocal';
import { assistant as M, training } from '../messages';
import { classReview } from '../messages.routing';
import { comparisonIds } from '../domain/modelNames';
import { classificationCounts } from '../domain/comparePhotos';
import { accuracyText } from '../domain/resultOutcome';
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
    errors = count(facts?.misclassifiedDefects),
    total = count(facts?.total);
  if (
    !facts ||
    !defects ||
    missed === null ||
    missed > defects ||
    (facts.misclassifiedDefects != null &&
      (errors === null || errors < missed || errors > defects)) ||
    (facts.total != null && (total === null || total < defects))
  ) {
    warnings.push(0);
    return ['평가한 불량 수와 놓친 불량 수를 확인하지 못했습니다.'];
  }
  if (missed || errors) warnings.push(0);
  const basis = `${unit} 불량 사진 ${formatCount(defects)}장 중`;
  const lines = [
    errors == null
      ? `${basis} 놓친 불량 ${formatCount(missed)}장`
      : `${basis} ${classReview.count(errors)} · ${classReview.criterion} ${formatCount(missed)}장` +
        (errors && !missed ? `. ${classReview.reviewed}` : ''),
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

/**
 * 전체는 언제나 `사람이 확인할 사진`이다. 재검과 보류한 합격 후보는 서버가 준 것만 그 이름으로 말하고,
 * 없는 항목을 전체에서 빼거나 더해 만들지 않는다 (V21).
 */
function reviewText(all: number, unsure: number | null, held: number | null) {
  if (unsure === all && held === 0) return `재검 ${formatCount(all)}장`;
  const parts =
    unsure !== null && held !== null
      ? unsure + held === all && training.reviewParts(unsure, held)
      : unsure !== null
        ? `재검 ${formatCount(unsure)}`
        : held !== null && `보류한 합격 후보 ${formatCount(held)}`;
  return `${training.colPersonReview} ${formatCount(all)}장${parts ? `(${parts})` : ''}`;
}

/** 비교가 실제로 끝난 모델과 사용한 사진을 표시합니다. 답이 다르면 순위를 제시하지 않습니다. */
export function comparisonSummary(
  title: string,
  result: Fields,
  names: Record<string, string> = {},
) {
  const models = Array.isArray(result.models) ? result.models.map(fields) : [];
  const ids = comparisonIds(models.map((m) => m?.modelId));
  if (!ids)
    return {
      title,
      lines: ['비교한 모델을 확인할 수 없습니다. 모델 화면에서 비교 결과를 확인하십시오.'],
      warningLines: [0],
    };
  const lines: string[] = [];
  const warningLines: number[] = [];
  const total = count(result.total);
  if (total && (result.split === 'test' || result.split === 'val')) {
    lines.push(`${cohort(result.split)} 사진 ${formatCount(total)}장으로 비교했습니다.`);
  } else if (result.split !== 'test') {
    warningLines.push(lines.length);
    lines.push('비교에 쓴 사진 묶음을 확인할 수 없습니다.');
  }
  if (result.rankingAllowed === false || count(result.differentLabelPhotos)) {
    warningLines.push(lines.length);
    lines.push('정답이 다르거나 평가하지 못한 사진이 있어 순위를 매기지 않습니다.');
  }
  ids.forEach((id, index) => {
    const m = models[index];
    const detail = [names[id] ?? L.unnamed.model];
    if (m && total && m.total === total && !m.failed) {
      const wrong = count(m.wrong);
      const review = count(m.review);
      const classification = 'misclassifiedDefects' in m || (wrong !== null && m.missed != null);
      const data = classification && classificationCounts(m, total);
      if ((wrong && wrong <= total) || (classification && !data)) warningLines.push(lines.length);
      if (classification)
        detail.push(data ? missLines(m, cohort(result.split), [])[0]! : classReview.count(null));
      if (wrong !== null && wrong <= total)
        detail.push(`${classification ? '전체 ' : ''}오분류 ${formatCount(wrong)}장`);
      const [unsure, held] = [count(m.modelReview), count(m.heldPasses)];
      if (review !== null && review <= total) detail.push(reviewText(review, unsure, held));
    }
    lines.push(detail.join(' · '));
  });
  if (result.split === 'test') {
    warningLines.push(lines.length);
    lines.push(
      '이 결과로 모델을 고르면 같은 시험 사진을 독립적인 최종 성능 근거로 다시 쓸 수 없습니다.',
    );
  } else if (result.split === 'val') lines.push(M.results.selectionUsed);
  return { title, lines, warningLines };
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
    // 선택에 썼는지 서버가 말하지 않은 묶음은, 시험 사진이 아니면 비율을 적지 않는다.
    const apart = result.usedForSelection === false || result.usedForSelection === 0;
    const pct = accuracyText({
      correct,
      total,
      usedForSelection: selected || (!apart && unit !== '시험'),
    });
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
