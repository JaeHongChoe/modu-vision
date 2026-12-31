import type { ModelListItem, Project } from '../../api';
import { useRoutingForecast } from '../../api/routingForecast';
import { ModelStanding } from '../../components/ModelStanding';
import { operatingStopped } from '../operation/FilesChangedNotice';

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
  const forecast = useRoutingForecast(project.id, modelId);
  return (
    <ModelStanding
      item={item}
      forecast={forecast.data}
      project={project}
      operating
      stopped={operatingStopped(project)}
    />
  );
}
