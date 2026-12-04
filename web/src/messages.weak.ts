/**
 * 검출·영역 분할 결과가 쓸 수 없을 만큼 약할 때의 제목과 다음 할 일. 어조는 합니다체.
 * 0에 가까운 결과 위에 중립·긍정 제목을 두지 않는다 (domain/denseReading.ts).
 */

const ko = (n: number) => n.toLocaleString('ko-KR');
/** 곳을 / 개를 */
const eul = (unit: string) => (unit === '곳' ? '을' : '를');
const pct = (hit: number, total: number) =>
  total > 0 ? `${Math.round((hit / total) * 100)}%` : '–';

export const weak = {
  /** 제목 (결과 화면의 첫 줄) */
  headline: {
    zero: (total: number, unit: string) =>
      `모델이 검증 사진의 결함 ${ko(total)}${unit} 중 하나도 찾지 못했습니다`,
    low: (total: number, found: number, unit: string) =>
      `모델이 검증 사진의 결함 ${ko(total)}${unit} 중 ${ko(found)}${unit}만 찾았습니다`,
    /** 찾은 비율은 괜찮지만 사전 학습 파일을 쓰지 못했다 */
    pretrained: {
      file_missing: '승인된 사전 학습 파일이 서버에 없어 처음부터 학습한 모델입니다',
      hash_mismatch: '서버의 사전 학습 파일이 승인된 파일과 달라 처음부터 학습한 모델입니다',
      disabled: '학습 설정에서 사전 학습을 끄고 처음부터 학습한 모델입니다',
      off: '사전 학습 파일 없이 처음부터 학습한 모델입니다',
    },
  },
  /** 검출은 위치(곳), 영역 분할은 영역(개)으로 센다 */
  unit: { detection: '곳', segmentation: '개' },
  /** 믿을 수 있는 것 / 믿기 어려운 것 */
  reliableTitle: '믿을 수 있는 것',
  unreliableTitle: '믿기 어려운 것',
  none: '없음',
  item: {
    photo: (hit: number, total: number) =>
      `불량 사진 알아보기: 검증 불량 사진 ${ko(total)}장 중 ${ko(hit)}장에서 결함을 하나 이상 찾았습니다 (${pct(hit, total)}).`,
    object: (hit: number, total: number, unit: string) =>
      `결함 하나하나의 위치: 결함 ${ko(total)}${unit} 중 ${ko(hit)}${unit}${eul(unit)} 찾았습니다 (${pct(hit, total)}).`,
    falseMarks: (n: number, unit: string, noisy: boolean) =>
      noisy
        ? `없는 결함 표시: 결함이 없는 곳 ${ko(n)}${unit}${eul(unit)} 결함으로 표시해, 맞게 찾은 것보다 많습니다.`
        : `없는 결함 표시: 결함이 없는 곳 ${ko(n)}${unit}${eul(unit)} 결함으로 표시했습니다.`,
  },
  /** 사전 학습 기록 한 줄 (사실 줄) */
  pretrainedFact: {
    used: '승인된 사전 학습 파일로 시작해 학습했습니다.',
    file_missing: '승인된 사전 학습 파일이 서버에 없어 처음부터 학습했습니다.',
    hash_mismatch:
      '서버의 사전 학습 파일이 승인된 파일과 달라(해시 불일치) 쓰지 않고 처음부터 학습했습니다.',
    disabled: '학습 설정에서 사전 학습을 꺼서 처음부터 학습했습니다.',
    off: '사전 학습 파일 없이 처음부터 학습했습니다.',
  },
  /** 종류별 숫자와 검증 설명은 접어 둔다 */
  detailSummary: '종류별 숫자와 검증 방식',
  /** 다음 할 일 하나 */
  nextTitle: '다음 할 일',
  next: {
    pretrainedFile:
      '관리자에게 승인된 사전 학습 파일의 설치를 요청한 뒤 다시 학습하십시오. 그 전에는 이 모델로 검사하지 마십시오.',
    pretrainedHash:
      '관리자에게 사전 학습 파일을 승인된 파일로 다시 설치해 달라고 요청한 뒤 다시 학습하십시오.',
    pretrainedOn: '고급 학습에서 사전 학습을 켜고 다시 학습하십시오.',
    pretrainedOff: '관리자에게 사전 학습 파일이 설치되어 있는지 확인한 뒤 다시 학습하십시오.',
    recall:
      '이 모델로 검사하지 마십시오. 박스나 영역이 결함을 빠짐없이 정확히 감싸는지 확인하고, 결함 사진을 더 넣은 뒤 다시 학습하십시오.',
    checkLocations:
      '검사에 쓸 수 있지만 표시된 위치는 사람이 확인해야 합니다. 결함 위치를 표시한 사진을 더 넣으면 위치가 나아집니다.',
    falseMarks:
      '결함이 없는 사진도 확인 완료로 넣어 다시 학습하십시오. 없는 결함 표시가 줄어듭니다.',
  },
  /** 한 장씩 확인: 서버가 위치를 충분히 찾지 못했다고 판단한 모델 (operatingEvidence.reason = insufficient_localization) */
  reviewWholePhoto: '표시된 위치는 믿기 어려우니 사진 전체를 확인하십시오.',
  /** 학습 전에 보이는 초기화 경고 (서버가 이유 문장을 주면 그 문장을 본문으로 쓴다) */
  scratchTitle: '사전 학습 파일 없이 학습합니다',
  scratchBody:
    '처음부터 학습하면 사진이 적을 때 성능이 크게 낮아질 수 있습니다. 서버 관리자는 배포 안내서의 검출·분할 사전 학습 파일 절을 확인하십시오.',
  /** 관리 > GPU: 승인된 사전 학습 파일의 상태 */
  weightsTitle: '검출·분할 사전 학습 파일',
  weightStatus: (status: string) =>
    status === 'verified'
      ? '설치됨 · 해시 확인'
      : status === 'invalid'
        ? '해시 불일치'
        : '설치되지 않음',
};
