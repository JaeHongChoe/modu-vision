import type { Project } from '../api';
import type { ModelUse, RoutingForecast } from '../api/generated';
import type { ModelListItem } from '../api/training';
import { result, training as M } from '../messages';
import { operation as O } from '../messages.operation';
import { record as R } from '../messages.record';
import { result2 } from '../messages.result2';
import { pretrainingBlocks } from './denseReading';
import { standingOf, type Standing } from './standing';
import { listedFigures } from './training';

const D = result2.decision;

/** 색은 순서(domain/standing)에서만 나온다. 합격의 초록은 걸리는 것이 하나도 없을 때뿐이다. */
export const TONE = {
  forbidden: 'bad',
  held: 'warn',
  limited: 'warn',
  warned: 'warn',
  clear: 'ok',
} as const satisfies Record<Standing, 'ok' | 'warn' | 'bad'>;

export interface ShownStanding {
  standing: Standing;
  word: string;
  title?: string | undefined;
  /** 판단할 것이 없는 모델: 색도 상자도 두지 않는다 */
  plain?: boolean;
}

/** 이름표가 정해지지 않았거나 바뀌어 저장한 평가를 쓸 수 없는 까닭 */
export const LABEL_HOLDS = [
  'normal_label_required',
  'normal_label_changed',
  'label_added_after_training',
] as const;

type Item = Partial<
  Pick<
    ModelListItem,
    | 'modelUse'
    | 'inspectionRefusal'
    | 'evaluationRequired'
    | 'learningCheckFailed'
    | 'inputFormatBlocked'
    | 'filesUnreadable'
    | 'pretrainedWeights'
    | 'metrics'
  >
>;

export interface ModelFacts {
  /** 모델 목록의 한 줄 */
  item?: ModelListItem | Item | undefined;
  /** 지금의 답. 목록의 판단보다 새롭다 */
  forecast?: RoutingForecast | null | undefined;
  project?: Pick<Project, 'normalLabelRequired'> | undefined;
  operating?: boolean | undefined;
  /** 지정한 뒤 파일이 바뀌어 판정을 멈춘 운영 모델 */
  stopped?: boolean | undefined;
}

interface Reason {
  text: string;
  title?: string;
  /** 운영 중인 모델이면 이 까닭 대신 할 일을 말한다 */
  replace?: boolean;
}

const refused = (item: Item | undefined): Reason | null => {
  const refusal = item?.inspectionRefusal;
  return refusal
    ? {
        // 읽지 못한 평가는 모델이 약하다는 뜻이 아니다.
        text: refusal.reason === 'evaluation_unreadable' ? M.state.refused : D.badge.improve,
        title: refusal.message,
        replace: true,
      }
    : null;
};

const heldNow = ({ project, forecast }: ModelFacts): Reason | null => {
  if (forecast?.evaluationOrientation)
    return { text: R.reevaluateFirst(forecast.evaluationOrientation) };
  const label =
    !!project?.normalLabelRequired || LABEL_HOLDS.some((reason) => reason === forecast?.holdReason);
  return label || forecast?.regionHold || forecast?.regionMismatch
    ? { text: D.badge.caution }
    : null;
};

/**
 * 한 모델의 상태를 한마디로. 목록, 비교표, 개별 결과와 일반 결과의 제목, 모델 안내가 모두 이 답을 components/ModelStanding으로
 * 그린다. 어느 자리도 한 값만 보고 낱말이나 색을 고르지 않는다 (V28, V30).
 */
export function modelStanding(facts: ModelFacts): ShownStanding {
  const { forecast, operating, stopped } = facts;
  const item = facts.item as Item | undefined;
  // 사진 형식 때문에 판단할 것이 없는 모델은 그 사실만 말한다.
  if (item?.inputFormatBlocked)
    return { standing: 'held', word: result.inputHold.tag, title: result.inputHold.reason };
  if (operating && stopped) return { standing: 'forbidden', word: O.filesChanged.pill };
  const use: ModelUse | null | undefined = forecast?.modelUse ?? item?.modelUse;
  const { standing, reason } = standingOf<Reason>({
    forbidden:
      (use?.code === 'not_usable' && { text: use.name, title: use.sentence, replace: true }) ||
      refused(item) ||
      (item?.filesUnreadable && { text: M.state.unreadable }),
    held:
      heldNow(facts) ||
      (item?.evaluationRequired && { text: R.reevaluateFirst(item.evaluationRequired) }),
    limited: pretrainingBlocks(item) && {
      text: M.state.refused,
      title: `${D.trialOnly}.`,
      replace: true,
    },
    warned: item?.learningCheckFailed
      ? { text: M.state.unchecked, title: R.learningCheckFailed }
      : use && use.code !== 'usable' && { text: use.name, title: use.sentence },
  });
  if (operating) {
    // 주의는 운영을 바꾸지 않는다: 이름 옆과 결과 화면이 말한다.
    if (!reason || standing === 'warned') return { standing: 'clear', word: O.current };
    return {
      standing,
      word: reason.replace ? O.currentReplace : `${O.current} · ${reason.text}`,
      title: reason.title,
    };
  }
  if (reason) return { standing, word: reason.text, title: reason.title };
  if (use) return { standing, word: use.name, title: use.sentence };
  // 서버가 사용 판단을 내지 않은 것과 평가한 기록이 없는 것은 다르다.
  const measured = !!item?.metrics && !!listedFigures(item as ModelListItem);
  return { standing, word: measured ? M.state.unjudged : M.state.none, plain: true };
}
