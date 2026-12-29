/**
 * 학습 화면과 처리 시간 표시의 문장: 대기 중인 학습, 실제로 쓰는 장치, 이 서버에서 측정한 처리 시간.
 * 수와 시간은 모두 서버가 준 값이다. 없는 값은 어림하지 않고 말하지 않는다.
 */
import type { TrainingsAhead } from './api/trainingWait';
import type { ModelTiming } from './api/trainingInsight';
import { durationText } from './messages.record';
import { timing } from './messages.timing';

const ko = (n: number) => n.toLocaleString('ko-KR');

export const sfTrain = {
  /** 장치를 기다리는 동안: 이 서버 전체에서 앞선 학습의 수. 다른 프로젝트의 이름은 서버가 주지 않는다. */
  waiting: ({ count, seconds }: TrainingsAhead) =>
    count === null
      ? '이 학습은 대기 중입니다. 장치가 배정되면 시작합니다.'
      : count === 0
        ? '이 학습은 대기 중입니다. 이 서버에 앞선 학습은 없으며, 장치가 배정되면 시작합니다.'
        : `이 학습은 이 서버의 앞선 학습 ${ko(count)}건 다음 순서로 대기 중입니다. 차례가 되면 시작합니다.` +
          (seconds === null
            ? ''
            : ` 앞선 학습이 끝나기까지 약 ${durationText(seconds)} 걸릴 것으로 예상합니다(이 서버에서 같은 조건으로 끝난 학습 기준).`),
  /** 실행 중인 학습이 쓰는 장치를 서버가 아직 말하지 못할 때 */
  deviceUnknown: '이 학습이 사용하는 장치를 확인하고 있습니다.',
  /** 처리 시간 숫자 옆: 잰 범위에 들어가지 않는 일. 배수는 말하지 않는다. */
  leftOut:
    '사진 접수, 사본 저장, 기록 저장 시간은 포함하지 않습니다. 실제 검사에서는 이보다 오래 걸립니다.',
  /** 학습 설정의 모델 목록: 이 서버가 같은 종류의 모델에서 잰 값 */
  measured: (medianMs: number, size: string | null) =>
    `이 서버에서 측정한 판정 시간 ${timing.ms(medianMs)}/장${size ? ` · 크기 ${size}` : ''}`,
  measuredBasis: (t: ModelTiming) =>
    [
      timing.deviceShort(t.device),
      timing.photo(t),
      ...(t.inputSize?.length ? [`입력 ${timing.inputValue(t.inputSize)}픽셀`] : []),
      `${ko(t.photos)}장의 중앙값`,
    ].join(' · '),
  /** 모델 목록 아래에 한 번. 숫자와 떨어져 있으므로 어떤 시간인지 함께 말한다. */
  measuredLeftOut:
    '이 서버에서 측정한 판정 시간에는 사진 접수, 사본 저장, 기록 저장 시간이 들어 있지 않습니다. 실제 검사에서는 이보다 오래 걸립니다.',
} as const;
