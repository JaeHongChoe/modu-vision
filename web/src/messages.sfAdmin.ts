/**
 * 관리하는 사람의 화면(운영 현황의 오늘 검사, 결정 기록, 사람과 역할, 관리 요약, 라인 연동)의 문구.
 * 용어는 messages.ts의 용어집을 따른다. 사용자 이름·파일 이름은 인자로만 받는다.
 */

import { ro } from './messages.access';

/** 운영 현황 → 오늘 검사: 두 수가 각각 무엇을 세는지 */
export const todayFigures = {
  operating: '운영 검사',
  trial: '비운영 검사',
  apart: '비운영 검사는 합격, 불합격 등 다른 수에 넣지 않습니다.',
} as const;

/** 결정 기록: 기간·검색·판정을 한 칸에서 고르고 파일로 받는다 */
export const records = {
  title: '조회 기간과 검색',
  verdict: '판정',
  verdictAll: '전체',
  /** 모델이 판정하지 않은 사진. 다른 화면에서 이 조건으로 넘어온 때에만 고를 수 있다 */
  verdictSkipped: '건너뜀',
  searchHelp: '검색 안내',
  exportStarted: '내려받기를 시작했습니다.',
  exportToast: (name: string, count: number | null) =>
    `내려받기를 시작했습니다. ${name}` +
    (count === null ? '' : ` (${count.toLocaleString('ko-KR')}건)`),
} as const;

/** 프로젝트 설정 → 사람과 역할: 역할을 바꾼 결과와 되돌리기를 그 사람의 줄에 보인다 */
export const roleChange = {
  saving: '저장하는 중…',
  saved: (name: string, role: string, time: string) =>
    `${name}의 역할을 ${ro(role)} 바꿨습니다 · ${time}`,
  savedDefault: (name: string, role: string, time: string) =>
    `${name}에게 팀 전체 기본 역할(${role})을 적용합니다 · ${time}`,
  undo: '되돌리기',
  undoLabel: (name: string) => `${name}의 역할 변경 되돌리기`,
  undone: (name: string, role: string, time: string) =>
    `${name}의 역할을 ${ro(role)} 되돌렸습니다 · ${time}`,
  undoneDefault: (name: string, role: string, time: string) =>
    `${name}의 역할을 팀 전체 기본 역할(${role})로 되돌렸습니다 · ${time}`,
  undoFailed: (reason: string) => `역할을 되돌리지 못했습니다. ${reason}`,
} as const;

/** 운영 현황에서 관리 요약의 할 일이 여는 칸의 이름 (읽기 프로그램) */
export const overviewAnchors = { notices: '확인할 운영 알림' } as const;

/** 라인 연동: 자주 쓰지 않는 예제는 접어 둔다 */
export const lineExample = { fold: '예제 프로그램과 호출 규칙 보기' } as const;
