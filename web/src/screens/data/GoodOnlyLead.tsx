import { Link } from 'react-router-dom';
import { useApi, useCapabilities, useSampleInfo } from '../../api';
import { synthetic as SY } from '../../messages.synthetic';

/**
 * 양품만 있는 사진 화면의 머리말. 불량 사진 추가를 먼저, 이상 영역 찾기는 학습 환경이 있는 서버에서만 그다음에 권한다.
 * 없는 서버에서는 이유와 관리자가 설치할 것을 말한다. 합성 실험은 맨 아래 막대에 남긴다.
 * 설치 여부를 읽는 중이거나 읽지 못했으면 이상 영역 찾기를 권하지 않는다.
 */
export function GoodOnlyLead({ confirmed }: { confirmed: boolean }) {
  const sample = useSampleInfo().data;
  const hasTask = Boolean(useCapabilities().anomalyTask);
  const hasSite = Boolean(useApi().site);
  const missing = sample?.unavailableTasks?.anomaly;
  const offered = hasTask && hasSite && !!sample && !missing;
  return (
    <>
      <p className="lead">{SY.goodOnlyLead(confirmed)}</p>
      {offered && (
        <p className="small muted">
          {SY.goodOnlyAnomaly}{' '}
          <Link to="/" state={{ createTask: 'anomaly' }}>
            {SY.goodOnlyAnomalyLink}
          </Link>{' '}
          {SY.anomalyChecked}
        </p>
      )}
      {hasTask && missing && <p className="small muted">{missing}</p>}
    </>
  );
}
