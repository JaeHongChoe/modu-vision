/**
 * 학습이 실패·중지된 뒤의 안내, 학습 기록, 학습 장치(GPU)를 쓸 수 없을 때의 안내, 불량 위치 검출의 한계.
 * 어조는 합니다체. 용어는 messages.ts 첫머리의 용어집을 따른다.
 * 서버는 작업자의 내부 오류 문장을 정해진 몇 가지 까닭으로 줄여 준다 (backend/api/v2/training_history.py).
 * 까닭마다 현장 담당자가 할 일과 관리자가 할 일을 따로 둔다. 원문은 관리자에게만 접힘 안에 보인다.
 */
import type { TrainingFailureCode, TrainingRun } from './api/types';
import { rounds } from './messages.rounds';
import { pretrainedCause } from './messages.weak';
import { num } from './domain/num';

const ko = (n: number) => n.toLocaleString('ko-KR');

/**
 * 불량 위치 검출에서 불량 종류마다 준비할 사진 수의 시작점.
 * 근거: docs/rebuild/detection-quality-defaults.md의 공개 자료 측정(GPU 기본 학습, 시험 사진 160장). 잘 보이는 불량
 * 한 종류는 불량 사진 50장에서 시험 불량 사진 120장 중 8장이 합격했고 100장부터 3장 이하였다. 여덟 종류 자료는
 * 500장(박스 약 600개)에서도 불량 사진의 17%가 합격했다. 그보다 앞선 감사(공개 기판 자료 8종류 200장, 종류당
 * 약 25장)에서는 사전 학습 파일이 있어도 시험 불량의 41%만 찾았다. 여덟 종류의 실제 기판에서는 800장으로도 120장 중
 * 12·23·13장이 합격했다(docs/rebuild/small-project-without-pretrained-2026-12-24.md 16절). 설명서
 * (docs/manual/labelling-guide.md)와 같은 시작점을 쓴다. 이만큼이면 된다는 권장이 아니다.
 */
export const LOCATION_PHOTOS_PER_KIND = 100;

export const trainingState = {
  failedTitle: '마지막 학습이 실패했습니다',
  stoppedTitle: '마지막 학습을 중지했습니다',
  /** 언제 끝났는지 (시각을 모르면 시작 시각) */
  failedAt: (at: string) => `실패 시각 ${at}`,
  stoppedAt: (at: string) => `중지 시각 ${at}`,
  startedAt: (at: string) => `시작 시각 ${at}`,
  stoppedBy: (who: string) => `${who} 계정이 시작한 학습입니다.`,
  stoppedLead: '사진과 이름표는 유지됩니다. 준비가 되면 다시 학습하십시오.',
  /** 실패·중지 앞에 만든 모델이 있을 때 (새 실패가 이전 모델을 가리지 않게 한다) */
  earlierModel: (active: boolean) =>
    active
      ? '이전에 만든 모델을 계속 사용합니다. 다시 학습해도 직접 지정하기 전까지 운영 모델은 바뀌지 않습니다.'
      : '이전에 만든 모델의 결과는 남아 있습니다. 지정한 운영 모델이 없어 운영 검사는 할 수 없습니다.',
  noModel: '아직 사용할 수 있는 모델이 없습니다.',
  causeLabel: '원인',
  nextLabel: '할 일',
  /** 배운 것이 없거나 제안할 박스가 없는 모델로 끝난 학습. 할 일은 앞 문장에 있으므로 사실만 말한다 */
  sameAgain:
    '사진·이름표·학습 조건을 바꾸지 않으면 다시 학습해도 결과가 거의 달라지지 않습니다.',
  checkDataFirst: '다시 학습하기 전에 아래에서 사진과 이름표의 학습 조건을 확인하십시오.',
  causes: {
    gpu_unavailable: {
      reason: '서버가 학습 장치(GPU)를 쓸 수 없었습니다.',
      member: '관리자에게 서버 GPU 상태 확인을 요청한 뒤 다시 학습하십시오.',
      admin:
        '서버 관리의 GPU 화면에서 장치 상태를 확인하고 서버의 장치 설정을 점검한 뒤 다시 학습하십시오.',
    },
    out_of_memory: {
      reason: '학습이 중단되었습니다. 메모리가 부족했을 수 있습니다.',
      member: '다른 학습이 끝난 뒤 다시 학습하십시오. 같은 일이 반복되면 관리자에게 알리십시오.',
      admin:
        'GPU 화면에서 메모리를 쓰는 다른 작업을 확인하고, 필요하면 고급 설정에서 사진 크기를 줄여 다시 학습하십시오.',
    },
    disk_full: {
      reason: '서버 저장 공간이 부족했습니다.',
      member: '관리자에게 저장 공간 확보를 요청한 뒤 다시 학습하십시오.',
      admin: '서버 관리의 저장 공간 화면에서 공간을 확보한 뒤 다시 학습하십시오.',
    },
    worker_stopped: {
      reason: '학습 프로세스가 결과를 남기기 전에 끝났습니다.',
      member: '다시 학습하십시오. 같은 일이 반복되면 관리자에게 알리십시오.',
      admin:
        '작업 로그에서 종료 시각을 확인하고 다른 프로그램이 학습 프로세스를 종료했는지 확인하십시오.',
    },
    server_restarted: {
      reason: '서버가 다시 시작되어 학습이 중단되었습니다.',
      member: '다시 학습하십시오.',
      admin: '서버가 정상적으로 실행 중인지 확인한 뒤 다시 학습하십시오.',
    },
    pretrained_missing: {
      reason: '서버에 사전 학습 파일이 없거나 파일이 손상되었습니다.',
      member: '관리자에게 사전 학습 파일 설치를 요청하십시오.',
      admin: 'GPU 화면에서 사전 학습 파일 상태를 확인하고 배포 안내서에 따라 파일을 설치하십시오.',
    },
    data_changed: {
      reason: '학습하는 동안 사진 원본이 바뀌었거나 찾을 수 없었습니다.',
      member: '사진을 확인한 뒤 다시 학습하십시오. 반복되면 관리자에게 알리십시오.',
      admin:
        '서버 관리의 저장 공간 화면에서 이 프로젝트의 사진 원본을 확인한 뒤 다시 학습하십시오.',
    },
    training_package_missing: {
      reason: '학습 환경에 필요한 패키지가 없습니다.',
      member: '서버 관리자에게 학습 환경 점검을 요청하십시오.',
      admin: '해당 학습 엔진의 실행 환경에 필요한 패키지를 설치한 뒤 다시 학습하십시오.',
    },
    setup_missing: {
      reason: '서버에 학습 환경이 설정되어 있지 않습니다.',
      member: '관리자에게 학습 환경 설정을 요청하십시오.',
      admin: '배포 안내서에 따라 학습 환경을 설치하고 서버를 다시 시작하십시오.',
    },
    synthesis_empty: {
      reason: '학습에 반영할 수 있는 합성 불량이 없습니다.',
      member:
        '학습용 양품이 있는지 확인하고 고급 학습에서 관심 영역을 넓히거나 합성할 불량의 크기와 명암 대비를 키우십시오.',
      admin:
        '학습용 양품이 있는지 확인하고 고급 학습에서 관심 영역을 넓히거나 합성할 불량의 크기와 명암 대비를 키우십시오.',
    },
    synthesis_no_donor: {
      reason: '학습용 사진에 붙여넣을 수 있는 실제 불량 영역이 없습니다.',
      member:
        '학습용 불량 사진의 영역을 칠하고 확인하거나 고급 학습에서 실제 불량을 붙여넣을 확률을 0으로 바꾸십시오.',
      admin:
        '학습용 불량 사진의 영역을 칠하고 확인하거나 고급 학습에서 실제 불량을 붙여넣을 확률을 0으로 바꾸십시오.',
    },
    nothing_learned: {
      reason: rounds.failure.reason,
      member: rounds.failure.next,
      admin: rounds.failure.next,
    },
    unknown: {
      reason: '학습이 예상하지 못한 오류로 끝났습니다.',
      member: '다시 학습하십시오. 같은 일이 반복되면 관리자에게 알리십시오.',
      admin: '아래 자세한 내용을 확인한 뒤 다시 학습하십시오.',
    },
  } satisfies Record<TrainingFailureCode, { reason: string; member: string; admin: string }>,
  /** 이미 할 일이 포함된 문장에는 같은 지시를 덧붙이지 않습니다. */
  serverReasonNext: (reason: string, admin: boolean): string | null => {
    if (reason === '이 작업에서 지원하지 않는 모델입니다.') {
      return '고급 학습에서 이 작업에 맞는 모델을 다시 선택하십시오. 후보 시험에서는 ‘직접 지정’을 누르면 모델을 바꿀 수 있습니다.';
    }
    if (reason === '학습 기록을 찾을 수 없습니다.') {
      return admin
        ? '서버의 학습 대기열에서 이 프로젝트의 학습이 끝났는지 확인한 뒤 새 학습을 시작하십시오.'
        : '관리자에게 이 프로젝트의 학습이 끝났는지 확인해 달라고 요청하십시오.';
    }
    if (/십시오[.)]?$/.test(reason)) return null;
    return admin
      ? '아래 자세한 내용과 학습 설정을 확인한 뒤 다시 학습하십시오.'
      : '학습 설정을 확인한 뒤 다시 학습하십시오. 같은 일이 반복되면 관리자에게 알리십시오.';
  },
  /** 자동 학습이 후보 일부의 실패를 딛고 끝났을 때 */
  partial: (failed: number, total: number) =>
    `후보 ${ko(total)}개 중 ${ko(failed)}개가 실패했고, 끝난 후보로 모델을 만들었습니다.`,
  /** 자동 학습(학습 시작 단추의 기본) 진행 한 줄 */
  automaticProgress: (candidate: number, total: number, queued = false) =>
    total === 1
      ? `자동 학습 · ${queued ? '장치 대기 중 · ' : ''}기본 설정으로 한 번 학습합니다.`
      : `자동 학습 · ${total > 0 && candidate > 0 && candidate <= total ? `후보 ${ko(candidate)} / ${ko(total)}` : '후보 준비 중'}${queued ? ' · 장치 대기 중' : ''} · 검증을 마친 후보 중에서 모델을 고릅니다.`,
  detailSummary: '자세한 내용 (관리자용)',
  detailNone: '서버가 남긴 내용이 없습니다.',
  retrain: '다시 학습',
  openTraining: '학습 화면 열기',
  history: {
    title: '학습 기록',
    number: (number: string) => `학습 번호 ${number}`,
    lead: '이 프로젝트에서 시작한 학습입니다. 최근 것부터 보입니다.',
    empty: '아직 학습 기록이 없습니다.',
    failed: '학습 기록을 불러오지 못했습니다.',
    showFailures: '실패한 후보 보기',
    hideFailures: '실패한 후보 접기',
    showNext: '할 일 보기',
    hideNext: '할 일 접기',
    nextOf: (number: string) => `학습 번호 ${number}의 원인과 할 일`,
    failedCandidates: '실패한 후보',
    loadingCandidates: '후보별 학습 기록을 불러오고 있습니다.',
    missingCandidates: '실패한 후보의 기록이 일부 남아 있지 않습니다.',
    candidateError: '후보별 학습 기록을 불러오지 못했습니다.',
    checkSynthesis:
      '학습용 양품이 있는지, 관심 영역에 설정한 크기의 불량을 만들 수 있는지 확인하십시오.',
    loading: '학습 기록을 불러오고 있습니다.',
    newer: '더 최근 학습',
    older: '더 이전 학습',
    page: (n: number) => `${ko(n)}쪽 · 최근 학습부터`,
    noCurves: '이 쪽에는 곡선을 볼 수 있는 학습이 없습니다.',
    time: '시작',
    kind: '종류',
    result: '결과',
    duration: '학습에 걸린 시간, 준비 포함 (분:초)',
    who: '시작한 사람',
    kinds: {
      quick: '기본 학습',
      unrecorded: '종류 기록 없음',
      advanced: '고급 설정 학습',
      automatic: '자동 학습',
      search: '후보 시험',
    } satisfies Record<TrainingRun['kind'], string>,
    states: {
      queued: '대기',
      running: '진행 중',
      stopping: '중지하는 중',
      done: '완료',
      failed: '실패',
      stopped: '중지',
    } as Record<string, string>,
    unknown: '–',
  },
  /** 오늘 화면 */
  home: {
    title: '확인이 필요한 학습',
    past: (count: number) => `학습 실패·중지 기록 ${num(count)}건`,
    readOnlyLead: '사진과 이름표는 유지됩니다. 다시 학습하려면 프로젝트 담당자에게 요청하십시오.',
    failedRow: (at: string) => (at ? `학습 실패 · ${at}` : '학습 실패'),
    stoppedRow: (at: string) => (at ? `학습 중지 · ${at}` : '학습 중지'),
    more: (failed: number, stopped: number) =>
      [failed ? `학습 실패 ${num(failed)}건` : '', stopped ? `학습 중지 ${num(stopped)}건` : '']
        .filter(Boolean)
        .join(' · ') + ' 더 보기',
    open: '학습 화면 열기',
    openAria: (name: string) => `${name}: 학습 화면 열기`,
  },
  /** 이어하기 줄의 상태 문장 (모델 완성 대신) */
  status: {
    failed: (made: string) => `마지막 학습 실패${made}`,
    failedBadge: '다시 학습',
    stopped: (made: string) => `마지막 학습 중지${made}`,
  },
  /** 설정된 GPU를 쓸 수 없을 때 (GPU 화면·오늘·학습 화면 공통) */
  device: {
    title: '학습 장치(GPU)를 쓸 수 없습니다',
    /** 그 유형의 학습 환경이나 사전 학습 파일이 서버에 없을 때 (장치 문제가 아니므로 GPU 화면을 열지 않는다) */
    engineTitle: '학습 환경이 설치되지 않아 학습을 시작할 수 없습니다',
    engineMember: '관리자에게 학습 환경 설치를 요청하십시오.',
    member:
      '관리자에게 서버 GPU 상태 확인을 요청하십시오. 확인이 끝날 때까지 학습을 시작할 수 없습니다.',
    configured: (preference: string, visible: number | null | undefined) =>
      visible == null
        ? `서버 설정: ${preference} · 학습 환경에 GPU를 물어보지 못했습니다`
        : `서버 설정: ${preference} · 학습 환경에서 보이는 GPU ${ko(visible)}개`,
    openGpu: 'GPU 화면 열기',
  },
  /** 불량 위치 검출: 쓸 만한 결과에 필요한 것과 품질이 모자랄 때 제품이 하는 일 (유형 선택·학습 전) */
  location: {
    title: '불량 위치 검출을 쓰기 전에 확인하십시오',
    /** 유형 카드의 한 줄 */
    card: `불량 종류마다 사진 ${num(LOCATION_PHOTOS_PER_KIND)}장이 시작점`,
    operating: '운영 검사에는 승인된 사전 학습 파일이 필요합니다.',
    short: `운영 검사에는 승인된 사전 학습 파일이 필요합니다. 불량 종류마다 사진 ${num(LOCATION_PHOTOS_PER_KIND)}장은 시작점이며 그보다 많아도 모자랄 수 있습니다. 불량 위치를 충분히 찾지 못하면 시험·운영 검사를 시작할 수 없습니다.`,
    pretrained:
      '운영 검사에 쓰려면 승인된 사전 학습 파일로 학습해야 합니다. 파일 없이 학습한 모델은 운영 모델로 지정할 수 없습니다.',
    photos: `시작점으로 불량 종류마다 그 불량이 찍힌 사진을 ${num(LOCATION_PHOTOS_PER_KIND)}장 이상 준비하십시오. 잘 보이는 불량 한 종류를 공개 자료로 시험했을 때, 불량 사진 100장으로 학습한 모델은 시험 불량 사진 120장 중 3장을 합격으로 보았습니다.`,
    boards:
      '불량이 여러 종류인 실제 기판 사진으로 시험했을 때, 불량 사진 800장으로 학습한 모델도 시험 불량 사진 120장 중 12~23장을 합격으로 보았습니다. 사진을 늘려도 모자랄 수 있으므로 이런 모델이 합격으로 본 사진은 모두 사람이 확인해야 합니다.',
    /** 같은 문서의 19절: 시드 세 개에서 4·6·3장, 첫 시드를 다시 학습해 6장. 기준(2장)을 만족한 학습은 없다 */
    oneLabel:
      '불량의 종류를 구분할 필요가 없으면 이름표를 하나만 만들어 모든 불량의 박스를 그 이름표로 그리십시오. 같은 사진 800장을 이름표 하나로 학습했을 때는 시험 불량 사진 120장 중 3~6장을 합격으로 보았습니다. 이름표가 하나여도 모자랄 수 있으므로 모델이 합격으로 본 사진은 모두 사람이 확인해야 합니다. 이 시험들은 현장 성능을 보장하지 않습니다.',
    guard:
      '불량 위치를 충분히 찾지 못하면 운영 사용을 막고 시험 폴더 검사도 시작할 수 없습니다. 자동 합격만 보류된 경우에는 합격 후보를 재검으로 보내 사람이 확인합니다.',
    count: (label: string, count: number) => `${label} ${ko(count)}장`,
    countHint: '확인한 사진 기준입니다. 같은 종류의 박스가 한 사진에 여러 개여도 한 장으로 셉니다.',
    perKind: (shortKinds: number) =>
      `사진이 ${num(LOCATION_PHOTOS_PER_KIND)}장보다 적은 불량 종류가 ${ko(shortKinds)}개 있습니다.`,
  },
  /** 사전 학습 파일 없이 시작하는 검출·영역 분할 (학습 화면) */
  pretrained: {
    title: '사전 학습 없이 처음부터 학습합니다',
    /** 까닭은 결과 화면(messages.weak의 pretrainedFact)과 같은 문장이다 */
    file_missing: `${pretrainedCause.file_missing} 처음부터 학습합니다.`,
    hash_mismatch: `${pretrainedCause.hash_mismatch} 처음부터 학습합니다.`,
    disabled: `${pretrainedCause.disabled} 처음부터 학습합니다.`,
    server_disabled: `${pretrainedCause.server_disabled} 처음부터 학습합니다.`,
    /** 검출에서만 잰 사실이다. 영역 분할은 재지 않았다 */
    detection:
      '파일 없이 학습한 모델은 불량을 거의 찾지 못할 수 있으며, 그 결과로 검출 성능을 판단할 수 없습니다. 실제 기판의 불량 사진 160장으로 학습한 모델은 시험 불량 사진 120장 중 42~71장을 합격으로 보았습니다.',
    admin:
      'GPU 화면에서 사전 학습 파일 상태를 확인하고, 배포 안내서의 ‘검출·분할 사전학습 가중치’ 절에 따라 파일을 설치하십시오.',
    member: '관리자에게 사전 학습 파일 설치를 요청하십시오.',
    openGpu: 'GPU 화면 열기',
  },
} as const;
