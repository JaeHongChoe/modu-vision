import type { Project } from '../api';
import type { ModelUse, RoutingForecast } from '../api/generated';
import type { ModelListItem } from '../api/training';
import { result, training as M } from '../messages';
import { operation as O } from '../messages.operation';
import { record as R } from '../messages.record';
import { region } from '../messages.region';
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

type Operating = Pick<Project, 'activeModelId' | 'modelFilesChangedAt'>;
/** 지정한 뒤에 파일이 바뀐 운영 모델은 다시 지정할 때까지 아무 사진도 판정하지 않는다. */
export const operatingStopped = (project: Operating): boolean =>
  Boolean(project.activeModelId && project.modelFilesChangedAt);

export interface ShownStanding {
  standing: Standing;
  word: string;
  title?: string | undefined;
  /** 판단할 것이 없는 모델: 색도 상자도 두지 않는다 */
  plain?: boolean;
  /** 지금의 보류를 아직 모른다: 걸리는 것이 없다고 하지 않으므로 색을 두지 않는다 */
  unsure?: boolean;
}

/** 판정을 멈춘 운영 모델. 이 사실만 아는 화면(오늘, 운영 현황)도 이것을 그린다. */
export const STOPPED: ShownStanding = { standing: 'forbidden', word: O.filesChanged.pill };

/** 비운영 검사만 되는 모델의 낱말. 첫 카드가 목록에 없는 모델을 그릴 때에도 이것을 쓴다. */
export const LIMITED_WORD = M.state.refused;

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

/**
 * 상태가 기대는 모든 것. 빠뜨려도 되는 부분이 없다: 모르는 것은 모른다고 적는다 (V44).
 * 화면은 이것을 만들지 않는다. components/ModelStanding의 useStandingInput 한 곳이 만든다.
 */
export interface StandingInput {
  /** 모델 목록의 한 줄. 목록에서 찾지 못했으면 null */
  model: ModelListItem | Item | null;
  /** 프로젝트가 아직 정하지 않은 것 */
  needs: { goodLabel: boolean };
  /**
   * 지금의 보류와 판단. 목록의 판단보다 새롭다. loading과 failed는 물었지만 모르는 것이고, unasked는 이 화면이 묻지 않는
   * 모델(운영 모델도 결과 화면의 모델도 아닌 것)이다.
   */
  holds: RoutingForecast | 'loading' | 'failed' | 'unasked';
  /** 이 자리가 지금의 상태를 묻는가. 묻지 않으면 보류가 없다는 말도 하지 않고, 저장한 평가의 판단이라고 적는다 (V46) */
  asked: boolean;
  operating: boolean;
  /** 지정한 뒤 파일이 바뀌었거나 읽을 수 없어 판정을 멈춘 운영 모델 */
  stopped: boolean;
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

const heldNow = (
  needs: StandingInput['needs'],
  forecast: RoutingForecast | null,
): Reason | null => {
  if (forecast?.evaluationOrientation)
    return { text: R.reevaluateFirst(forecast.evaluationOrientation) };
  const label = needs.goodLabel || LABEL_HOLDS.some((reason) => reason === forecast?.holdReason);
  return label || forecast?.regionHold || forecast?.regionMismatch
    ? { text: D.badge.caution }
    : null;
};

/**
 * 한 모델의 상태를 한마디로. 목록, 비교표, 개별 결과와 일반 결과의 제목, 모델 안내가 모두 이 답을 components/ModelStanding으로
 * 그린다. 어느 자리도 한 값만 보고 낱말이나 색을 고르지 않는다 (V28, V30).
 */
export function modelStanding(input: StandingInput): ShownStanding {
  const { needs, holds, asked, operating, stopped } = input;
  const item = (input.model ?? undefined) as Item | undefined;
  const forecast = typeof holds === 'string' ? null : holds;
  const unsure =
    holds === 'loading'
      ? { unsure: true, title: region.status.loading }
      : holds === 'failed'
        ? { unsure: true, title: region.status.failed }
        : {};
  // 사진 형식 때문에 판단할 것이 없는 모델은 그 사실만 말한다.
  if (item?.inputFormatBlocked)
    return { standing: 'held', word: result.inputHold.tag, title: result.inputHold.reason };
  if (operating && stopped) return STOPPED;
  const use: ModelUse | null | undefined = forecast?.modelUse ?? item?.modelUse;
  const { standing, reason } = standingOf<Reason>({
    forbidden:
      (use?.code === 'not_usable' && { text: use.name, title: use.sentence, replace: true }) ||
      refused(item) ||
      (item?.filesUnreadable && { text: M.state.unreadable }),
    held:
      heldNow(needs, forecast) ||
      (item?.evaluationRequired && { text: R.reevaluateFirst(item.evaluationRequired) }),
    limited: pretrainingBlocks(item) && {
      text: LIMITED_WORD,
      title: `${D.trialOnly}.`,
      replace: true,
    },
    warned:
      (use && use.code !== 'usable' && { text: use.name, title: use.sentence }) ||
      (item?.learningCheckFailed && { text: M.state.unchecked, title: R.learningCheckFailed }),
  });
  if (operating) {
    // 주의는 운영을 바꾸지 않는다: 이름 옆과 결과 화면이 말한다.
    if (!reason || standing === 'warned') return { standing: 'clear', word: O.current, ...unsure };
    return {
      standing,
      word: reason.replace ? O.currentReplace : `${O.current} · ${reason.text}`,
      title: reason.title,
    };
  }
  // 지금의 보류를 아직 모르면 저장한 평가의 합격도 주의도 지금의 말이 아니다. 이미 아는 금지와 보류와 제한은 그대로 말한다.
  if ('title' in unsure && (standing === 'warned' || standing === 'clear'))
    return { standing: 'warned', word: D.checkingBadge, title: unsure.title };
  // 지금의 상태를 묻지 않은 후보에게 저장한 평가의 이름은 지금의 말이 아니다: 그 평가라고 적고 초록을 두지 않는다.
  if (!asked && use && (reason ? reason.text === use.name && standing === 'warned' : true))
    return {
      standing,
      word: M.state.stored(use.name),
      title: use.sentence,
      ...(reason ? {} : { unsure: true }),
    };
  if (reason) return { standing, word: reason.text, title: reason.title };
  if (use) return { standing, word: use.name, title: use.sentence };
  // 서버가 사용 판단을 내지 않은 것과 평가한 기록이 없는 것은 다르다.
  const measured = !!item?.metrics && !!listedFigures(item as ModelListItem);
  return { standing, word: measured ? M.state.unjudged : M.state.none, plain: true };
}
