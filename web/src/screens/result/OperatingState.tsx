import type { ModelListItem, Project } from '../../api';
import { ModelStanding } from '../../components/ModelStanding';

/** 결과 화면 제목 옆의 운영 모델 표시. 바로 아래의 첫 카드와 같은 답을 읽으므로 보류나 금지 옆에서 초록이 되지 않는다. */
export function OperatingState({
  project,
  modelId,
  item,
}: {
  project: Project;
  modelId: string | null;
  item?: ModelListItem | undefined;
}) {
  return <ModelStanding project={project} modelId={modelId} item={item} operating />;
}
