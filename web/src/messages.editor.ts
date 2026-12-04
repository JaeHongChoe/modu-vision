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
  proposalConfirm: ['C', '사전 박스를 모두 정한 사진의 확인 완료'] as KeyRow,
  maskTools: ['B  E  P  R  H', '브러시 · 지우개 · 다각형 · 사각형 · 이동'] as KeyRow,
  maskBrush: [',  .', '브러시 크기 줄이기·늘리기'] as KeyRow,
  maskZoom: ['+  −  0', '확대 · 축소 · 맞춤'] as KeyRow,
  maskCursor: ['화살표 · Space · Enter', '십자 표시 옮기기 · 찍기 · 다각형 닫기'] as KeyRow,
  maskSave: ['Ctrl+S', '지금 저장'] as KeyRow,
  lightboxHelp: '← → 또는 [ ] 이전·다음 사진 · Esc 닫기',
} as const;

/** 저장 상태 (편집기 셋이 같은 "자동 저장 + 상태 글자"를 쓴다) */
export const saveState = {
  idle: '변경하면 자동으로 저장합니다.',
  pending: '변경을 저장합니다…',
  saving: '저장 중…',
  saved: (time: string) => `저장됨 · ${time}`,
  failed: (file: string, reason: string) => `${file}: ${reason}`,
  retry: '다시 저장',
  maskIdle: '칠한 뒤 사진을 넘기거나 Ctrl+S를 누르면 저장합니다.',
  maskPaintedNoDefect:
    '칠한 영역이 있는 사진은 불량 없음으로 저장할 수 없습니다. 칠한 영역을 지우거나 저장하십시오.',
  /** 읽을 영역은 서버에 초안 저장이 없어 이 브라우저에만 남는다 */
  browserOnly: (time: string) => `이 브라우저에만 저장됨 · ${time}`,
  browserOnlyNote: '다른 PC나 브라우저에서는 보이지 않습니다. 리더를 만들면 서버에 기록됩니다.',
  leaveWarning: '저장하지 않은 변경이 있습니다.',
  undo: '되돌리기',
  redo: '다시 실행',
} as const;

/** 박스 편집기 */
export const boxEditor = {
  help: '사진 위에서 끌어 박스를 그립니다. 박스를 끌어 옮기고 네 모서리 중 하나를 끌어 크기를 바꿉니다.',
  empty: "사진 위에서 끌어 박스를 그리거나, 불량이 없으면 '불량 없음'을 누르십시오.",
  hidden: '박스를 숨겼습니다. O를 누르면 다시 보입니다.',
  rotatedTools: '회전 박스와 머리 방향',
  noDefectBlocked: '확인 대기 중인 사전 박스를 먼저 채택하거나 제외하십시오.',
} as const;

/** 사진 띠: 가상화, 미확인만, 번호로 가기 */
export const strip = {
  filter: '사진 보기',
  all: '전체',
  unreviewed: '미확인만',
  jump: '번호로 가기',
  jumpGo: '이동',
  jumpHint: (total: number) => `1–${total}`,
  jumpInvalid: (total: number) => `1부터 ${total} 사이의 번호를 입력하십시오.`,
  jumpNotLoaded: (n: number, loaded: number) =>
    `${n}번 사진은 아직 받는 중입니다 (지금 ${loaded}장까지 받음). 잠시 뒤 다시 누르십시오.`,
  loading: (loaded: number, total: number) => `사진 목록을 받는 중 · ${loaded} / ${total}장`,
  noneUnreviewed: '확인하지 않은 사진이 없습니다.',
} as const;

/** 사전 박스 패널 (한 단추 + 접힘, 만든 뒤 한 줄) */
export const prelabelPanel = {
  startRecommended: (b: number) => `사전 박스 만들기 (잘못된 박스 사진당 ${b}개 이하 · 권장)`,
  start: (b: number) => `사전 박스 만들기 (잘못된 박스 사진당 ${b}개 이하)`,
  other: '다른 개수 선택',
  found: (n: number) =>
    `검증 사진에서 결함 10개 중 약 ${n}개를 미리 찾았습니다. 새 사진은 다를 수 있습니다.`,
  noneFound: '이 개수로는 검증 사진에서 미리 찾은 결함이 없습니다.',
  bar: (photos: number) => `사전 박스: 사진 ${photos}장에 만들었습니다. 사진을 열어 확인하십시오.`,
  barRemake: '다시 만들기',
  sideMore: '검수 기록',
  tag: '제안',
} as const;

/** 빈 검출 프로젝트: 박스가 있는 폴더 가져오기 (흐름 검토 문제 5) */
export const emptyDetection = {
  labeled: '박스가 있는 폴더 가져오기',
  labeledNote: '다른 도구에서 그린 박스가 있으면 다시 그리지 않고 가져옵니다.',
} as const;
