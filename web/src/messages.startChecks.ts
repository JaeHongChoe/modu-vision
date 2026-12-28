/** 학습 시작 전 점검이 알리는 세 가지: 중복 사진의 이름표 충돌, 운영에 지정할 수 없는 시작, 큰 사진의 소요 시간. 합니다체. */
import type { EvaluationSample } from './api/generated';
import { num } from './domain/num';

const minutes = (seconds: number) => `${num(Math.max(1, Math.round(seconds / 60)))}분`;

export const startChecks = {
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
