import type { AccelerationView } from '../api/acceleration';
import { acceleration as X } from '../messages.acceleration';
import { formatStampSeconds } from './format';

/** 폴더·실시간 검사가 준비한 모델을 이어 쓰는지, 사진마다 새로 준비하는지 */
export function sessionReuseText(reuse: NonNullable<AccelerationView['sessionReuse']>): string {
  const checked = reuse.checkedAt
    ? X.session.checked(reuse.photos ?? 0, formatStampSeconds(reuse.checkedAt))
    : '';
  return (
    (reuse.state === 'differs' ? X.session.differs(reuse.differing ?? 0) : X.session[reuse.state]) +
    checked
  );
}
