/** 학습 시작 전 점검이 알리는 네 가지: 중복 사진의 이름표 충돌, 운영에 지정할 수 없는 시작, 큰 사진의 소요 시간, 첫 학습 전의 시험 불량 수. 합니다체. */
import type { EvaluationSample } from './api/generated';
import { num } from './domain/num';

const percent = (share: number) => `${num(Math.round(share * 1000) / 10)}%`;
/** 바뀌는 수 하나. 조사는 앞말에 붙인다 */
const change = (what: string, from: number, to: number) => `${what} ${num(from)}장 → ${num(to)}장`;
const minutes = (seconds: number) => `${num(Math.max(1, Math.round(seconds / 60)))}분`;

export const startChecks = {
  counting: '평가에 쓸 사진을 다시 세고 있습니다.',
  /** `brief`: 편집기 아래 막대에는 장수만 적는다. 문장이 길면 낮은 창에서 다음 단추를 밀어낸다. 나머지는 학습 화면이 말한다. */
  evaluation: ({ defects, good, minimum, split, passMinimum }: EvaluationSample, brief = false) => {
    const missing = [defects < minimum && '불량', good < minimum && '양품']
      .filter(Boolean)
      .join('과 ');
    const counts = `평가에 쓸 불량 사진 ${num(defects)}장 (판단하려면 ${minimum}장 이상) · 양품 사진 ${num(good)}장 · ${split === 'test' ? '시험' : '검증'} 사진 기준`;
    if (brief) return `${counts}.`;
    return (
      counts +
      (missing
        ? `. 학습을 막는 조건은 아닙니다. 모델을 판단하려면 ${missing} 사진을 추가하십시오.`
        : '.') +
      (passMinimum
        ? ` 자동 합격 근거에는 평가용 불량 사진이 ${num(passMinimum)}장 이상 필요합니다.`
        : '')
    );
  },
  /** 학습 화면의 ‘부족한 것’ 줄: 사진 화면이 주황으로 알리는 때와 같은 조건, 같은 수로 말한다. */
  evaluationShort: ({ defects, good, minimum }: EvaluationSample, defectsSaid = false) => {
    const short = [
      good < minimum && `양품 ${num(good)}장`,
      defects < minimum && !defectsSaid && `불량 ${num(defects)}장`,
    ].filter(Boolean);
    return short.length > 0 && `평가에 쓸 ${short.join(', ')}(판단하려면 ${num(minimum)}장 이상)`;
  },
  duplicates: {
    title: '같은 사진이 서로 다른 이름표로 들어 있습니다',
    body: (count: number) =>
      `같은 사진 ${num(count)}건이 서로 다른 이름표를 갖고 있어 학습을 시작할 수 없습니다. 어느 이름표가 맞는지 정하지 않으면 불량이 양품으로 학습될 수 있습니다.`,
    item: (photos: string[], labels: string[]) => `${photos.join(', ')} → ${labels.join(' / ')}`,
    more: (n: number) => `그 밖에 ${num(n)}건이 더 있습니다.`,
    link: '중복 사진 화면에서 정리',
  },
  blocker: {
    reason: '까닭과 해결 방법 보기',
    title: '이 학습은 운영에 지정할 수 없는 모델이 됩니다',
    confirm: '운영에 지정할 수 없는 모델임을 알고 학습을 시작합니다.',
  },
  /** 첫 학습 전에 알리는 시험 불량 수. 수치만 말하고 권하지 않는다. */
  heldOut: {
    title: '시험 사진이 되는 불량 수',
    now: (test: number, minimum: number) =>
      `지금 비율에서는 불량 사진 ${num(test)}장이 시험 사진이 됩니다. 자동 합격에는 시험 불량 사진 ${num(minimum)}장이 필요합니다. 시험 비율은 첫 학습 뒤에는 바꿀 수 없습니다.`,
    enough: ([train = 0, validation = 0, test = 0]: number[], defects: number) =>
      `학습 ${percent(train)} · 검증 ${percent(validation)} · 시험 ${percent(test)}로 나누면 불량 사진 ${num(defects)}장이 시험 사진이 됩니다.`,
    price: (from: number, to: number) =>
      `이 비율에서는 학습에 쓰는 불량 사진이 줄어듭니다. ${change('학습 불량 사진', from, to)}`,
    /** 이상 영역은 불량으로 학습하지 않는다. 줄어드는 것은 양품 학습 사진과 판정 기준을 정하는 검증 불량이다 */
    anomalyPrice: (good: [number, number], validation: [number, number]) =>
      `이 비율에서는 다른 쪽 사진 수가 달라집니다. ${change('학습 양품 사진', ...good)}, ${change('판정 기준을 정하는 검증 불량 사진', ...validation)}`,
    tooFew: (defects: number, minimum: number) =>
      `불량 사진이 모두 ${num(defects)}장이어서 어느 비율에서도 시험 불량 사진이 ${num(minimum)}장이 되지 않습니다.`,
    needAtDefault: (need: number, minimum: number, defects: number) =>
      `사진 30장부터 적용되는 기본 비율로 시험 불량 사진 ${num(minimum)}장을 확보하려면 불량 사진이 모두 ${num(need)}장 필요합니다. 지금은 ${num(defects)}장입니다.`,
    /** 지금 비율을 그대로 두고 불량 사진을 더 모으는 길 */
    need: (need: number, minimum: number, defects: number) =>
      `지금 비율로는 불량 사진이 모두 ${num(need)}장 있어야 시험 불량 사진 ${num(minimum)}장이 됩니다. 지금은 ${num(defects)}장입니다.`,
    /** 학습 몫보다 시험 몫이 커지는 비율은 안내하지 않는다 */
    noShare: (defects: number, minimum: number, validation: number) =>
      `불량 사진 ${num(defects)}장으로는 검증 비율 ${percent(validation)}를 유지하고 학습 비율을 시험 비율 이상으로 두면서 시험 불량 사진 ${num(minimum)}장을 채울 수 없습니다.`,
    checkTyped:
      '‘시작 전 점검’을 누르면 입력한 비율에서 시험 사진이 되는 불량 수를 확인할 수 있습니다. 비율은 첫 학습 뒤에는 바꿀 수 없습니다.',
    general: '시험 비율을 높일수록 학습에 쓰는 사진이 줄어듭니다.',
  },
  large: {
    title: '사진이 커서 학습과 검사가 오래 걸립니다',
    figures: {
      tiles: '사진 한 장의 조각 수',
      tilesValue: (n: number) => `${num(n)}개`,
      size: '중앙값 크기',
      sizeValue: (w: number, h: number) => `${num(w)}×${num(h)}`,
      training: '학습 예상 시간',
      range: (low: number, high: number) => `${minutes(low)} ~ ${minutes(high)}`,
      inspection: '검사 시간 (사진 한 장)',
      seconds: (low: number, high: number) =>
        `${num(Math.round(low))}초 ~ ${num(Math.round(high))}초`,
    },
    basis:
      '비슷한 조건에서 잰 시간으로 만든 대략의 범위입니다. 서버가 다른 작업과 나누어 쓰이면 더 길어집니다. 이상 탐지 학습은 시작된 뒤에도 남은 시간을 추정하지 않고 지난 시간만 보여 줍니다.',
  },
};
