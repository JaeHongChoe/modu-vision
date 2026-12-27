import { Link } from 'react-router-dom';
import type { ModelUse, RoutingForecast } from '../../api/generated';
import { evidencePath } from './PassEvidence';

export function operatingStep(use: ModelUse) {
  const next =
    use.code === 'not_usable' || use.wrongClasses.length
      ? use.action
      : use.code === 'misses'
        ? '놓친 불량 사진을 확인하고 다시 학습하십시오.'
        : '폴더 검사를 시작하십시오.';
  return '현재 운영 모델입니다. ' + next;
}

export function UseNotice({ use }: { use?: ModelUse | null }) {
  if (!use) return null;
  const warn = use.code !== 'usable';
  return (
    <p className={warn ? 'warn-text' : undefined} data-model-use={use.code}>
      <strong>{use.sentence}</strong> {use.action}
      {use.bound && <strong> {use.bound}</strong>}
    </p>
  );
}

/** 이후 검사에서 독립 확인한 것은 사진이 아닌 부품 묶음이다. */
export function LaterMisses({
  projectId,
  forecast,
}: {
  projectId: string;
  forecast: RoutingForecast;
}) {
  const field = forecast.field;
  if (
    !field?.confirmed ||
    field.deletedReview ||
    !Number.isSafeInteger(field.missed) ||
    field.missed < 0 ||
    field.missed > field.confirmed
  )
    return null;
  return (
    <Link className="link" to={evidencePath(projectId)}>
      이후 검사에서 놓쳤을 불량 {field.missed.toLocaleString('ko-KR')}개 / 사람이 확정한 불량 부품{' '}
      {field.confirmed.toLocaleString('ko-KR')}개
    </Link>
  );
}
