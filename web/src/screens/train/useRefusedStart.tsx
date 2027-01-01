import { useState, type ReactNode } from 'react';
import { ApiError, ConfirmationRequired, type TrainingOptions } from '../../api/types';
import { DesignationBlockerNote, StartConfirmation } from './StartChecks';

/**
 * 고른 설정으로는 운영에 지정할 수 없는 모델이 되어 서버가 시작을 거절했을 때, 같은 확인 상자를 보인다.
 * 확인은 그 거절에만 해당한다: 다시 거절되면 다시 확인한다.
 */
export function useRefusedStart(error: Error | null): {
  note: ReactNode;
  confirmations: TrainingOptions['confirmations'];
} {
  const [agreed, setAgreed] = useState<Error | null>(null);
  const earlier = error instanceof ApiError && error.code === 'outcome_unknown' ? error : null;
  const refusal = earlier ? earlier.cause : error;
  if (!(refusal instanceof ConfirmationRequired)) return { note: null, confirmations: undefined };
  const confirmed = agreed === refusal;
  return {
    note: (
      <>
        {earlier && <p role="alert">{earlier.message}</p>}
        <DesignationBlockerNote blocker={refusal.blocker}>
          <StartConfirmation
            titled
            confirmed={confirmed}
            onConfirm={(value) => setAgreed(value ? refusal : null)}
          />
        </DesignationBlockerNote>
      </>
    ),
    confirmations: confirmed ? [refusal.blocker.code] : undefined,
  };
}
