import { Link } from 'react-router-dom';
import type { ModelUse, RoutingForecast } from '../../api/generated';
import { operatePath } from '../operation/paths';

export function UseNotice({ use }: { use?: ModelUse | null }) {
  if (!use) return null;
  return (
    <p className={use.code === 'usable' ? undefined : 'warn-text'} data-model-use={use.code}>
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
  if (!field?.confirmed || field.deletedReview) return null;
  return (
    <Link className="link" to={operatePath(projectId, 'model')}>
      이후 검사에서 놓쳤을 불량 {field.missed.toLocaleString('ko-KR')}개 / 사람이 확정한 불량 부품{' '}
      {field.confirmed.toLocaleString('ko-KR')}개
    </Link>
  );
}
