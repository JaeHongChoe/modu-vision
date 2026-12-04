/**
 * 확인·결과 화면의 안전하고 일정한 동작 (검토 4·7·10번, 상세 흐름 검토 6·7번).
 * 기존 용어는 바꾸지 않고 이 파일에서만 더한다.
 */
export const shape = {
  confusionHit: '정답',
  confusionMiss: '오판정',
} as const;

/** 한 장씩 확인: 제자리에 있는 확정 단추 */
export const reviewFlow = {
  /** 확정 단추의 단축키 표기 (종류 분류는 번호) */
  keyHint: { pass: 'P', fail: 'F' },
  decidedLine: (decision: string, who: string | null, time: string | null) =>
    `확정함: ${decision}${who ? ` · ${who}` : ''}${time ? ` · ${time}` : ''}`,
  notDecidable: '이 사진은 자동으로 판정되어 확정할 것이 없습니다.',
} as const;

/** 검사 실행: 확인할 사진이 있을 때의 첫 블록과 접힘 */
export const runStart = {
  /** 검사 목록의 번호 앞 6자리: 이어받은 판정 문구가 가리키는 번호와 맞춰 볼 수 있다 */
  runIdTitle: (id: string) => `검사 번호 ${id}`,
  startTitle: (n: number) => `재검 ${n}장`,
  startNote: '재검 사진을 한 장씩 보고 합격·불합격을 확정합니다. 확정은 누른 즉시 기록됩니다.',
  policySummary: '이 검사의 판정 기준',
  archiveSummary: '보관 · 보고서 · 결과 저장',
} as const;

/** 결과 화면의 현장 적용 줄 */
export const applyBar = {
  otherActions: '다른 작업',
  addAndRetrain: '사진 추가 후 다시 학습',
  missedLead: (n: number) =>
    `이 모델은 검증 사진에서 불량 ${n}개를 놓쳤습니다. 오늘 현장에 그대로 쓰는 것은 권하지 않습니다. 놓친 불량과 비슷한 사진을 더 넣어 다시 학습하십시오.`,
  missedShort: (n: number) => `검증 사진에서 놓친 불량이 ${n}개 있습니다.`,
  heldLead:
    '자동 합격 보류 중이므로 폴더 검사의 합격 후보도 사람이 확인합니다. 먼저 위에서 불량 사진을 추가해 다시 학습하기를 권합니다.',
  cleanLead:
    '검증 사진의 불량은 모두 찾았습니다. 현장에 쓰기 전에 현장 사진으로 한 번 더 확인하십시오.',
  relabelOnly: '이름표 바꾸기',
} as const;

/** 결과 화면의 오판정 사진: 왜 틀렸는지 한 문장과 바로 할 일 (서버가 준 값으로 가른 묶음에서 만든다) */
export const mistake = {
  nextLabel: '다음',
  segmentation: {
    missed: {
      why: '불량이 있는 사진인데 불량 영역을 찾지 못해 합격으로 판정했습니다.',
      next: '불량 영역을 이름표로 정확히 그려 넣고, 비슷한 사진을 더 추가해 다시 학습하십시오.',
    },
    review: {
      why: '영역 확률이 합격과 불합격의 중간이라 재검으로 보냈습니다.',
      next: '폴더 검사의 한 장씩 확인에서 사람이 합격·불합격을 정하십시오.',
    },
    falseAlarm: {
      why: '양품 사진에서 불량 영역을 찾아 불합격으로 판정했습니다.',
      next: '표시된 영역이 실제 불량이 아닌지 확인하고, 양품이면 같은 조건의 양품 사진을 더 추가하십시오.',
    },
    missedRegions: {
      why: '불량은 찾았지만 이름표의 불량 영역 일부를 찾지 못했습니다.',
      next: '놓친 영역과 비슷한 사진을 더 추가하거나 이름표의 영역을 점검하십시오.',
    },
  },
  anomaly: {
    missed: {
      why: '불량 사진인데 이상 점수가 기준에 못 미쳐 합격으로 판정했습니다.',
      next: '이 사진이 정말 불량인지 확인하고, 비슷한 불량 사진으로 기준을 다시 정하십시오.',
    },
    falseAlarm: {
      why: '양품 사진인데 이상 점수가 기준을 넘어 불량으로 판정했습니다.',
      next: '같은 조건의 양품 사진을 더 추가해 다시 학습하거나 기준을 높이십시오.',
    },
  },
  detection: {
    missed: (n: number) => `불량 박스 ${n}개를 찾지 못했습니다.`,
    false: (n: number) => `불량이 아닌 곳에 박스 ${n}개를 잘못 그렸습니다.`,
    both: (m: number, f: number) => `불량 박스 ${m}개를 놓치고, 잘못 그린 박스가 ${f}개 있습니다.`,
    nextMissed: '놓친 불량과 비슷한 사진을 더 추가하고 박스를 정확히 그려 다시 학습하십시오.',
    nextFalse:
      '잘못 그린 박스가 실제 불량인지 확인하고, 아니면 같은 조건의 양품 사진을 추가하십시오.',
  },
} as const;

/** 문자 읽기·사진 복원의 결과 첫 블록 */
export const heroes = {
  reading: {
    eyebrow: (name: string) => `확인하고 쓰기 · ${name}`,
    sentence: (crops: number, exact: number) =>
      `검증 영역 ${crops}개 중 ${exact}개를 한 글자도 틀리지 않고 읽었습니다`,
    sentenceNone: '이 리더가 얼마나 정확히 읽는지 잰 기록이 아직 없습니다',
    factChars: (pct: string) => `글자 정확도 ${pct}`,
    factWhole: (pct: string) => `문자열 전체가 맞은 비율 ${pct}`,
    factAuto: (n: number) => `자동 판정이 켜진 영역 ${n}개: 점수가 기준을 넘으면 자동으로 정합니다`,
    factOff: (off: number, n: number) =>
      `자동 판정이 꺼진 영역 ${off}개 (전체 ${n}개): 읽은 결과는 모두 사람이 확인합니다`,
    factNoMetrics: '아래에서 사진을 읽어 보고, 전사를 확정한 뒤에 쓰십시오',
    next: '틀리게 읽은 사진은 아래 전사에서 고쳐 확정하십시오. 확정한 전사는 추가 학습에 쓸 수 있습니다.',
  },
  restoration: {
    eyebrow: (name: string) => `확인하고 쓰기 · ${name}`,
    better: (split: string, db: string) => `${split} 사진에서 복원 뒤 PSNR이 ${db} dB 올랐습니다`,
    worse: (split: string, db: string) =>
      `${split} 사진에서 복원 뒤 PSNR이 오히려 ${db} dB 낮아졌습니다`,
    noModel: '아직 학습한 복원 모델이 없습니다',
    factPsnr: (before: string, after: string) => `PSNR ${before} → ${after} dB`,
    factSsim: (before: string, after: string) => `SSIM ${before} → ${after}`,
    factWorse: (n: number, total: number) =>
      n === 0
        ? `복원 뒤 PSNR이 낮아진 사진은 없습니다 (${total}장)`
        : `복원 뒤 PSNR이 낮아진 사진 ${n}장 (${total}장 중)`,
    worseTitle: '복원 뒤 오히려 나빠진 사진',
    worseWhy: (before: string, after: string) =>
      `PSNR이 ${before} dB에서 ${after} dB로 낮아졌습니다.`,
    worseNext:
      '이 사진 쌍이 같은 장면인지 확인하고, 비슷한 장면의 사진 쌍을 더 추가해 다시 학습하십시오.',
  },
} as const;

/** 도우미 승인 카드: 대상 사진 */
export const approvalTargets = {
  max: 8,
  more: (n: number) => `외 ${n}장`,
  gone: '이미 없는 사진',
  show: '화면에서 보기',
} as const;

/** 도우미 패널 */
export const assistantUx = {
  introOne: '요청을 적으면 도우미가 대신 진행합니다. 삭제는 승인 뒤에만 실행합니다.',
  moreInfo: '자세히',
  attach: '사진 첨부',
  attachOpen: '사진 첨부 열기',
} as const;
