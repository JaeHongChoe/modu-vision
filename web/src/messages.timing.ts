/**
 * 모델의 한 장 처리 시간. 늘 잰 장치와 사진 크기를 함께 말한다. 어림한 값은 보이지 않는다.
 * 어조는 합니다체. 서버 계약: backend/api/v2/model_timing.py
 */
import type { InspectionTime } from './api/generated';
import type { ModelTiming, PhotoSize, TimingDevice } from './api/trainingInsight';

const ko = (n: number) => n.toLocaleString('ko-KR');
const ms = (v: number) =>
  `${v.toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} ms`;
const size = (s: PhotoSize) => `${ko(s.width)}×${ko(s.height)}`;

const seconds = (value: number) =>
  value < 0.001
    ? '0.001초 미만'
    : `${value.toLocaleString('ko-KR', { maximumFractionDigits: 3 })}초`;

export const timing = {
  recent: '최근 검사',
  inspection: (run: InspectionTime) =>
    `${run.trial ? '비운영 검사' : '운영 검사'} · 사진 ${ko(run.photos)}장 · 접수부터 완료까지 ${seconds(run.seconds)} · 한 장 평균 ${seconds(run.secondsPerPhoto)}`,
  title: '한 장 처리 시간',
  column: '한 장 처리',
  ms,
  /** 장치 이름: GPU는 장치 이름, CPU는 처리기 이름과 스레드 수 */
  device: (d: TimingDevice) => {
    const kind = d.kind === 'gpu' ? 'GPU' : 'CPU';
    const name = d.name ? ` ${d.name}` : '';
    const threads = d.kind === 'cpu' && d.threads ? ` (${ko(d.threads)}스레드)` : '';
    return `${kind}${name}${threads}`;
  },
  photo: (
    t: Pick<ModelTiming, 'photoSize' | 'photoSizesVary' | 'smallestPhoto' | 'largestPhoto'>,
  ) =>
    t.photoSizesVary
      ? `사진 ${size(t.smallestPhoto)}~${size(t.largestPhoto)} (가운데 ${size(t.photoSize)})`
      : `사진 ${size(t.photoSize)}`,
  /** 목록 한 칸의 짧은 장치 이름: CPU는 스레드 수, GPU는 장치 이름 (전체 이름은 기록 칸과 풍선 도움말) */
  deviceShort: (d: TimingDevice) =>
    d.kind === 'gpu'
      ? `GPU${d.name ? ` ${d.name.replace(/^NVIDIA /, '')}` : ''}`
      : `CPU${d.threads ? ` ${ko(d.threads)}스레드` : ''}`,
  /** 목록 한 칸에 들어가는 조건 한 줄 */
  condition: (t: ModelTiming) => `${timing.deviceShort(t.device)} · ${timing.photo(t)}`,
  median: '중앙값',
  p95: '95% 지점',
  p95Hint:
    '처리 시간을 짧은 순서로 놓았을 때 95% 지점에 가장 가까운 값입니다. 사진이 적으면 한두 장의 영향이 큽니다.',
  sample: (t: ModelTiming) =>
    `${t.source === 'comparison' ? '비교할 때' : '별도 측정'} ${ko(t.photos)}장 중앙값${t.source === 'comparison' && t.warmup > 0 ? ` (준비 판정 ${ko(t.warmup)}장 제외)` : ''}`,
  spread: '가장 빠름 ~ 가장 느림',
  photos: '잰 사진',
  photosValue: (photos: number, warmup: number) =>
    `${ko(photos)}장 (준비 판정 ${ko(warmup)}장 제외)`,
  inputSize: '모델 입력',
  inputValue: (s: number[]) => s.map(ko).join('×'),
  deviceLabel: '장치',
  photoLabel: '사진 크기',
  runtime: '실행 방식',
  serverLoad: '측정 때 서버 부하',
  /** 코어 하나당 평균 실행 대기 작업 수 (부하 평균 ÷ 코어 수) */
  loadValue: (load: number) =>
    `코어당 ${load.toLocaleString('ko-KR', { maximumFractionDigits: 2 })}${load > 1 ? ' (다른 작업이 많아 실제보다 느리게 잰 값일 수 있습니다)' : ''}`,
  measuredAt: '잰 때',
  source: {
    measurement: '모델을 만든 뒤 이 서버에서 잰 값입니다.',
    comparison: '모델 비교 판정 중에 잰 값입니다.',
  } satisfies Record<ModelTiming['source'], string>,
  scope:
    '서버에 미리 읽어 둔 사진을 해석하고 판정을 내리기까지 걸린 시간입니다. 사진 전송과 화면 표시 시간은 넣지 않습니다.',
  otherDevice: '다른 장치나 다른 사진 크기에서는 시간이 다릅니다. 현장 장치에서 다시 재십시오.',
  none: '측정 전',
  measuring: '측정 중',
  measuringNote: '이 서버에서 처리 시간을 재고 있습니다. 끝나면 바로 표시합니다.',
  notSupported: '이 모델은 처리 시간을 잴 수 없습니다.',
  noPhotos: '처리 시간을 잴 사진이 없습니다. 사진을 가져온 뒤 다시 측정하십시오.',
  measure: '처리 시간 측정',
  remeasure: '다시 측정',
  measureHelp:
    '이 버튼으로 측정할 때는 사진을 최대 30장 처리합니다. 준비나 대기 시간이 길면 20초 이상 걸릴 수 있습니다.',
  measureFailed: '처리 시간을 재지 못했습니다.',
  measured: '처리 시간을 다시 쟀습니다.',
  measuredFirst: '처리 시간을 쟀습니다.',
  loadFailed: '처리 시간 기록을 불러오지 못했습니다.',
  packageLead: '이 패키지를 만든 모델을 이 서버에서 잰 값입니다.',
  /** 학습 설정 화면의 모델 목록: 생성한 사진으로 잰 값 */
  catalogue: (msPerPhoto: number, mb: string) => `참고 속도 ${ms(msPerPhoto)}/장 · 크기 ${mb}`,
  /** 학습한 모델의 실제 처리 시간과 구분할 수 있도록 참고 속도 옆에 표시한다. */
  catalogueBasis: (inputSize: number, device: string, photo: [number, number]) =>
    `${device} · 생성 사진 ${ko(photo[0])}×${ko(photo[1])} · 입력 ${ko(inputSize)}픽셀`,
};
