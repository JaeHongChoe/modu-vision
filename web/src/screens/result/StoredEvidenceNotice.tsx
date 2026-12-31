import { useRoutingForecast } from '../../api/routingForecast';
import { useRelease } from '../../api/release';
import type { Project } from '../../api/types';
import { LeftOutPhotos } from '../../components/LeftOutPhotos';
import { neverOpens } from '../../domain/nextStep';

/**
 * 저장 평가를 자동 합격의 근거로 쓸 수 없는 까닭: 검증 사진으로 측정했거나, 시험 불량이 모자라거나, 다른 판정 기준에서 측정했거나,
 * 이름표를 고친 뒤 다시 평가한 결과. 현재 판정 기준에서 다시 계산한 결과와 독립으로 세지 않은 시험 사진도 적는다.
 * 문장은 서버가 정한다 (designation.certification). 운영 현황·지정 확인 창·보고서와 같은 문장이다.
 */
const SHOWN = ['validation_only', 'too_few', 'other_criterion', 'reevaluated'];

export function StoredEvidenceNotice({ project }: { project: Project }) {
  const { automaticPass } = useRelease();
  const modelId = project.activeModelId ?? project.latestModelId;
  const { data: forecast } = useRoutingForecast(project.id, modelId);
  const answer = forecast?.stored?.certification;
  const reason = answer?.reason;
  // 자동 합격을 열지 않는 버전에서는 바로 위 자동 합격 카드가 보류의 까닭을 말한다. 더 모을 사진 수는 할 일이 아니다.
  const irrelevant =
    (!automaticPass || neverOpens(forecast?.holdReason)) &&
    (reason === 'too_few' || reason === 'validation_only');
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
          {answer.basis}{' '}
          <LeftOutPhotos
            projectId={project.id}
            modelId={modelId}
            count={forecast?.stored?.leftOut}
          />
        </p>
      )}
    </>
  );
}
