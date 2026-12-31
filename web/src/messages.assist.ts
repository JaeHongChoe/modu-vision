import { ruleLimit } from './domain/thresholdText';
/**
 * 라벨링 보조 문구: 보조 도구(점·박스로 영역 제안), 비슷한 곳 찾기, 박스를 영역으로, 확인한 사진으로 만든 초안,
 * 초안 한꺼번에 확인. 용어는 messages.ts의 용어집을 따른다 (초안 = 사람이 채택하기 전까지 라벨이 아닌 제안).
 */
import { particle } from './domain/josa';
import { num } from './domain/num';

export const assist = {
  toggle: '보조 도구',
  toggleTitle: '점이나 박스로 불량 영역을 제안받습니다',
  unavailable: '서버에서 보조 도구를 사용할 수 없습니다. 보조 도구를 끄고 직접 표시할 수 있습니다.',
  failed: '제안을 처리하지 못했습니다.',
  cannotApply: '제안을 처리할 수 없습니다.',
  photoChanged: '사진이 변경되었습니다. 사진을 다시 열고 제안을 확인하십시오.',
  gone: '이 사진의 표시가 바뀌어 앞서 만든 제안은 사용할 수 없습니다. 필요하면 위치를 다시 그리십시오.',
  promptLost:
    '제안을 만드는 동안 이 사진의 표시나 제안이 바뀌었습니다. 필요하면 위치를 다시 그리십시오.',
  late: '제안이 늦어지고 있습니다. 기다리지 않고 보조 도구를 끈 뒤 직접 표시할 수 있습니다.',
  /** 떠난 사진의 제안을 채택하지 않은 까닭. 도착한 사진에서 보인다. */
  leaving: {
    void: (file: string) =>
      `${file}: 사진의 표시가 바뀌어 앞서 만든 제안은 채택하지 않았습니다. 필요하면 그 사진에서 위치를 다시 그리십시오.`,
    left: (file: string) =>
      `${file}: 제안을 채택하지 않고 사진을 옮겼습니다. 제안이 남아 있으면 그 사진을 다시 열어 확인할 수 있습니다.`,
  },
  replaces: (kinds: string[], label: string) =>
    `채택하거나 사진을 옮기면 ${kinds.map((k) => `‘${k}’`).join(', ')} 영역과 겹친 부분이 ‘${label}’ 영역으로 바뀝니다.`,
  lead: '대략 그린 박스로 불량 영역을 추정합니다. 다음 박스를 그리거나 사진을 옮기면 채택합니다. 제외하려면 R을 누르십시오.',
  cpuOnly: ' 이 서버는 CPU를 사용해 제안을 만드는 데 시간이 더 걸립니다.',
  stageAria: '불량 제안 영역',
  accept: '채택',
  reject: '제외',
  subtract: '누른 부분 제외',
  tile: '주변만 자세히 보기',
  keys: {
    move: ['← ↑ ↓ →', '표시 위치를 옮깁니다. Shift를 누르면 크게 옮깁니다.'],
    space: ['Space', '박스의 시작과 끝을 지정합니다. 같은 위치를 두 번 지정하면 점을 보냅니다.'],
    accept: ['A / Enter', '제안을 채택합니다.'],
    // Esc는 모든 작업 화면의 공통 키로 한 번만 적는다. 제안이 있을 때의 뜻은 설명에 둔다.
    reject: ['R', '제안을 제외합니다. 제안이 있을 때는 Esc로도 제외합니다.'],
  },
  busy: '제안을 확인하고 있습니다.',
  ready: '점을 눌러 영역을 더합니다. 채택하면 이름표에 반영합니다.',
  first: '첫 제안은 서버에서 사진을 준비하는 동안 시간이 걸릴 수 있습니다.',
} as const;

export const drafts = {
  title: '라벨링 보조',
  tag: '초안',
  draftAria: (cls: string, i: number, n: number) => `초안 ${num(i)} / ${n}: ${cls}`,
  retryLink: '초안 불러오기 실패 ↓',
  currentFailed: '이 사진의 초안을 불러오지 못했습니다.',
  retryCurrent: '이 사진의 초안 다시 불러오기',
  listFailed: '초안 목록을 불러오지 못했습니다.',
  retryList: '초안 목록 다시 불러오기',
  jump: (n: number) => `초안 ${num(n)}개 검토 ↓`,
  onPhoto: (n: number) => `이 사진의 초안 ${n.toLocaleString('ko-KR')}개`,
  noneOnPhoto: '이 사진에는 초안이 없습니다.',
  acceptAll: '모두 채택',
  rejectAll: '모두 제외',
  acceptOne: '채택',
  rejectOne: '제외',
  acceptedSome: (n: number) =>
    `초안 ${n.toLocaleString('ko-KR')}개를 채택했습니다. 사진 확인은 따로 하십시오.`,
  rejectedSome: (n: number) => `초안 ${n.toLocaleString('ko-KR')}개를 제외했습니다.`,
  notLabels:
    '초안은 채택하기 전까지 이름표가 아닙니다. 채택해도 사진은 확인 전 상태로 남으므로 사진 전체를 보고 확인하십시오.',
  similar: '비슷한 곳 찾기',
  similarTitleBox: '고른 박스와 모양이 같은 곳을 찾습니다 (F)',
  similarTitleArea: '칠한 영역을 누르면 모양이 같은 곳을 찾습니다 (F)',
  similarPickArea: '모양이 같은 곳을 찾을 칠한 영역을 누르십시오. Esc로 취소합니다.',
  similarNeedBox: '박스를 하나 고른 뒤 누르십시오.',
  scope: '찾을 범위',
  scopePhoto: '이 사진',
  scopeNext: (n: number) => `이 사진과 다음 ${num(n)}장`,
  sensitivity: '찾는 정도',
  sensitivityOptions: { low: '엄격하게', normal: '보통', high: '넓게' },
  turns: '90° 돌린 모양도 찾기',
  similarNote:
    '같은 모양이 반복되는 부품·패드·표시에 맞습니다. 모양이 제각각인 불량은 거의 찾지 못합니다(비공개 데이터 B의 불량 30장에서 찾은 비율 6% 이하).',
  finding: '비슷한 곳을 찾는 중입니다.',
  found: (n: number) =>
    n ? `초안 ${n.toLocaleString('ko-KR')}개를 만들었습니다.` : '비슷한 곳을 찾지 못했습니다.',
  foundMany: (n: number, photos: number) =>
    `사진 ${photos.toLocaleString('ko-KR')}장에서 초안 ${n.toLocaleString('ko-KR')}개를 만들었습니다.`,
  progress: (done: number, total: number) =>
    `사진 ${done.toLocaleString('ko-KR')} / ${total.toLocaleString('ko-KR')}장을 살폈습니다.`,
  stop: '중지',
  stopped: '중지했습니다. 그때까지 만든 초안은 남아 있습니다.',
  convert: '박스를 영역으로',
  convertTitle: '박스를 그리면 그 안의 영역 테두리를 초안으로 만듭니다 (G)',
  convertPick: '영역으로 바꿀 박스를 그리십시오. 여러 개를 이어 그릴 수 있습니다. Esc로 끝냅니다.',
  convertStatus: (text: string) => `${text} Esc로 끝냅니다.`,
  converting: '영역 테두리를 만드는 중입니다.',
  convertWait: '이전 작업이 끝난 뒤 박스를 다시 그리십시오.',
  convertEmpty:
    '새로 표시할 영역 초안이 없습니다. 이미 칠한 영역과 겹치는지 확인하거나 박스를 다시 그리십시오.',
  convertUnknown:
    '영역 초안을 만들었는지 확인할 수 없습니다. 다시 그리기 전에 초안 목록을 확인하십시오.',
  engineOutline: (name: string, licence: string) => `영역 테두리: ${name} · ${licence}`,
  engineSimilar: (name: string, licence: string) => `비슷한 곳: ${name} · ${licence}`,
  examplesTitle: '확인한 사진으로 초안 만들기',
  examplesTooFew: (n: number, min: number, source: string) =>
    `확인한 사진 중 ${source}가 저장된 사진이 ${num(min)}장 이상이면 초안을 시험합니다. 지금은 ${num(n)}장입니다.`,
  examplesUnchecked: (n: number, source: string) =>
    `확인한 사진 중 ${source}가 저장된 사진은 ${num(n)}장입니다. 이 사진을 바탕으로 초안을 시험할 수 있습니다.`,
  examplesRun: '시험하고 초안 만들기',
  examplesChecking: (done: number, total: number) =>
    `확인한 사진의 이름표와 초안을 비교하고 있습니다 (${num(done)} / ${num(total)}장).`,
  examplesResult: (
    photos: number | undefined,
    correct: number,
    drafts: number,
    found: number,
    labels: number,
  ) =>
    `${photos == null ? '확인한 사진' : '확인한 사진 ' + num(photos) + '장'}에서 시험한 결과 초안 ${num(drafts)}개 중 ${num(correct)}개가 맞았고, 불량 표시 ${num(labels)}개 중 ${num(found)}개를 찾았습니다.`,
  examplesUnavailable: (checked: number, unreadable: number) =>
    `사진 ${num(checked + unreadable)}장 중 ${num(checked)}장을 시험했습니다. 나머지 ${num(unreadable)}장은 읽지 못했습니다. 자동으로 초안을 만들지 않습니다. 원본 사진을 확인한 후 다시 시험하십시오.`,
  examplesOn: '아직 이름표가 없는 미확인 사진을 열면 초안을 자동으로 만듭니다.',
  examplesPaused: '자동 초안 만들기를 껐습니다.',
  examplesOff: '시험 기준을 충족하지 못해 자동으로 초안을 만들지 않습니다.',
  examplesRule: (precision: number, recall: number) =>
    `초안의 ${ruleLimit(precision, '이상', true)}% 이상이 맞고 불량 표시의 ${ruleLimit(recall, '이상', true)}% 이상을 찾아야 합니다.`,
  examplesAuto: '다음 사진을 열면 자동으로 만들기',
  examplesAutoWhenReady: '시험을 통과하면 다음 사진에 자동으로 만들기',
  examplesMade: (n: number, photos: number) =>
    photos === 0
      ? '이 묶음에는 초안을 만들 미확인 사진이 없습니다.'
      : n
        ? `확인한 사진의 이름표로 미확인 사진 ${num(photos)}장에 초안 ${num(n)}개를 만들었습니다.`
        : `미확인 사진 ${num(photos)}장에서 만들 초안이 없었습니다.`,
  review: (photos: number) => `초안 한꺼번에 확인 (${photos.toLocaleString('ko-KR')}장)`,
  reviewTitle: '초안 한꺼번에 확인',
  reviewLead:
    '처음에는 목록의 초안이 모두 선택됩니다. 점선은 초안만 표시합니다. 맞는 초안만 선택해 채택하고 편집기에서 사진 전체를 확인하십시오. 채택해도 사진은 확인 전 상태입니다.',
  reviewBoxes: '편집기에서 기존 박스와 대조하십시오. 채택한 박스는 기존 박스에 추가됩니다.',
  reviewMasks: '기존 마스크와 겹친 부분은 채택한 초안의 불량 종류로 바뀝니다.',
  reviewSavedBoxes: (n: number) => `저장된 박스 ${num(n)}개 · 이 목록에서는 숨김`,
  reviewSavedMask: '저장된 마스크 있음 · 이 목록에서는 숨김',
  reviewUnknown: '저장된 이름표를 편집기에서 확인하십시오.',
  reviewEmpty: '확인할 초안이 없습니다.',
  reviewLoading: '초안을 불러오는 중입니다.',
  reviewSelected: (drafts: number, photos: number) =>
    `선택한 초안 ${drafts.toLocaleString('ko-KR')}개 · 사진 ${photos.toLocaleString('ko-KR')}장`,
  reviewAcceptSelected: '선택한 초안 채택',
  reviewRejectSelected: '선택한 초안 제외',
  reviewSelectAll: '모두 선택',
  reviewSelectNone: '모두 해제',
  reviewOpen: '편집기에서 열기',
  reviewPhoto: (file: string, n: number) => `${file} · 초안 ${num(n)}개`,
  reviewDraftToggle: (cls: string) => `${cls} 초안 선택`,
  reviewDone: (accepted: number, rejected: number) =>
    `초안 ${accepted.toLocaleString('ko-KR')}개를 채택하고 ${rejected.toLocaleString('ko-KR')}개를 제외했습니다.`,
  reviewConflicts: (n: number) =>
    `사진 ${n.toLocaleString('ko-KR')}장은 다른 곳에서 이름표가 바뀌어 처리하지 않았습니다. 목록을 새로 고쳤습니다.`,
  reviewMore: (shown: number, total: number) =>
    `초안이 있는 사진 ${total.toLocaleString('ko-KR')}장 중 ${shown.toLocaleString('ko-KR')}장을 보입니다. 처리하면 다음 사진이 이어서 보입니다.`,
  close: '닫기',
  unsaved: '저장하지 않은 획이 있습니다. 저장한 뒤 초안을 채택하십시오.',
  unknownSave: '획이 저장되었는지 확인하지 못했습니다. ‘다시 저장’을 누른 뒤 초안을 채택하십시오.',
  unreadSave:
    '획이 저장되었는지 확인하지 못했습니다. ‘다시 불러오기’를 누른 뒤 초안을 채택하십시오.',
  keys: {
    accept: ['A', '고른 초안을 채택합니다 (고르지 않았으면 첫 초안).'],
    acceptAll: ['Shift+A', '이 사진의 초안을 모두 채택합니다.'],
    reject: ['X', '고른 초안을 제외합니다.'],
    similar: ['F', '비슷한 곳 찾기'],
    convert: ['G', '박스를 영역으로 (영역 분할)'],
  },
  sourceName: { similar: '비슷한 곳', examples: '확인한 사진', convert: '박스→영역' },
  classMissing: (cls: string) =>
    `'${cls}'${particle(cls, '은/는')} 없는 종류라 초안을 쓸 수 없습니다.`,
} as const;
