import { useRoutingForecast } from '../../api/routingForecast';
import type { Project } from '../../api/types';
import { neverOpens } from '../../domain/nextStep';

/**
 * 저장 평가를 자동 합격의 근거로 쓸 수 없는 까닭: 검증 사진으로 측정했거나, 시험 불량이 모자라거나, 다른 판정 기준에서 측정했거나,
 * 이름표를 고친 뒤 다시 평가한 결과. 현재 판정 기준에서 다시 계산한 결과면 그 사실도 적는다.
 * 문장은 서버가 정한다 (designation.certification). 운영 현황·지정 확인 창·보고서와 같은 문장이다.
 */
const SHOWN = ['validation_only', 'too_few', 'other_criterion', 'reevaluated'];

export function StoredEvidenceNotice({ project }: { project: Project }) {
  const { data: forecast } = useRoutingForecast(
    project.id,
    project.activeModelId ?? project.latestModelId,
  );
  const answer = forecast?.stored?.certification;
  const reason = answer?.reason;
  const irrelevant =
    neverOpens(forecast?.holdReason) && (reason === 'too_few' || reason === 'validation_only');
  const notice = !irrelevant && reason && SHOWN.includes(reason) ? answer.notice : null;
  return (
    <>
      {notice && (
        <p className="warn" role="status" data-testid="stored-evidence-notice">
          {notice}
        </p>
      )}
      {answer?.basis && (
        <p className="small muted" data-testid="stored-evidence-basis">
          {answer.basis}
        </p>
      )}
    </>
  );
}
