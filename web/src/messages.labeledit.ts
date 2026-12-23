import { josa } from './domain/josa';
import { num } from './domain/num';
import type { KeyRow } from './messages.editor';

/**
 * 박스·영역 편집기에서 사진을 확인하는 일의 문구: 확인 완료, 확인 전으로 떠날 때의 안내, 키로 바꾸는 박스, 줄여 본 사진.
 * 용어는 messages.ts 머리의 용어 목록을 따른다.
 */
export const labelEdit = {
  confirm: '사진 확인 완료',
  prev: '이전 사진',
  next: '다음 사진',
  /** 이 사진의 지금 상태 */
  stateConfirmed: '확인됨',
  stateOpen: '확인 전',
  confirmedNone: '불량 없음으로 확인한 사진입니다.',

  /** 확인한 뒤 한 줄 */
  confirmedBoxes: (photo: number, boxes: number) =>
    `${num(photo)}번 사진을 박스 ${num(boxes)}개로 확인했습니다.`,
  confirmedAreas: (photo: number, kinds: readonly string[]) =>
    `${num(photo)}번 사진을 ${kinds.length ? `${kinds.join(', ')} ` : ''}영역으로 확인했습니다.`,

  /** 저장은 했지만 확인하지 않은 사진을 떠날 때. C는 화면에 열린 사진만 확인하므로 그 사진을 다시 열라고 한다. */
  leftBoxes: (photo: number, boxes: number) =>
    `${num(photo)}번 사진은 박스 ${num(boxes)}개가 저장되었고 확인 전입니다. 확인하려면 ${num(photo)}번 사진을 다시 열고 C를 누르십시오.`,
  leftAreas: (photo: number) =>
    `${num(photo)}번 사진은 영역이 저장되었고 확인 전입니다. 확인하려면 ${num(photo)}번 사진을 다시 열고 C를 누르십시오.`,
  openPhoto: (photo: number) => `${num(photo)}번 사진 열기`,

  /** 사진 띠: 박스나 영역이 있지만 확인 전인 사진 */
  areaFlag: '영역',
  openBoxesAria: (boxes: number) => `, 박스 ${num(boxes)}개, 확인 전`,
  openAreasAria: ', 영역 있음, 확인 전',

  /** 마지막 박스를 지워 확인이 풀린 때 */
  emptiedConfirmed: (photo: number) =>
    `${num(photo)}번 사진의 마지막 박스를 삭제해 확인 전으로 바꿨습니다. 불량이 없으면 불량 없음을 누르십시오.`,

  /** ‘+ 박스 추가’로 놓은, 아직 저장하지 않은 박스 */
  addedOpen:
    '추가한 박스는 아직 저장하지 않았습니다. 옮기거나 크기를 바꾸거나 Enter를 누르면 저장하고, Esc를 누르면 지웁니다.',
  addedFirst: '추가한 박스를 Enter로 저장하거나 Esc로 지운 뒤 확인하십시오.',
  addedDropped: '저장하지 않은 추가 박스를 지웠습니다.',
  addedAria: (cls: string) =>
    `${cls} 박스, 아직 저장하지 않음. 화살표 키로 옮기고 Enter로 저장, Esc로 지우기`,

  /** 키로 바꾸는 박스 */
  classChanged: (box: number, cls: string) =>
    `${num(box)}번 박스의 종류를 ${josa(cls, '으로/로')} 바꿨습니다.`,
  /** 방금 그린 박스가 골라져 있을 때 번호 키를 누르면: 키는 다음 박스의 종류만 정했다 */
  classNext: (cls: string, box: number, kept: string) =>
    `다음 박스의 종류는 '${cls}'입니다. 방금 그린 ${num(box)}번 박스는 '${kept}' 그대로입니다.`,
  pickFirst: (box: number) =>
    `키로 ${num(box)}번 박스를 바꾸려면 먼저 그 박스나 목록의 줄을 클릭하십시오.`,
  unpickedAria: (cls: string) => `${cls} 박스. 키로 바꾸려면 Enter로 선택`,

  /** 칠한 영역이 있는 사진에서 불량 없음을 누르면 거절한다 */
  hasAreas: (n: number) =>
    `이 사진에는 칠한 영역이 ${num(n)}곳 있어 불량 없음으로 저장할 수 없습니다. 잘못 칠한 영역만 지우십시오.`,

  /** 줄여 본 사진을 불량 없음으로 확인할 때 (percent는 사진 도구 막대의 배율 표기) */
  reduced: (percent: string) =>
    `사진을 ${percent}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.`,
  toFull: '100%로 보기',

  exportUnreviewed:
    '확인하지 않은 사진은 내보낼 수 없습니다. 사진 확인을 완료하거나 불량 없음으로 확인한 뒤 내려받으십시오.',
} as const;

/** 단축키 목록의 줄 */
export const labelEditKeys = {
  confirm: ['C', '박스가 있는 사진을 확인 완료하고 다음 사진'] as KeyRow,
  confirmMask: ['C', '칠한 영역을 저장하고 확인 완료한 뒤 다음 사진'] as KeyRow,
  classes: ['1–9', '종류 선택 (클릭해 고른 박스가 있으면 그 박스의 종류를 바꿉니다)'] as KeyRow,
  added: ['Enter  /  Esc', '‘+ 박스 추가’로 놓은 박스를 저장 / 지우기'] as KeyRow,
  save: ['Ctrl+S', '지금 저장 (확인 상태는 바뀌지 않습니다)'] as KeyRow,
} as const;
