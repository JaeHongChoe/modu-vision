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
  reading: '저장된 초안을 서버에서 읽는 중입니다. 읽은 뒤에 고칠 수 있습니다.',
  unread: '저장된 초안을 서버에서 읽지 못했습니다. 읽기 전에는 고칠 수 없습니다.',
  readAgain: '다시 읽기',
  saved: (time: string) => `서버에 저장됨 · ${time}`,
  savedNote: '같은 계정으로 다른 PC에서 열어도 같은 영역과 규칙이 보입니다.',
  keptUntil: (day: string) =>
    `이 초안은 ${day}까지 보관됩니다. 내용을 바꾸면 그때부터 30일 동안 보관합니다.`,
  saving: '서버에 저장하는 중… 저장되기 전에 창을 닫으면 바꾼 내용이 사라집니다.',
  failed: '서버에 저장하지 못했습니다. 바꾼 내용은 이 창에만 있으며 창을 닫으면 사라집니다.',
  byItself: '자동으로 다시 시도합니다.',
  byHand: {
    failed: '로그인을 확인하지 못해 멈췄습니다. ‘다시 저장’을 누르십시오.',
    unread: '로그인을 확인하지 못해 멈췄습니다. ‘다시 읽기’를 누르십시오.',
  },
  rejected: (reason: string) =>
    `서버가 이 초안을 받지 않았습니다. ${reason} 바꾼 내용은 이 창에만 있으며 창을 닫으면 사라집니다.`,
  refused:
    '지금의 로그인으로는 이 프로젝트의 초안을 서버에 저장할 수 없습니다. 바꾼 내용은 이 창에만 있으며 창을 닫으면 사라집니다.',
  notHeld:
    '이 브라우저의 저장 공간을 쓸 수 없습니다. 서버에 저장되기 전에 이 창을 다시 불러와도 바꾼 내용이 사라집니다.',
  retry: '다시 저장',
  origin: {
    mine: {
      differs: '이 창의 초안과 서버의 초안이 다릅니다.',
      alone: '이 창에 저장하지 못한 초안이 있습니다. 서버에는 저장된 초안이 없습니다.',
      side: (n: number) => `이 창의 초안 (영역 ${num(n)}개)`,
      use: '이 창의 초안 사용',
    },
    old: {
      differs: '이전 버전이 이 브라우저에 남긴 초안이 있으며 서버의 초안과 다릅니다.',
      alone: '이전 버전이 이 브라우저에 남긴 초안이 있습니다. 서버에는 저장된 초안이 없습니다.',
      side: (n: number) => `이전 버전의 초안 (영역 ${num(n)}개)`,
      use: '이전 버전의 초안 사용',
    },
    copy: {
      differs: '닫힌 다른 창에서 저장하지 못한 초안이 있으며 서버의 초안과 다릅니다.',
      alone: '닫힌 다른 창에서 저장하지 못한 초안이 있습니다. 서버에는 저장된 초안이 없습니다.',
      side: (n: number) => `다른 창의 초안 (영역 ${num(n)}개)`,
      use: '다른 창의 초안 사용',
    },
  },
  expired: '서버의 초안은 보관 기한이 지나 지워졌습니다. 아무것도 저장하지 않았습니다.',
  gone: '앞서 보인 이전 버전의 초안은 다른 창에서 이미 처리했습니다.',
  differs: (parts: string[]) => `다른 부분: ${parts.join(', ')}.`,
  parts: {
    reference: '참조 사진',
    regions: '영역',
    rules: '규칙',
    answers: '정답',
    settings: '읽는 방식',
  },
  choose:
    '두 초안을 보고 사용할 초안을 선택하십시오. 선택하기 전에는 고칠 수 없고, 선택하지 않은 초안은 지워집니다.',
  chooseAlone: '이 초안을 사용하거나 버리십시오. 선택하기 전에는 고칠 수 없습니다.',
  changed: '그 사이 서버의 초안이 바뀌었습니다. 새로 읽은 내용을 확인한 뒤 다시 선택하십시오.',
  serverUnread: '서버의 초안을 새로 읽지 못했습니다. 다시 시도하십시오.',
  sides: '보이는 초안',
  server: (n: number) => `서버의 초안 (영역 ${num(n)}개)`,
  useServer: '서버의 초안 사용',
  discard: '버리기',
  closeUnanswered: '선택하지 않고 창을 닫으면 서버에 없는 초안은 사라집니다.',
  chooseFirst: '사용할 초안을 먼저 선택하십시오.',
  signingOut: '로그아웃하는 중에는 고칠 수 없습니다.',
  signOutTitle: '저장하지 못한 문자 읽기 초안이 있습니다',
  signOutHeld:
    '서버에 저장하지 못한 영역, 규칙, 정답이 이 창에 있습니다. 로그아웃한 뒤 이 창에서 같은 계정으로 다시 로그인하면 이어서 쓸 수 있습니다. 창을 닫으면 사라집니다.',
  signOutLost:
    '서버에 저장하지 못한 영역, 규칙, 정답이 이 창에 있습니다. 이 브라우저의 저장 공간을 쓸 수 없어 로그아웃하면 사라집니다.',
  signOutStay: '로그아웃하지 않기',
  signOutGo: '로그아웃',
} as const;

export const draftJobResume = {
  interrupted: '서버가 다시 시작되어 초안 작업이 멈췄습니다. 다시 시작하십시오.',
} as const;
