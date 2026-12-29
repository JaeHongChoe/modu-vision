import { PHOTO_LOCATION_TARGET, RELIABLE } from './domain/denseReading';
import { foundText as pct } from './domain/resultDecision';
import { thresholdPercent } from './domain/thresholdText';
import { num } from './domain/num';
/**
 * 검출·영역 분할 결과가 쓸 수 없을 만큼 약할 때의 제목과 다음 할 일. 어조는 합니다체.
 * 0에 가까운 결과 위에 중립·긍정 제목을 두지 않는다 (domain/denseReading.ts).
 */

/**
 * 사전 학습 없이 처음부터 학습한 까닭. 학습 화면(시작 전)과 결과 화면(학습 뒤)이 같은 까닭 문장을 쓴다.
 * disabled는 사용자가 고급 학습에서 끈 경우, server_disabled는 서버 설정이 끈 경우다.
 */
export const pretrainedCause = {
  file_missing: '승인된 사전 학습 파일이 서버에 없어',
  hash_mismatch: '서버의 사전 학습 파일이 승인된 파일과 달라',
  disabled: '학습 설정에서 사전 학습을 꺼',
  server_disabled: '서버 설정에서 사전 학습이 꺼져 있어',
  off: '사전 학습 파일 없이',
} as const;
export type PretrainedCause = keyof typeof pretrainedCause;
const C = pretrainedCause;

export const inspectionNeedsPretrained =
  '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다. 관리자에게 파일 설치와 사전 학습 설정 확인을 요청한 뒤 다시 학습하십시오.';

const ko = (n: number) => n.toLocaleString('ko-KR');
/** 곳을 / 개를 */
const eul = (unit: string) => (unit === '곳' ? '을' : '를');
/** 내부 평가의 규모 가운데 이 프로젝트에 가장 가까운 것 */
const studySize = (photos: number) => [50, 100, 300].find((size) => photos <= size) ?? 1000;

export const weak = {
  approvalMissing:
    '운영 검사에 필요한 사전 학습 파일의 승인 기록을 확인할 수 없어 이 모델을 지정할 수 없습니다.',
  unsupported: '이 회전 박스 모델은 사전 학습을 지원하지 않아 운영 모델로 지정할 수 없습니다.',
  supportedAlternative:
    '운영 검사에는 승인된 사전 학습 파일을 사용하는 위치 검출 모델로 다시 학습하십시오.',
  disabledAction:
    '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다. 고급 학습에서 사전 학습을 켜고 다시 학습하십시오.',
  sorting: (
    facts?: { defects: number; good: number; goodSaved: number; threshold?: number } | null,
    task: 'detection' | 'segmentation' = 'detection',
  ) => {
    if (!facts?.defects) return '';
    if (!facts.good)
      return '양품 검증 사진이 없어 재검을 얼마나 줄일 수 있는지 확인할 수 없습니다. 양품 사진을 추가하십시오.';
    const score =
      facts.threshold != null && Number.isFinite(facts.threshold)
        ? `(${thresholdPercent(facts.threshold)})`
        : '';
    const name = task === 'detection' ? '최고 박스 확신도' : '영역 확률';
    const empty =
      task === 'detection'
        ? ' 박스가 없는 사진은 이 비교에서만 0%로 계산합니다.'
        : ' 모델이 찾은 영역이 없는 사진은 점수를 0%로 두고 비교합니다.';
    const result = `${name} 기준으로 검증 불량 ${num(facts.defects)}장 중 가장 낮은 점수${score}보다 점수가 낮은 양품은 ${num(facts.good)}장 중 ${num(facts.goodSaved)}장입니다. 저장한 판정 기준과 별도로 점수만 비교한 결과입니다.${empty}`;
    return facts.goodSaved < facts.good * 0.3
      ? result +
          ' 아직 선별 검사에 쓰기 어렵습니다. 놓치기 쉬운 불량과 비슷하게 보이는 양품을 더 모아 다시 학습하십시오.'
      : result +
          ' 다른 부품에서 새로 수집한 불량과 양품으로 놓친 불량 수와 재검 수를 확인하십시오.';
  },
  unreliableLocation:
    '표시된 위치를 신뢰하기 어렵습니다. 표시 밖을 포함해 사진 전체를 확인하십시오.',
  /**
   * 분류를 사전 학습 파일로 시작하지만 사진이 적을 때. 근거: 실제 기판, 이름표 3개·4개에 20장씩, 권장 경로의 학습 6번
   * (docs/rebuild/small-project-without-pretrained-2026-12-24.md 15절). 기준은 놓친 불량 2% 이하, 거른 양품 30% 이하다.
   */
  fewPhotos: {
    enough: 40,
    title: '사진이 적습니다',
    body: (label: string, photos: number) =>
      `가장 적은 이름표는 ‘${label}’ ${ko(photos)}장입니다. 이름표마다 40장보다 적으면 쓸 만한 모델이 나오지 않는 경우가 많습니다. 이름표 3~4개에 실제 기판 사진을 20장씩 넣은 시험에서는 학습 6번 모두 불량을 많이 놓치거나 양품을 많이 걸렀습니다.`,
  },
  /**
   * 학습 전에 보이는 규모별 안내. 수치는 내부 평가(docs/STATUS.md)에 두고, 화면에는 기대할 것만 쓴다.
   * 내부 평가: 사진 50·100·300·1,000장 규모 모두에서 위치 검출은 불량 위치를 일부만, 짧은 변 16픽셀 미만의
   * 작은 결함은 거의 찾지 못했고, 영역 분할은 1,000장에서도 불량 위치를 거의 찾지 못했다.
   */
  smallStudy: {
    title: '학습 전 확인할 선별 성능',
    location: (photos: number) =>
      `내부 평가에서 사진 약 ${ko(studySize(photos))}장으로 학습한 위치 검출 모델은 불량 위치를 일부만 찾았고, 입력에서 짧은 변이 16픽셀 미만인 작은 불량은 거의 찾지 못했습니다. 이 규모로는 아직 선별 검사에 쓰기 어렵습니다. 가는 불량을 더 크게 촬영하고 놓친 불량과 비슷하게 보이는 양품도 추가하십시오.`,
    segmentation: (photos: number) =>
      `내부 평가에서 사진 약 ${ko(studySize(photos))}장으로 학습한 영역 분할 모델은 불량 위치를 거의 찾지 못했습니다. 이 규모로는 아직 선별 검사에 쓰기 어렵습니다. 놓친 모양의 경계를 확인해 표시하고 같은 조건에서 찍은 양품을 추가하십시오.`,
  },
  /** 제목 (결과 화면의 첫 줄) */
  headline: {
    zero: (total: number, unit: string, split = '검증') =>
      `모델이 ${split} 사진의 불량 ${ko(total)}${unit} 중 하나도 찾지 못했습니다`,
    low: (total: number, found: number, unit: string, split = '검증') =>
      `모델이 ${split} 사진의 불량 ${ko(total)}${unit} 중 ${ko(found)}${unit}만 찾았습니다`,
    /** 찾은 비율은 괜찮지만 사전 학습 파일을 쓰지 못했다 */
    pretrained: {
      approval_missing: '운영 검사에 필요한 사전 학습 파일의 승인 기록이 확인되지 않았습니다',
      file_missing: `${C.file_missing} 처음부터 학습한 모델입니다`,
      hash_mismatch: `${C.hash_mismatch} 처음부터 학습한 모델입니다`,
      disabled: `${C.disabled} 처음부터 학습한 모델입니다`,
      server_disabled: `${C.server_disabled} 처음부터 학습한 모델입니다`,
      unsupported: '사전 학습을 지원하지 않는 회전 박스 모델입니다',
      off: `${C.off} 처음부터 학습한 모델입니다`,
    },
  },
  /** 검출은 위치(곳), 영역 분할은 영역(개)으로 센다 */
  unit: { detection: '곳', segmentation: '개' } as const,
  reliableTitle: (split = '검증') => `${split}에서 확인한 점`,
  unreliableTitle: '추가로 확인할 점',
  verify: '새 사진에서도 불량을 빠짐없이 찾는지 확인하십시오.',
  readingGuide: `위치를 하나 이상 찾은 불량 사진 비율이 ${PHOTO_LOCATION_TARGET * 100}% 미만이거나 개별 불량을 찾은 비율이 ${RELIABLE * 100}% 미만이면 추가 확인을 안내합니다. 이 수치는 자동 합격 기준과 별개입니다.`,
  none: '없음',
  item: {
    photo: (hit: number, total: number, split = '검증') =>
      `불량 위치를 찾은 사진: ${split} 불량 사진 ${ko(total)}장 중 ${ko(hit)}장에서 불량을 하나 이상 찾았습니다 (${pct(hit, total)}).`,
    object: (hit: number, total: number, unit: string) =>
      `불량 하나하나의 위치: 불량 ${ko(total)}${unit} 중 ${ko(hit)}${unit}${eul(unit)} 찾았습니다 (${pct(hit, total)}).`,
    falseMarks: (n: number, unit: string, noisy: boolean) => {
      const mark = unit === '곳' ? '박스' : '영역';
      return `정답과 짝이 맞지 않은 ${mark}${unit === '곳' ? '가' : '이'} ${ko(n)}개 있습니다. ${noisy ? '맞게 찾은 수보다 많습니다.' : '같은 불량을 중복으로 표시한 경우도 포함합니다.'}`;
    },
    noGood: (split = '검증') => `${split} 사진에 양품이 없어 과검출을 확인하지 못했습니다.`,
  },
  /** 사전 학습 기록 한 줄 (사실 줄) */
  pretrainedFact: {
    used: '승인된 사전 학습 파일로 시작해 학습했습니다.',
    approval_missing: '운영 검사에 필요한 사전 학습 파일의 승인 기록을 확인할 수 없습니다.',
    file_missing: `${C.file_missing} 처음부터 학습했습니다.`,
    hash_mismatch: `${C.hash_mismatch} 처음부터 학습했습니다.`,
    disabled: `${C.disabled} 처음부터 학습했습니다.`,
    server_disabled: `${C.server_disabled} 처음부터 학습했습니다.`,
    unsupported: '이 회전 박스 모델은 사전 학습을 지원하지 않아 처음부터 학습했습니다.',
    off: `${C.off} 처음부터 학습했습니다.`,
  },
  /** 종류별 숫자와 검증 설명은 접어 둔다 */
  detailSummary: '종류별 숫자와 검증 방식',
  /** 다음 할 일 하나 */
  nextTitle: '다음 할 일',
  limited:
    '박스가 일부만 남아 불량 위치를 찾은 비율과 놓친 불량, 과검출은 미측정입니다. 자동 합격은 보류합니다.',
  next: {
    boxLimit:
      '불량 박스가 겹치거나 빠진 곳을 확인하고 같은 조건의 양품과 불량 사진을 추가해 다시 학습하십시오.',
    pretrainedApproval:
      '승인된 사전 학습 파일을 사용한 다른 모델을 선택하거나 권장 설정으로 다시 학습하십시오.',
    pretrainedFile:
      '관리자에게 승인된 사전 학습 파일의 설치를 요청한 뒤 다시 학습하십시오. 그 전에는 이 모델로 검사하지 마십시오.',
    pretrainedHash:
      '관리자에게 사전 학습 파일을 승인된 파일로 다시 설치해 달라고 요청한 뒤 다시 학습하십시오.',
    pretrainedOn: '고급 학습에서 사전 학습을 켜고 다시 학습하십시오.',
    pretrainedServer: '서버 실행 설정에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습하십시오.',
    pretrainedOff: '관리자에게 사전 학습 파일이 설치되어 있는지 확인한 뒤 다시 학습하십시오.',
    recall:
      '이 모델로 검사하지 마십시오. 박스나 영역이 불량을 빠짐없이 정확히 감싸는지 확인하고, 불량 사진을 더 넣은 뒤 다시 학습하십시오.',
    checkLocations:
      '표시된 위치는 사람이 확인해야 합니다. 불량 위치를 표시한 사진을 더 넣으면 위치가 나아집니다.',
    falseMarks:
      '중복 표시와 이름표 누락을 확인하십시오. 과검출이 많으면 같은 조건의 양품 사진도 추가해 다시 학습하십시오.',
  },
  /** 한 장씩 확인: 서버가 위치를 충분히 찾지 못했다고 판단한 모델 (operatingEvidence.reason = insufficient_localization) */
  reviewWholePhoto: '표시된 위치는 믿기 어려우니 사진 전체를 확인하십시오.',
  /** 학습 전에 보이는 초기화 경고 (서버가 이유 문장을 주면 그 문장을 본문으로 쓴다) */
  scratchTitle: '사전 학습 파일 없이 학습합니다',
  scratchBody:
    '처음부터 학습하면 사진이 적을 때 성능이 크게 낮아질 수 있습니다. 서버 관리자는 배포 안내서의 검출·분할 사전 학습 파일 절을 확인하십시오.',
  /** 관리 > GPU: 승인된 사전 학습 파일의 상태 */
  weightsTitle: '검출·분할 사전 학습 파일',
  /** 파일마다 어느 검사 유형이 쓰는지 (파일 이름만으로는 알 수 없다) */
  weightPurpose: (file: string) =>
    file.startsWith('yolox')
      ? '불량 위치 검출용'
      : file.startsWith('mscan')
        ? '불량 영역 분할용'
        : '용도 미상',
  weightStatus: (status: string) =>
    status === 'verified'
      ? '설치됨 · 해시 확인'
      : status === 'invalid'
        ? '해시 불일치'
        : '설치되지 않음',
};
