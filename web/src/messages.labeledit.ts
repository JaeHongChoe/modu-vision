import { josa, particle } from './domain/josa';
import { num } from './domain/num';
import { CLAIM_MINUTES } from './api/projectAccess';
import type { KeyRow } from './messages.editor';

/** 그린 것을 받지 않은 이유 ("3번 사진…"에 이어 쓴다). 기다리면 풀리는 것만 있다. */
const EARLY = {
  photo: '을 불러오는',
  prelabel: '의 사전 박스를 불러오는',
  proposal: '에서 제안을 만드는',
  saving: '에서 앞 작업을 저장하는',
  export: '에서 파일을 내보내는',
};
export type EarlyCause = keyof typeof EARLY;
/** 편집 칸이 접혀 있어 이유가 보이지 않는 때 끈 것을 받지 않은 이유 */
export type FoldedCause = 'editing' | 'failed';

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
  confirmedAria: ', 확인됨',
  confirmedNone: '불량 없음으로 확인한 사진입니다.',

  /** 사진을 불러오는 동안 확인하는 키나 단추를 누른 때 */
  loading: '사진을 불러오는 중입니다. 사진이 나온 뒤 다시 누르십시오.',
  /** 사진이 나온 직후의 누름이나, 앞 사진을 확인한 두 번 클릭의 둘째 클릭 */
  tooSoon: '사진이 방금 바뀌어 이 누름은 세지 않았습니다. 사진을 본 뒤 다시 누르십시오.',
  /** 다른 사람이 바꾼 박스나 영역을 다시 불러온 직후의 누름 */
  marksTooSoon: {
    suggestion: '제안이 방금 바뀌어 이 누름은 세지 않았습니다. 제안을 본 뒤 다시 누르십시오.',
    label: '이름표가 방금 바뀌어 이 누름은 세지 않았습니다. 이름표를 본 뒤 다시 누르십시오.',
    boxes: '박스가 방금 바뀌어 이 누름은 세지 않았습니다. 박스를 본 뒤 다시 누르십시오.',
    areas: '영역이 방금 바뀌어 이 누름은 세지 않았습니다. 영역을 본 뒤 다시 누르십시오.',
  },

  /** 확인한 사진이 고친 뒤 확인 전으로 돌아간 때 */
  reopened: (photo: number) =>
    `${num(photo)}번 사진이 확인 전으로 바뀌었습니다. 내용을 보고 다시 확인하십시오.`,
  reopenedByDraft: (photo: number) =>
    `초안을 채택해 ${num(photo)}번 사진이 확인 전으로 바뀌었습니다. 내용을 보고 다시 확인하십시오.`,
  reopenedByAssist: (photo: number) =>
    `제안을 채택해 ${num(photo)}번 사진이 확인 전으로 바뀌었습니다. 내용을 보고 다시 확인하십시오.`,

  /** 영역 편집기의 도형 */
  secondCorner: '맞은편 꼭짓점을 누르십시오. Esc를 누르면 취소합니다.',
  outlineDropped: '마치지 않은 도형을 지웠습니다. 되돌리기를 누르면 이어서 그릴 수 있습니다.',
  tooSmallArea: '화면에서 너무 짧게 끌어 영역을 그리지 않았습니다. 사진을 확대한 뒤 그리십시오.',
  tooSmallBox:
    '화면에서 3픽셀보다 짧게 끌어 박스를 그리지 않았습니다. 사진을 확대한 뒤 그리십시오.',

  /** 종류 목록에서 없어진 종류의 박스. 서버가 저장을 거절했고, 박스는 화면에 남는다. */
  kindRenamed: (from: string, to: string, boxes: number) =>
    `종류 '${from}'의 이름이 '${to}'${particle(to, '으로/로')} 바뀌어, 저장하지 않은 박스 ${num(boxes)}개도 새 이름으로 바꿨습니다.`,
  kindGone: (gone: readonly { cls: string; count: number }[]) =>
    gone
      .map(
        ({ cls, count }) =>
          `박스 ${num(count)}개의 종류 '${cls}'${particle(cls, '이/가')} 목록에 없어 사진의 변경을 저장하지 못했습니다.`,
      )
      .join(' '),
  kindLikely: (from: string, to: string) =>
    `'${from}'의 이름이 '${to}'${particle(to, '으로/로')} 바뀐 것으로 보입니다.`,
  kindAsk: '박스는 그대로 있습니다. 이 박스의 종류를 고르십시오.',
  kindNone: '박스는 그대로 있습니다. 먼저 불량 종류를 추가하십시오.',
  kindPick: (cls: string) => `'${cls}' 박스에 정할 종류`,
  kindChoose: '종류 선택',
  kindApply: '이 종류로 저장',
  kindFirst: '종류가 목록에 없는 박스가 있습니다. 그 박스의 종류를 고른 뒤 확인하십시오.',
  /** 받지 않는 동안 그린 것. 확인을 누를 때까지 보인다. */
  drawnEarly: (photo: number, cause: EarlyCause, area: boolean) =>
    `${num(photo)}번 사진${EARLY[cause]} 동안 ${area ? '그린 영역은' : '그리거나 옮긴 박스는'} 반영하지 않았습니다. 다시 하십시오.`,
  /** 그 앞에 버렸고 아직 확인하지 않은 사진. 많으면 번호 몇 개와 나머지 장수를 적는다. */
  drawnEarlier: (photos: readonly number[], more: number) =>
    `앞서 ${
      photos.length + more === 1
        ? `${num(photos[0])}번 사진`
        : `사진 ${num(photos.length + more)}장(${photos.map(num).join(', ')}번${more ? ` 외 ${num(more)}장` : ''})`
    }에 표시한 것도 반영하지 않았습니다.`,
  foldedDrag: {
    editing:
      '사전 박스를 수정하는 중에는 다른 박스를 그리거나 옮길 수 없습니다. Enter로 채택하거나 Esc로 취소한 뒤 하십시오.',
    failed:
      '사전 박스를 불러오지 못해 박스를 그리거나 옮길 수 없습니다. 편집 칸을 펼쳐 다시 불러오십시오.',
  } satisfies Record<FoldedCause, string>,
  /** 다른 사람이 바꾼 사진에서, 이미 저장된 박스를 고치거나 지운 것을 서버의 박스로 되돌린 때. 확인을 누를 때까지 보인다. */
  storedDropped:
    '그 사이 다른 사람이 이 사진을 바꿔, 저장된 박스를 고친 내용은 반영하지 않았습니다.',
  kindBeforeTrain:
    '종류가 목록에 없어 저장하지 못한 박스가 있습니다. 종류를 고른 뒤 학습으로 이동하십시오.',
  boxesKept:
    '종류가 목록에 없어 저장하지 못한 박스를 이 브라우저에 남겼습니다. 그 사진을 다시 열고 종류를 고르십시오.',

  /** 맡은 확인이 끝난 뒤의 막대: 까닭 하나와 다음 대기 사진 */
  claimDone: '이 사진의 확인이 끝났습니다.',
  claimOpen: `이 사진의 배정이 풀렸습니다. 맡은 지 ${CLAIM_MINUTES}분이 지나면 자동으로 풀립니다.`,
  claimTaken: '다른 사람이 이 사진을 맡았습니다.',
  claimNext: '다음 대기 사진 열기',

  /** 축 정렬 박스와 회전 박스가 섞인 프로젝트 */
  mixedShapes: (axis: number, rotated: number) =>
    `축 정렬 박스 ${num(axis)}개와 회전 박스 ${num(rotated)}개가 섞여 있습니다. 섞인 채로는 회전 박스 모델을 학습할 수 없습니다.`,

  /** 박스 안에서 끌기 시작한 때 (편집기를 연 뒤 한 번) */
  drawOver:
    '박스 안에서 끌면 그 박스를 옮깁니다. 겹친 자리에 새 박스를 그리려면 Shift를 누른 채 끄십시오.',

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
  boxes: (n: number) => `박스 ${num(n)}개`,
  maskPainted: '마스크에 칠한 영역 있음',
  maskEmpty: '마스크에 칠한 영역 없음',
  pair: '이 쌍 확인',
  review: (n: number) => `중복 확인 · ${num(n)}쌍`,
  compareCopies:
    '프로젝트 전체의 중복 사진입니다. 두 사진의 확인 상태와 저장한 내용을 대조하십시오.',
  noTransfer: '제외한 사진의 박스나 마스크는 남은 사진으로 옮겨지지 않습니다.',
  cannotExclude: '사진을 등록한 사람이나 프로젝트 담당자에게 제외를 요청하십시오.',
  excludeOne: (name: string) => `‘${name}’ 제외`,
  remaining: (n: number, total: number) => `같은 사진 ${num(total)}장 중 ${num(n)}장이 남았습니다.`,
  noneLeft: '남은 사진이 0장입니다. ‘제외한 사진’에서 되돌리기를 선택하십시오.',
  remainingUnknown: '남은 사진 수를 확인하지 못했습니다.',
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
  reduced: (percent: string, target: string) =>
    target !== '100%'
      ? `현재 배율은 ${percent}입니다. 작은 불량을 확인하려면 ${target}로 보십시오. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.`
      : `사진을 ${percent}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 100%로 보십시오. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.`,
  toScale: (target: string) => `${target}로 보기`,
  /** 필요한 배율로 열렸으나 화면이 아직 다 표시하지 못해 본 것으로 세지 않은 사진 */
  notShownYet: '사진을 아직 다 표시하지 못했습니다. 표시가 끝난 뒤 다시 누르십시오.',
  /** 전체를 보고 있으나 화면이 본 것으로 세지 못한 사진. 배율로 풀 수 없으므로 배율을 권하지 않는다. */
  originalLate:
    '이 사진의 원본을 아직 받지 못했습니다. 지금 보이는 사진에서는 작은 불량이 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
  originalLost:
    '이 사진의 원본을 받지 못했습니다. 지금 보이는 사진에서는 작은 불량이 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
  nothingSharper:
    '이 사진은 지금 보이는 것보다 선명한 사진이 없습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
  notCounted:
    '사진이 모두 표시되었는지 확인하지 못했습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
  sizeUnknown:
    '이 사진의 원본 크기를 알 수 없어, 작은 불량이 보이는 배율인지 확인할 수 없습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
  /** 앞 사진에서 이어진 배율로 열려 사진의 일부만 보고 있을 때 */
  partial:
    '사진의 일부만 보고 있습니다. 보이지 않는 곳에 불량이 있을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
  toWhole: '사진 전체 보기',

  exportUnreviewed:
    '확인하지 않은 사진은 내보낼 수 없습니다. 사진 확인을 완료하거나 불량 없음으로 확인한 뒤 내려받으십시오.',
} as const;

/** 단축키 목록의 줄 */
export const labelEditKeys = {
  confirm: ['C', '박스가 있는 사진을 확인 완료하고 다음 사진'] as KeyRow,
  confirmProposals: ['C', '사전 박스를 모두 정한 사진을 확인 완료하고 다음 사진'] as KeyRow,
  confirmMask: ['C', '칠한 영역을 저장하고 확인 완료한 뒤 다음 사진'] as KeyRow,
  classes: ['1–9', '종류 선택 (클릭해 고른 박스가 있으면 그 박스의 종류를 바꿉니다)'] as KeyRow,
  over: ['Shift+끌기', '다른 박스 안에서도 새 박스 그리기'] as KeyRow,
  added: ['Enter  /  Esc', '‘+ 박스 추가’로 놓은 박스를 저장 / 지우기'] as KeyRow,
  save: ['Ctrl+S', '지금 저장 (확인 상태는 바뀌지 않습니다)'] as KeyRow,
} as const;
