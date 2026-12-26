import type { AccelerationView } from '../api/acceleration';
import { acceleration as X } from '../messages.acceleration';
import { formatStampSeconds } from './format';

/** 폴더·실시간 검사가 준비한 모델을 이어 쓰는지, 사진마다 새로 준비하는지 */
export function sessionReuseText(reuse: NonNullable<AccelerationView['sessionReuse']>): string {
  const checked = reuse.checkedAt
    ? X.session.checked(reuse.photos ?? 0, formatStampSeconds(reuse.checkedAt))
    : '';
  if (reuse.state === 'not_shown')
    // graph·engine은 연산 이름이 아니라 모델 전체를 가리킨다
    return X.session.not_shown(
      (reuse.refused ?? []).filter((r) => r !== 'graph' && r !== 'engine'),
    );
  return (
    (reuse.state === 'differs' ? X.session.differs(reuse.differing ?? 0) : X.session[reuse.state]) +
    checked
  );
}
