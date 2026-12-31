import type { ModelListItem, Project } from '../api';
import { useRoutingForecast } from '../api/routingForecast';
import {
  modelStanding,
  operatingStopped,
  TONE,
  type ShownStanding,
  type StandingInput,
} from '../domain/modelStanding';
import { Pill } from './Tag';

/** 모델의 상태를 그리는 하나뿐인 표시. 첫 카드도 이것으로 그린다. */
export function StandingPill({ standing, word, title, plain, unsure }: ShownStanding) {
  if (plain) return <span className="small muted">{word}</span>;
  return (
    <Pill {...(!unsure && { tone: TONE[standing] })} {...(title ? { title } : {})}>
      {word}
    </Pill>
  );
}

interface Place {
  project: Project;
  modelId: string | null;
  /** 모델 목록의 그 줄. 목록을 읽지 못했거나 거기 없으면 undefined */
  item: ModelListItem | undefined;
  /** 이 자리가 운영 모델로 보이는 모델인가 */
  operating: boolean;
}

/**
 * 상태의 입력을 만드는 하나뿐인 곳. 제목, 모델 안내, 목록의 줄, 비교표와 카드가 모두 이것을 쓴다 (V44).
 * 지금의 보류는 운영 모델과 결과 화면이 보이는 모델만 묻는다. 후보마다 묻지는 않는다: 그 모델의 결과 화면이 이미 읽은 지금의
 * 답이 있으면 같이 쓰고, 없으면 저장한 평가의 판단이라고 적는다 (V46).
 */
export function useStandingInput({ project, modelId, item, operating }: Place): StandingInput {
  const asked = operating || modelId === (project.activeModelId ?? project.latestModelId ?? null);
  const query = useRoutingForecast(project.id, modelId, asked);
  return {
    model: item ?? null,
    needs: { goodLabel: !!project.normalLabelRequired },
    holds: !asked
      ? (query.data ?? 'unasked')
      : query.isError
        ? 'failed'
        : query.isFetching
          ? 'loading'
          : (query.data ?? 'unasked'),
    asked,
    operating,
    stopped: operating && (operatingStopped(project) || !!item?.filesUnreadable),
  };
}

export function ModelStanding(place: Place) {
  return <StandingPill {...modelStanding(useStandingInput(place))} />;
}
