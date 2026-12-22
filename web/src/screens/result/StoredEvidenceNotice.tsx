import { useRoutingForecast } from '../../api/routingForecast';

/**
 * 저장 평가를 자동 합격의 근거로 쓸 수 없는 결과의 안내 한 문장: 검증 사진으로 측정했거나 이름표를 고친 뒤 다시 평가한 결과.
 * 문장은 서버가 정한다 (designation.certification). 운영 현황·지정 확인 창·보고서와 같은 문장이다.
 */
export function StoredEvidenceNotice({
  projectId,
  modelId,
}: {
  projectId: string;
  modelId: string | null;
}) {
  const answer = useRoutingForecast(projectId, modelId).data?.stored?.certification;
  if (!answer?.notice || (answer.reason !== 'validation_only' && answer.reason !== 'reevaluated'))
    return null;
  return (
    <p className="warn" role="status" data-testid="stored-evidence-notice">
      {answer.notice}
    </p>
  );
}
