import { useState } from 'react';
import type { InspectionRow } from '../../api';
import { isAuditSample, isPending, reviewReason, shortHold } from '../../domain/inspection';
import { inspection as M } from '../../messages';
import { reviewFlow as RF } from '../../messages.review';

/** 서버가 줄인 사진. 열 수 없는 사진은 깨진 그림 대신 이유를 말한다. */
export function RowThumb({ row }: { row: InspectionRow }) {
  const [failed, setFailed] = useState(false);
  if (!row.thumbnailUrl || failed || row.processingError)
    return (
      <span className="run-thumb run-thumb-empty" role="img" aria-label={M.rowFailed}>
        –
      </span>
    );
  return (
    <img
      className="run-thumb"
      src={row.thumbnailUrl}
      alt=""
      loading="lazy"
      decoding="async"
      width={64}
      height={64}
      onError={() => setFailed(true)}
    />
  );
}

/**
 * 확정을 기다리는 사진이 재검으로 온 이유. 상태 낱말 뒤에 이어 쓴다.
 * 표본 확인 사진에는 보이지 않는다: 이유를 읽으면 모델의 판단을 알고 사진을 보게 된다.
 */
export function RowReason({ row, usual = null }: { row: InspectionRow; usual?: string | null }) {
  if (!isPending(row) || isAuditSample(row) || !row.reason) return null;
  // 가장 많은 사유는 표 위에 한 번 있다. 행에는 다른 사유만 쓴다.
  const reason = reviewReason(row);
  if (!row.needsReview && usual && reason === usual) return null;
  const text = reason && shortHold(reason);
  return row.needsReview ? (
    <span className="note-line">
      {row.reason !== 'legacy_model_inputs' && <>{RF.firstReasonTitle} · </>}
      {text}
    </span>
  ) : (
    <> · {text}</>
  );
}
