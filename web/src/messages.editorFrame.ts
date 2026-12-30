/**
 * 라벨 편집기의 배치(접히는 옆 칸)와 여러 단계 되돌리기, 저장하지 않은 획 복구, 초안 작업 이어 보기 문구.
 * 용어는 messages.ts 머리말의 용어집을 따른다.
 */
import { num } from './domain/num';

export const editorFrame = {
  undo: '되돌리기',
  redo: '다시 실행',
  undoTitle: (n: number) =>
    n > 0 ? `되돌리기 (Ctrl+Z) · ${n}단계 남음` : '되돌릴 작업이 없습니다',
  redoTitle: (n: number) =>
    n > 0 ? `다시 실행 (Ctrl+Shift+Z) · ${n}단계 남음` : '다시 실행할 작업이 없습니다',
  historyGroup: '편집 기록',
  stripCollapse: '사진 목록 접기',
  stripExpand: '사진 목록 펼치기',
  sideCollapse: '편집 칸 접기',
  sideExpand: '편집 칸 펼치기',
  railClasses: '불량 종류',
  railClass: (n: number, cls: string) => `${n}. ${cls}`,
} as const;

export const maskRecovery = {
  leaving: (n: number) => `저장하지 않은 마스크가 있습니다 (${n}획)`,
  leaveBody:
    '서버에 저장하려면 ‘편집 계속’을 선택한 뒤 ‘저장’을 누르십시오. 이 브라우저에서 같은 계정으로 사진을 다시 열면 복구본을 사용할 수 있습니다. 서버에 저장하기 전에는 학습에 반영되지 않습니다.',
  keepAndLeave: '복구본 남기고 이동',
  keepFailed:
    '이 브라우저에서 복구본을 확인하지 못했습니다. 변경 사항을 저장하거나 되돌린 뒤 이동하십시오.',
  wait: '저장을 마친 뒤 이동하십시오.',
  title: '저장하지 않은 획이 남아 있습니다',
  more: (n: number) =>
    `사진 ${n.toLocaleString('ko-KR')}장에 남은 획은 복원하고 저장하기 전에는 학습에 반영되지 않습니다.`,
  open: '복구할 사진 열기',
  body: (n: number, time: string) =>
    `${time}에 칠한 획 ${n}개가 이 브라우저에 남아 있습니다. 복원하면 지금 영역 위에 다시 놓이며, 저장해야 서버에 기록됩니다.`,
  changed:
    '그 뒤에 다른 곳에서 이 사진의 영역이 바뀌었습니다. 복원한 획은 바뀐 영역 위에 놓입니다.',
  restore: '획 복원',
  discard: '버리기',
  restored: (n: number) => `저장하지 않은 획 ${n}개를 복원했습니다. 저장하십시오.`,
  discarding: '버리는 중…',
  discarded: '남아 있던 획을 버렸습니다.',
  discardFailed: '복구본이 남아 있습니다. 다른 창에서 작업 중인지 확인한 뒤 다시 시도하십시오.',
} as const;

export const readingDraftSync = {
  saved: (time: string) => `서버에 저장됨 · ${time}`,
  savedNote: '같은 계정으로 다른 PC에서 열어도 같은 영역과 규칙이 보입니다.',
  saving: '서버에 저장하는 중…',
  failed: '서버에 저장하지 못했습니다. 이 브라우저에는 남아 있습니다.',
  retry: '다시 저장',
  lost: '서버와 이 브라우저에 모두 저장하지 못했습니다. 이 화면을 떠나면 바꾼 내용이 사라집니다.',
  choose: (mine: number, server: number) =>
    `저장하지 못한 변경이 있고 서버의 초안과 다릅니다. 영역은 이 화면에 ${num(mine)}개, 서버에 ${num(server)}개입니다. 사용할 초안을 선택하십시오. 선택하지 않은 초안은 지워집니다.`,
  chooseLost:
    '이 브라우저에는 저장하지 못했습니다. 선택하기 전에 이 화면을 떠나면 바꾼 내용이 사라집니다.',
  useMine: '이 화면의 초안 사용',
  useServer: '서버의 초안 사용',
  moved: '이 브라우저에만 있던 영역과 규칙을 서버에 옮겼습니다.',
} as const;

export const draftJobResume = {
  interrupted: '서버가 다시 시작되어 초안 작업이 멈췄습니다. 다시 시작하십시오.',
} as const;
