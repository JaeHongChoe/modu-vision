/**
 * 결과 화면 첫 카드의 말. 수와 문장은 서버의 ModelUse에서 오며 여기서 새로 세지 않는다.
 * 큰 글자는 놓친 불량 하나이고, 서버 문장에서 같은 수를 되풀이하는 부분만 뺀다.
 */
import type { Project } from '../api';
import type { ModelUse, RoutingForecast } from '../api/generated';
import { result2 } from '../messages.result2';

const D = result2.decision;

export interface UseStatement {
  headline: string;
  /** 큰 글자가 말하지 않은 나머지 */
  rest: string;
}

const KNOWN: readonly string[] = ['usable', 'misses', 'too_few', 'not_usable'];

export function statementOf(use: ModelUse): UseStatement {
  const { defects, missed, sentence, noPassLine } = use;
  // 화면이 모르는 판단은 서버의 문장만 옮긴다. 합격으로도, 놓친 수로도 읽지 않는다.
  if (!KNOWN.includes(use.code)) return { headline: sentence, rest: '' };
  const without = (...parts: string[]) =>
    parts
      .reduce((text, part) => text.replace(part, ''), sentence)
      .replace(/\s+/g, ' ')
      .trim();
  if (use.code === 'too_few') {
    const few = use.name === '사진 부족';
    return { headline: few ? D.tooFew : D.unknown, rest: without('판단할 수 없습니다.') };
  }
  if (use.code === 'not_usable' && !missed)
    return { headline: `${D.verdict.improve}.`, rest: without(`${D.verdict.improve}.`) };
  const headline = D.missed(defects, missed ?? 0, '장', noPassLine);
  const rest = without(
    headline,
    D.missed(null, missed ?? 0, '장', noPassLine),
    '현재 기준으로 평가에서 놓친 불량이 없습니다.',
    '평가에서 불량을 양품으로 본 사진이 없습니다.',
  );
  // 승인된 사전 학습 파일이 없는 모델에는 서버가 그 까닭만 적는다. 큰 글자가 놓친 수이면 금지는 여기서 말한다 (R777).
  const forbids = use.code === 'not_usable' && !rest.includes(D.verdict.improve);
  return { headline, rest: forbids ? `${D.verdict.improve}. ${rest}`.trim() : rest };
}

/**
 * 카드의 채운 단추: 서버가 행동 문장과 함께 고른 걸음을 그대로 따른다. 걸음이 없는 이전 답만 판단으로 고른다.
 * 화면이 모르는 걸음이나 판단에는 채운 단추를 두지 않는다(none).
 */
export type UseStep =
  | { kind: 'photos'; label: string }
  | {
      kind:
        | 'settings'
        | 'advanced'
        | 'install'
        | 'misses'
        | 'inspect'
        | 'records'
        | 'evaluate'
        | 'none';
    };

const STEPS: readonly string[] = [
  'settings',
  'advanced',
  'install',
  'misses',
  'inspect',
  'records',
  'evaluate',
];

/** 서버의 판단이 검사 영역을 바꾼 뒤에 다시 한 바로 그 평가를 말하는가: 두 답의 수가 같다. */
function saysAgain(forecast: RoutingForecast | null | undefined): forecast is RoutingForecast {
  const use = forecast?.modelUse;
  const again = forecast?.regionEvaluation;
  return (
    !!use &&
    again?.missed != null &&
    forecast?.regionMismatch !== 'held' &&
    use.missed === again.missed &&
    use.defects === again.defectPhotos
  );
}

/**
 * 지금의 검사 영역과 이름표로 다시 평가해 불량을 놓쳤고, 서버의 판단이 바로 그 평가를 말하는가.
 * 이때의 보류는 판단과 같은 사실이다. `이 모델로 검사하지 마십시오`를 보류 때문에 감추지 않는다.
 */
export function judgedAgain(forecast: RoutingForecast | null | undefined): boolean {
  return (
    saysAgain(forecast) &&
    forecast.regionHold === 'inspection_region_missed' &&
    !forecast.regionMismatch &&
    !!forecast.regionEvaluation?.missed
  );
}

/**
 * 검사 영역의 다른 안내(가린 곳, 바뀐 영역 등)가 있어도 남는 금지: 다시 한 평가가 이 모델로 검사하지 말라고 한다.
 * 경고는 금지를 대신하지 않는다. 카드는 금지와 다시 학습하라는 말 옆에 영역의 안내를 함께 둔다 (V1).
 */
export function forbidsAgain(forecast: RoutingForecast | null | undefined): boolean {
  return (
    saysAgain(forecast) &&
    !!(forecast.regionHold || forecast.regionMismatch) &&
    forecast.modelUse?.code === 'not_usable'
  );
}

/**
 * 지금 따를 수 있는 서버의 판단. 판정을 멈췄거나 검사 영역이 달라졌으면 저장한 평가의 권고를 쓰지 않는다.
 */
export function adviceOf(
  project: Pick<Project, 'modelFilesChangedAt'>,
  forecast: RoutingForecast | null | undefined,
): ModelUse | null {
  if (project.modelFilesChangedAt) return null;
  if (
    (forecast?.regionMismatch || forecast?.regionHold) &&
    !judgedAgain(forecast) &&
    !forbidsAgain(forecast)
  )
    return null;
  return forecast?.modelUse ?? null;
}

/**
 * 저장한 평가가 지금의 검사와 달라 카드가 `다시 평가 필요`라고 하고, 지금 다시 평가할 수 있다.
 * 이때 채운 단추는 안내의 `현재 기준으로 다시 평가` 하나이고 카드의 검사 단추는 채우지 않는다.
 */
export function asksReevaluation(
  project: Pick<Project, 'modelFilesChangedAt' | 'classificationMode'>,
  forecast: RoutingForecast | null | undefined,
): boolean {
  const facts = forecast?.evaluationOrientation;
  return (
    !!facts?.canReevaluate &&
    !facts.checking &&
    !facts.reevaluatedAt &&
    !forecast?.regionEvaluation &&
    !project.modelFilesChangedAt &&
    project.classificationMode !== 'sorting' &&
    adviceOf(project, forecast) === null
  );
}

/**
 * 서버의 판단이 없는 카드가 평가를 다시 하라거나 기다리라고 할 때의 걸음. 카드가 그런 말을 하지 않으면 null이다.
 * 다시 평가할 수 있으면 안내의 단추가 채워지고(none), 시험 사진이 없어 다시 평가할 수 없으면 문장대로 다시 학습한다.
 */
export function outdatedStep(
  project: Pick<Project, 'modelFilesChangedAt' | 'classificationMode'>,
  forecast: RoutingForecast | null | undefined,
): UseStep | null {
  const facts = forecast?.evaluationOrientation;
  if (!facts || forecast?.regionEvaluation || project.classificationMode === 'sorting') return null;
  if (facts.checking || asksReevaluation(project, forecast)) return { kind: 'none' };
  if (facts.reevaluatedAt) return { kind: 'records' };
  return facts.canReevaluate ? null : { kind: 'advanced' };
}

export function stepOf(use: ModelUse): UseStep {
  const { step, short = [], shortLabel, code } = use;
  if (step === 'photos')
    return {
      kind: 'photos',
      label: shortLabel
        ? D.addLabel(shortLabel)
        : short.length === 1
          ? D.addClass[short[0]!]
          : D.addPhotos,
    };
  if (step) return { kind: STEPS.includes(step) ? step : 'none' };
  if (!KNOWN.includes(code)) return { kind: 'none' };
  if (code === 'not_usable' || use.wrongClasses.length) return { kind: 'advanced' };
  return { kind: code === 'misses' ? 'misses' : 'inspect' };
}
