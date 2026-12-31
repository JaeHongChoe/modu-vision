import { num } from './domain/num';
/**
 * 사진 편집기(박스·마스크·읽을 영역·사전 박스·크게 보기)의 공통 문구: 키표, 저장 상태, 빈 상태, 사진 띠.
 * 상호작용 검토(docs/reviews/ux-interaction-opus.md)의 문제 2·3·5·6·8과 일관성 3·4·8에 따라 더한 묶음이다.
 * 용어는 messages.ts 머리의 용어 목록을 따른다(바꾸지 않는다).
 */

/** 키표 한 줄: [키, 동작] */
export type KeyRow = readonly [string, string];

/** 모든 사진 편집 화면에 같은 키를 쓴다 (검토 4장 4번의 통일안) */
export const keys = {
  summary: '키보드 사용법',
  photos: ['[  ]', '이전·다음 사진 (박스를 고른 채로도 동작)'] as KeyRow,
  classes: ['1–9', '종류 선택 (고른 박스가 있으면 그 박스의 종류를 바꿉니다)'] as KeyRow,
  classesMask: ['1–9', '종류 선택'] as KeyRow,
  undo: ['Ctrl+Z  /  Ctrl+Shift+Z', '되돌리기 / 다시 실행 (사진마다 최대 50단계)'] as KeyRow,
  move: ['화살표  /  Shift+화살표', '고른 도형을 화면 1 px / 10 px 옮기기'] as KeyRow,
  resize: [
    'Ctrl+화살표 (Alt도 가능)',
    '오른쪽·아래 경계를 옮겨 크기 바꾸기 (Shift: 10 px)',
  ] as KeyRow,
  overlay: ['O', '박스 표시 켜고 끄기 (사진만 보기)'] as KeyRow,
  overlayMask: ['O', '마스크 표시 켜고 끄기'] as KeyRow,
  noDefect: ['Shift+N', '불량 없음으로 확인하고 다음 사진'] as KeyRow,
  noDefectMask: ['Shift+N', '불량 없음으로 저장하고 다음 사진'] as KeyRow,
  escape: ['Esc', '선택 해제'] as KeyRow,
  remove: ['Delete', '고른 도형 삭제'] as KeyRow,
  rotate: [',  .  (Shift: 15°)', '고른 회전 박스를 1° 왼쪽·오른쪽으로'] as KeyRow,
  head: ['H', '머리 방향 뒤집기 (방향 있음 프로젝트)'] as KeyRow,
  proposalAccept: [
    'A  /  R  /  E',
    '사전 박스 채택 / 제외 / 수정 후 채택 (Enter로 채택, Esc로 취소)',
  ] as KeyRow,
  proposalNext: ['N  /  P', '다음 / 이전 사전 박스'] as KeyRow,
  maskTools: ['B  E  P  R  H', '브러시 · 지우개 · 다각형 · 사각형 · 화면 이동'] as KeyRow,
  maskBrush: [',  .', '브러시 크기 줄이기·늘리기'] as KeyRow,
  maskCursor: ['화살표 · Space · Enter', '십자 표시 옮기기 · 찍기 · 다각형 닫기'] as KeyRow,
  maskSave: ['Ctrl+S', '지금 저장'] as KeyRow,
  lightboxHelp: '← → 또는 [ ] 이전·다음 사진 · Esc 닫기',
  singlePhotoHelp: 'Esc 닫기',
} as const;

/** 저장 상태 (편집기 셋이 같은 "자동 저장 + 상태 글자"를 쓴다) */
export const saveState = {
  idle: '변경하면 자동으로 저장합니다.',
  emptyBoxes: (n: number) => `${num(n)}번 사진의 마지막 박스를 삭제했습니다.`,
  emptyMask: (n: number) => `${num(n)}번 사진에 남은 영역이 없어 미확인으로 저장했습니다.`,
  pending: '변경을 저장합니다…',
  saving: '저장 중…',
  saved: (time: string) => `저장됨 · ${time}`,
  failed: (file: string, reason: string) => `${file}: ${reason}`,
  retry: '다시 저장',
  /** 저장의 답도, 저장되었는지 다시 읽은 답도 받지 못했다 */
  unknown: '변경 사항이 저장되었는지 확인하지 못했습니다. ‘다시 저장’을 누르십시오.',
  /** 앞의 저장은 답을 잃었고, 나중에 보낸 저장만 거절되었다 */
  refusedUnknown: (reason: string) =>
    `나중에 보낸 변경은 거절되었습니다. ${reason} 앞서 보낸 변경이 저장되었는지는 확인하지 못했습니다. ‘다시 불러오기’를 눌러 확인하십시오.`,
  dismissConflict: '확인',
  openConflict: '변경된 사진 열기',
  retryBeforeTrain: '저장하지 못한 박스가 있습니다. ‘다시 저장’을 누른 뒤 학습으로 이동하십시오.',
  /** 저장의 답이 없는 동안 학습 앞의 줄과 이동 안내. 저장되지 않았다고도, 되었다고도 하지 않는다. */
  unknownBeforeTrain:
    '변경 사항이 저장되었는지 확인하지 못했습니다. ‘다시 저장’을 누른 뒤 학습으로 이동하십시오.',
  conflictBeforeTrain:
    '이번 변경은 저장되지 않았습니다. ‘다시 불러오기’를 눌러 확인한 뒤 학습으로 이동하십시오.',
  refusedBeforeTrain:
    '변경 사항이 저장되었는지 확인하지 못했습니다. ‘다시 불러오기’를 눌러 확인한 뒤 학습으로 이동하십시오.',
  unknownLeave: '저장되었는지 확인하지 못한 변경이 있습니다.',
  unknownLeaveBody:
    '지금 이동하면 이 변경을 다시 보내지 않습니다. 저장되었는지 확인하려면 이 화면에서 ‘다시 저장’을 누르십시오.',
  refusedLeaveBody:
    '지금 이동하면 이 변경을 다시 보내지 않습니다. 저장되었는지 확인하려면 이 화면에서 ‘다시 불러오기’를 누르십시오.',
  drawing: '그리고 있는 획이나 도형을 마친 뒤 다시 시도하십시오.',
  maskIdle: '칠한 뒤 사진을 넘기거나 Ctrl+S를 누르면 저장합니다.',
  photoLoading: '사진을 불러오는 중…',
  photoFailed: '사진을 불러오지 못했습니다. 다시 불러온 뒤 확인하십시오.',
  photoRetry: '사진 다시 불러오기',
  noEmptySave: (n: number) =>
    `사진과 마스크가 준비되지 않아 ${num(n)}번 사진을 불량 없음으로 저장하지 않았습니다.`,
  checkPending: '사진과 마스크를 불러온 뒤 불량을 확인하십시오.',
  recoveryPending: '먼저 저장하지 않은 획을 복원하거나 버리십시오.',
  maskPaintedNoDefect:
    '칠한 영역이 있는 사진은 불량 없음으로 저장할 수 없습니다. 칠한 영역을 지우거나 저장하십시오.',
  leaveWarning: '저장하지 않은 변경이 있습니다.',
  unsavedBoxes: '저장하지 못한 박스가 있습니다.',
  unsavedEmpty: '불량 없음으로 저장하지 못한 사진이 있습니다.',
  retryEmptyBeforeTrain:
    '불량 없음으로 저장하지 못한 사진이 있습니다. ‘다시 저장’을 누른 뒤 학습으로 이동하십시오.',
  leaveBoxes:
    '지금 이동하면 저장하지 못한 변경이 사라집니다. 편집을 계속하려면 이 화면에서 ‘다시 저장’을 누르십시오.',
  keepEditing: '편집 계속',
  discardAndLeave: '변경을 버리고 이동',
  undo: '되돌리기',
  redo: '다시 실행',
} as const;

/** 박스 편집기 */
export const boxEditor = {
  help: '사진 위에서 끌어 박스를 그립니다. 박스를 끌어 옮기고 네 모서리 중 하나를 끌어 크기를 바꿉니다.',
  empty: "사진 위에서 끌어 박스를 그리거나, 불량이 없으면 '불량 없음'을 누르십시오.",
  emptyNoClass:
    "먼저 '불량 종류 추가'로 불량 종류를 만드십시오. 불량 종류가 있어야 사진 위에서 끌어 박스를 그릴 수 있습니다.",
  hidden: '박스와 초안을 숨겼습니다. O를 눌러 다시 표시한 뒤 편집하십시오.',
  rotatedTools: '회전 박스와 머리 방향',
  proposalFailure: '사전 박스를 불러오지 못했습니다. 다시 불러온 뒤 사진을 확인하십시오.',
  loadingProposals: '사전 박스를 불러오는 중…',
  previousReview: (photo: number, reason: string) =>
    `${num(photo)}번 사진의 사전 박스 검수 기록을 확인하십시오. ${reason}`,
  retryProposals: '사전 박스 다시 불러오기',
  otherDrafts: (count: number) => (count ? `별도 초안 ${num(count)}개 보기` : '별도 초안 도구'),
  draftsOnly: '별도 초안을 보고 있습니다. 사전 박스 검수와 직접 편집을 잠시 멈췄습니다.',
  returnToProposals: '사전 박스 검수로 돌아가기',
  noDefectBlocked: '확인 대기 중인 사전 박스를 먼저 채택하거나 제외하십시오.',
  hasBoxes: '박스가 있는 사진은 불량 없음으로 확인할 수 없습니다. 잘못 그린 박스만 삭제하십시오.',
} as const;

/** 사진 띠: 가상화, 미확인만, 번호로 가기 */
export const strip = {
  current: '현재',
  filter: '사진 보기',
  all: '전체',
  unreviewed: '미확인만',
  checked: '현재 사진 확인됨',
  changing: '현재 사진 수정 중',
  nextUnreviewed: '다음 미확인 사진',
  jump: '번호로 가기',
  jumpGo: '사진 열기',
  jumpHint: (total: number) => `1–${num(total)}`,
  jumpInvalid: (total: number) => `1부터 ${num(total)} 사이의 번호를 입력하십시오.`,
  jumpChanged: '사진 목록이 바뀌었습니다. 번호를 다시 확인하십시오.',
  jumpFailed: '사진 목록을 받지 못했습니다. 다시 시도하십시오.',
  loading: (loaded: number, total: number) =>
    `사진 목록을 받는 중 · ${num(loaded)} / ${num(total)}장`,
  loadFailed: (loaded: number, total: number) =>
    `사진 목록을 끝까지 받지 못했습니다. 최신 목록 ${num(loaded)} / ${num(total)}장`,
  retryList: '목록 다시 받기',
  noneUnreviewed: '확인하지 않은 사진이 없습니다.',
  remaining: (n: number) => `미확인 사진 ${num(n)}장`,
} as const;

/** 사전 박스 패널 (한 단추 + 접힘, 만든 뒤 한 줄) */
export const prelabelPanel = {
  startRecommended: (b: number) =>
    `사전 박스 만들기 (잘못된 박스 사진당 평균 ${num(b)}개 이하 · 권장)`,
  start: (b: number) => `사전 박스 만들기 (잘못된 박스 사진당 평균 ${num(b)}개 이하)`,
  other: '다른 개수 선택',
  none: '제안할 사진이 없습니다.',
  sameThreshold: '검증 결과가 같아 어느 개수를 선택해도 같은 기준을 사용합니다.',
  criteria: '초안 정확도 보기',
  excluded: (n: number) => `학습에 쓴 사진과 같은 사진 ${num(n)}장은 검증에서 제외했습니다.`,
  noTargets:
    '확인한 사진과 이미 박스가 있는 사진은 그대로 둡니다. 새 사진을 추가하면 사전 박스를 만들 수 있습니다.',
  loading: '사진을 모두 불러온 뒤 사전 박스를 만들 수 있습니다.',
  targets: (n: number) =>
    `프로젝트 전체에서 미확인이고 박스가 없는 사진 ${num(n)}장에 제안합니다. 채택한 박스만 이름표로 저장합니다.`,
  validation: (n: number) => `검증 사진 ${num(n)}장`,
  found: (total: number, n: number) => `불량 ${num(total)}개 중 ${num(n)}개 위치를 찾았습니다.`,
  fraction: (p: string) => `불량 위치를 찾은 비율 ${p}`,
  measured: (avg: string, median: number, p90: number) =>
    `잘못된 박스는 사진당 평균 ${avg}입니다. 제안 수 중앙값 ${num(median)}개 · 90% 지점 ${num(p90)}개`,
  varies: '새 사진의 결과는 다를 수 있습니다.',
  noProposals:
    '검증 사진에서 제안할 박스를 찾지 못했습니다. 직접 박스를 그려 확인한 뒤 다시 학습하십시오.',
  bar: (photos: number) =>
    `사진 ${num(photos)}장을 처리했습니다. 제안이 없는 사진도 직접 확인하십시오.`,
  barRemake: '다시 만들기',
  sideMore: '검수 기록',
  tag: '제안',
} as const;

/** 빈 검출 프로젝트: 박스가 있는 폴더 가져오기 (흐름 검토 문제 5) */
export const emptyDetection = {
  labeled: '박스가 있는 폴더 가져오기',
  labeledNote: '다른 도구에서 그린 박스가 있으면 다시 그리지 않고 가져옵니다.',
  maskFolder: '영역이 있는 폴더 가져오기',
  maskFolderNote: '다른 도구에서 칠한 영역을 미리 보고 가져옵니다.',
  skippedMasks:
    '영역 표시 파일은 제외했습니다. 도구 → 이름표 가져오기에서 같은 폴더를 고르면 아직 작업하지 않은 사진에 이름표를 추가할 수 있습니다.',
  /** 사진 올리기에 박스 파일이 섞여 들어와 건너뛴 때: 박스를 가져오는 길을 알린다 */
  skippedLabels:
    '박스가 적힌 파일(JSON·XML·TXT)은 사진 올리기로는 들어오지 않습니다. 도구 → 이름표 가져오기에서 같은 폴더를 골라 사진과 박스를 함께 가져오십시오. 아직 작업하지 않은 사진에 이름표만 추가할 수도 있습니다.',
} as const;

export const boxRecovery = {
  title: '이 브라우저에 저장을 확인하지 못한 박스 편집 내용이 있습니다.',
  changed:
    '이 사진의 박스가 다른 곳에서 바뀌었습니다. 최신 박스에 새로 그린 박스만 더할 수 있습니다.',
  preview: '복원한 박스를 확인한 뒤 저장하십시오.',
  restore: '그리던 박스 복원',
  save: '복원한 박스 저장',
  discard: '복구본 버리기',
};
