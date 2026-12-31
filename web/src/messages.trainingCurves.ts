/**
 * 학습 곡선: 회차별 학습 손실과 검증 점수, 끝난 학습의 곡선 보관.
 * 어조는 합니다체. 용어는 messages.ts 첫머리의 용어집을 따른다 (학습/검증, 놓친 불량/과검출).
 * 서버 계약: backend/api/v2/training_curves.py
 */
import type { CurveSeries } from './api/trainingInsight';

const ko = (n: number) => n.toLocaleString('ko-KR');

export type ScoreKey =
  'accuracy' | 'f1' | 'precision' | 'recall' | 'map50' | 'map' | 'dice' | 'miou';

export const curves = {
  title: '학습 곡선',
  noneLatest: '학습 곡선 · 최근 학습에는 없음',
  lead: '회차별 학습 손실과 검증을 진행한 회차의 점수를 표시합니다. 끝난 학습의 곡선도 보관합니다.',
  runPick: '볼 학습',
  runOption: (number: string, at: string, kind: string, state: string) =>
    `${number} · ${at} · ${kind} · ${state}`,
  candidatePick: '후보',
  candidate: (n: number, selected: boolean) => `후보 ${n}${selected ? ' (고른 모델)' : ''}`,
  epochAxis: '회차',
  loss: {
    title: '손실',
    unit: '손실 값 (낮을수록 좋음)',
    train: '학습 손실',
    val: '검증 손실',
  },
  score: {
    title: '검증 점수',
    unit: '점수 (%, 높을수록 좋음) · 모델을 고르는 데 쓴 검증 사진',
    read: '검증 점수 읽는 법',
    caution:
      '점수가 높아도 불량을 놓칠 수 있습니다. 결과 확인에서 놓친 불량 수와 해당 사진을 함께 확인하십시오.',
    cautionLabels: '검증 점수와 함께 결과 확인에서 이름표를 잘못 판단한 사진을 확인하십시오.',
    precisionRecall:
      '정밀도는 해당 종류로 판단한 것 중 맞힌 비율이고, 재현율은 실제 그 종류인 것 중 찾아낸 비율입니다.',
    boxOverlap: '박스가 겹친 넓이를 두 박스를 합친 넓이로 나눈 비율로 위치 일치를 판단합니다.',
    detectionF1:
      '박스 겹침 기준을 50%로 두고 정밀도와 재현율의 조화 평균을 구합니다. 검증한 회차마다 전체 종류에서 이 값이 가장 높은 확신도 기준을 씁니다.',
    classF1:
      '이름표마다 정밀도와 재현율의 조화 평균을 구한 뒤 이름표별 점수를 같은 비중으로 평균합니다.',
    meanings: {
      accuracy: '전체 검증 사진 중 이름표를 맞힌 사진의 비율입니다.',
      f1: '정밀도와 재현율의 조화 평균입니다. 둘 중 하나가 낮으면 점수도 낮아집니다.',
      precision: '모델이 해당 종류로 판단한 것 중 실제로 그 종류인 비율입니다.',
      recall: '실제로 해당 종류인 것 중 모델이 찾아낸 비율입니다.',
      map50:
        '박스 겹침 기준을 50%로 두고, 재현율에 따른 정밀도를 요약한 점수(AP)를 종류별로 평균합니다.',
      map: '박스 겹침 기준을 50%에서 95%까지 5%포인트씩 올리며 구한 종류별 평균 정밀도를 다시 평균합니다.',
      dice: '정답과 예측이 겹친 픽셀 수의 두 배를 정답과 예측의 픽셀 수를 더한 값으로 나눕니다. 배경을 빼고 불량 종류별로 평균합니다.',
      miou: '정답과 예측이 겹친 픽셀 수를 두 영역을 합친 픽셀 수로 나눕니다. 배경도 한 종류로 포함해 평균합니다.',
    } satisfies Record<ScoreKey, string>,
    labels: {
      accuracy: '정확도',
      f1: 'F1',
      precision: '정밀도',
      recall: '재현율',
      map50: 'mAP50',
      map: 'mAP50-95',
      dice: 'Dice',
      miou: 'mIoU',
    } satisfies Record<ScoreKey, string>,
  },
  verdicts: {
    title: '검증 사진 판정',
    unit: '사진 수 (장, 낮을수록 좋음)',
    missed: '불량을 양품으로 오분류',
    rejected: '양품을 불량으로 오분류',
    basis: (epoch: number, defects: number, goods: number) =>
      `${ko(epoch)}회차에는 불량 ${ko(defects)}장과 양품 ${ko(goods)}장으로 검증했습니다. 오분류는 판정 기준을 적용하기 전, 확신도가 가장 높은 이름표로 집계합니다.`,
  },
  sparseValidation: (validated: number, recorded: number, last: number) =>
    `학습 ${ko(recorded)}회 중 ${ko(validated)}번 검증했습니다. 마지막 검증은 ${ko(last)}회차입니다. 사진 수에 따라 검증 간격이 달라집니다. 점수가 없는 회차는 비워 두고 검증한 회차끼리 선으로 잇습니다.`,
  kept: '보관한 회차',
  keptNote: (epoch: number) => `검증 결과로 고른 ${ko(epoch)}회차의 모델을 보관했습니다.`,
  progress: (done: number, total: number | null | undefined) =>
    total ? `${ko(total)}회 중 ${ko(done)}회 기록` : `${ko(done)}회 기록`,
  validationOnly:
    '검증 점수는 검증 사진으로만 잽니다. 시험 사진은 학습 중에 쓰지 않으므로 모델 목록의 시험 결과와 다를 수 있습니다.',
  live: '학습 중에는 몇 초마다 새 회차를 더합니다.',
  waiting: '회차별 기록을 기다리는 중입니다. 학습 진행보다 몇 초 늦게 표시될 수 있습니다.',
  partialRecord:
    '설정한 최대 회차보다 기록된 회차가 적습니다. 그래프에는 기록된 범위만 표시합니다.',
  queued: '이 후보는 아직 학습을 시작하지 않았습니다.',
  empty: '기록된 회차가 없습니다.',
  singleFit: '이 학습은 회차를 거듭하지 않고 한 번에 맞추는 방식이어서 회차별 곡선이 없습니다.',
  singleValidation: '저장된 검증 결과 보기',
  noValidation: '이 학습에 저장된 검증 결과가 없습니다.',
  validationBasis:
    '후보를 비교하기 위한 검증 기록입니다. 시험 사진이나 현장 검사 결과와 다를 수 있습니다.',
  notRecorded: '이 학습에는 저장된 회차별 기록이 없습니다.',
  endedEarly: (state: CurveSeries['state']) =>
    state === 'failed'
      ? '학습이 실패하기 전까지의 기록입니다.'
      : state === 'stopped'
        ? '학습이 멈추기 전까지의 기록입니다.'
        : '',
  loadFailed: '학습 곡선을 불러오지 못했습니다.',
  noValue: '기록 없음',
  readout: (epoch: number, parts: string[]) => `${ko(epoch)}회차 · ${parts.join(' · ')}`,
  readoutPart: (label: string, value: string) => `${label} ${value}`,
  tableToggle: '회차별 값을 표로 보기',
  tableCaption: (title: string) => `${title}: 회차별 값`,
  sliderLabel: (title: string) => `${title} 그림. 왼쪽·오른쪽 화살표로 회차를 옮깁니다.`,
  modelTitle: '이 모델의 학습 곡선',
};
