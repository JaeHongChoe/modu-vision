/**
 * 사진 화면의 추가 조건(이름표 상태·가져온 날짜·사람)과 일괄 작업(맡기기·제외·되돌리기·영구 삭제), 크게 보기의
 * 쪽 넘김, 가져오기 안내의 문구. 어조와 용어는 messages.ts의 용어집과 messages.organize.ts를 따른다.
 *
 * 이 영역의 용어 — 같은 것은 한 이름으로만 부른다.
 *   제외          ← 숨기기, 보관, 휴지통 (사진을 프로젝트에서 빼 두는 일. 학습·평가·사진 수에 들어가지 않고 되돌릴 수 있다)
 *   되돌리기       ← 복원, 복구 (제외한 사진을 프로젝트로 돌려놓는 일. 알림의 단추도 '되돌리기')
 *   영구 삭제      ← 완전 삭제 (제외한 사진의 파일까지 지우는 일. 되돌릴 수 없다)
 *   맡기기 / 맡은 사람 ← 할당, 배정, 담당자 (사진을 라벨러 한 사람에게 맡기는 일)
 *   확인한 사람    ← 라벨러, 작업자 (사진의 이름표나 박스를 확인한 사람)
 *   두 번째 확인한 사람 ← 검수자, 검토자 (두 번째 확인을 한 사람)
 *   가져온 날짜    ← 업로드 날짜, 등록일 (조건의 날짜 칸. 촬영일과 다르다)
 */

import { particle } from './domain/josa';

const n = (count: number) => count.toLocaleString('ko-KR');

export const photoWork = {
  format: {
    blocked: (count: number) =>
      `원본을 온전히 읽을 수 없는 사진 ${n(count)}장을 ‘사진과 이름표’에서 제외한 뒤 학습하십시오.`,
    title: (count: number) => `사진 ${n(count)}장의 형식을 바꿔야 합니다`,
    guide:
      '이전 버전에서 원본을 온전히 읽지 못한 사진입니다. 해당 사진을 제외하고, 형식을 바꾼 뒤 다시 추가하십시오. 제외한 사진과 이름표는 ‘도구’에서 되돌릴 수 있습니다.',
    manager: (count: number) =>
      `다른 사람이 등록한 사진 ${n(count)}장은 프로젝트 관리 권한이 있는 담당자에게 제외를 요청하십시오.`,
    denied: '사진을 등록한 사람이나 프로젝트 관리 권한이 있는 담당자에게 제외를 요청하십시오.',
    examples: (shown: number, count: number) =>
      shown === count
        ? '사진 이름과 조치 방법'
        : `사진 이름과 조치 방법 · ${n(count)}장 중 앞 ${n(shown)}장`,
    exclude: (count: number) => `형식 오류 사진 ${n(count)}장 제외`,
    batch: (count: number) => `한 번에 ${n(count)}장씩 제외할 수 있습니다.`,
    thumbnail: '형식 오류',
    reason: {
      unsupported_depth:
        '채널당 8비트를 초과합니다. 장비의 밝기 범위를 확인한 뒤 학습과 검사에 같은 기준으로 변환한 8비트 사진을 사용하십시오.',
      multiple_frames:
        '한 파일에 사진이 여러 장 있습니다. 모든 사진을 한 장씩 나누어 저장하십시오.',
    },
  },
  filter: {
    state: '이름표 상태',
    anyState: '이름표 상태 전체',
    states: {
      unlabeled: '이름표 없음',
      labeled: '이름표 있음',
      unreviewed: '확인 전',
      reviewed: '확인함',
      marked: '확인함 · 표시 있음',
      empty: '확인함 · 불량 없음',
    },
    added: '가져온 날짜',
    addedFrom: '가져온 날짜 시작',
    addedTo: '가져온 날짜 끝',
    reviewer: '확인한 사람',
    anyReviewer: '확인한 사람 전체',
    checker: '두 번째 확인한 사람',
    anyChecker: '두 번째 확인 전체',
    assignee: '맡은 사람',
    anyAssignee: '맡은 사람 전체',
    unassigned: '맡은 사람 없음',
    chip: {
      state: (label: string) => `이름표 상태: ${label}`,
      added: (from: string | null, to: string | null) =>
        `가져온 날짜 ${from ?? '처음'} ~ ${to ?? '마지막'}`,
      reviewer: (name: string) => `확인한 사람 ${name}`,
      checker: (name: string) => `두 번째 확인 ${name}`,
      assignee: (name: string) => `맡은 사람 ${name}`,
      unassigned: '맡은 사람 없음',
    },
    idle: '이름, 이름표 상태, 태그, LOT, 카메라, 촬영일로 사진을 찾을 수 있습니다. 가져온 날짜와 사람은 조건 더 보기에 있습니다.',
  },

  bulk: {
    progress: {
      info: (count: number) => `사진 ${n(count)}장의 정보를 저장하고 있습니다.`,
      assign: (count: number) => `사진 ${n(count)}장을 맡을 사람을 변경하고 있습니다.`,
      undoAssign: (count: number) => `사진 ${n(count)}장의 맡김을 되돌리고 있습니다.`,
      exclude: (count: number) => `사진 ${n(count)}장을 제외하고 있습니다.`,
      restore: (count: number) => `사진 ${n(count)}장을 되돌리고 있습니다.`,
      purge: (count: number) => `사진 ${n(count)}장을 영구 삭제하고 있습니다.`,
    },
    assign: '맡기기…',
    assignAria: (count: number) => `선택한 사진 ${n(count)}장을 라벨러에게 맡기기`,
    assignMatches: (count: number) => `맞는 사진 ${n(count)}장 맡기기…`,
    assignTitle: (count: number) => `사진 ${n(count)}장 맡기기`,
    assignLead: "고른 사람은 사진 화면의 '맡은 사람' 조건으로 이 사진들을 찾을 수 있습니다.",
    unassignLead:
      "맡김을 풀면 '맡은 사람 없음' 조건으로 찾을 수 있습니다. 이름표는 그대로 남습니다.",
    assignPerson: '맡을 사람',
    assignNone: '맡김 풀기',
    assignConfirm: '맡기기',
    assigned: (count: number, name: string) => `사진 ${n(count)}장을 ${name}에게 맡겼습니다.`,
    unassigned: (count: number) => `사진 ${n(count)}장의 맡김을 풀었습니다.`,
    assignFailed: '사진을 맡기지 못했습니다.',
    noPeople:
      '이 프로젝트에서 라벨링할 수 있는 사람이 없습니다. 프로젝트 설정에서 역할을 지정하십시오.',

    exclude: '제외',
    excludeAria: (count: number) => `선택한 사진 ${n(count)}장 제외`,
    excludeMatches: (count: number) => `맞는 사진 ${n(count)}장 제외…`,
    excludeTitle: (count: number) => `사진 ${n(count)}장을 제외하시겠습니까?`,
    excludeBody:
      '제외한 사진은 학습·평가·사진 수에 들어가지 않습니다. 파일과 이름표·박스·태그는 남으며 도구 → 제외한 사진에서 언제든 되돌릴 수 있습니다.',
    excludeConfirm: '제외',
    excluded: (count: number) => `사진 ${n(count)}장을 제외했습니다.`,
    excludeFailed: '사진을 제외하지 못했습니다.',
    /** 많은 사진을 한 번에 제외할 때 (조건에 맞는 사진 모두) */
    excludeTooMany: (max: number) =>
      `한 번에 ${n(max)}장까지 제외할 수 있습니다. 조건을 좁히십시오.`,

    undo: '되돌리기',
    undone: (count: number) => `사진 ${n(count)}장을 되돌렸습니다.`,
    undoFailed: '되돌리지 못했습니다. 도구 → 제외한 사진에서 다시 시도하십시오.',
    assignUndone: '맡김을 이전으로 되돌렸습니다.',
    assignUnchanged: '이미 지정한 상태입니다. 바뀐 사진이 없습니다.',
    assignUndoFailed: '맡김을 되돌리지 못했습니다. 현재 맡은 사람을 확인하십시오.',

    /** 영구 삭제 확인 창에 덧붙이는 안내 */
    removeHint:
      "나중에 다시 쓸 수 있는 사진이면 삭제 대신 '제외'를 쓰십시오. 제외는 되돌릴 수 있습니다.",
  },

  excluded: {
    menu: '제외한 사진',
    title: '제외한 사진',
    lead: '제외한 사진은 학습·평가·사진 수에 들어가지 않습니다. 되돌리면 이름표·박스·학습/검증 분할·태그가 제외하기 전과 같게 돌아옵니다.',
    empty: '제외한 사진이 없습니다.',
    count: (count: number) => `제외한 사진 ${n(count)}장`,
    by: (who: string | null, at: string | null) =>
      [at ? `${at} 제외` : null, who].filter(Boolean).join(' · '),
    noLabel: '이름표 없음',
    selectAll: '모두 고르기',
    clear: '고르기 해제',
    selected: (count: number) => `${n(count)}장 고름`,
    restore: '되돌리기',
    restored: (count: number) => `사진 ${n(count)}장을 되돌렸습니다.`,
    labelsAdded: (names: string[]) =>
      `제외한 동안 삭제된 이름표(불량 종류) ${names.join(', ')}${particle(names.at(-1) ?? '', '을/를')} 다시 만들었습니다.`,
    restoreFailed: '사진을 되돌리지 못했습니다.',
    purge: '영구 삭제…',
    purgeTitle: (count: number) => `제외한 사진 ${n(count)}장을 영구 삭제하시겠습니까?`,
    purgeBody: '사진 파일과 이름표·박스가 서버에서 영구적으로 삭제되며 되돌릴 수 없습니다.',
    purgeConfirm: '영구 삭제',
    purged: (count: number) => `사진 ${n(count)}장을 영구 삭제했습니다.`,
    purgeFailed: '사진을 영구 삭제하지 못했습니다.',
    more: '더 보기',
    cannotRestore: '본인이 등록한 사진만 되돌릴 수 있습니다.',
  },

  lightbox: {
    /** 크게 보기의 위치: 칸의 전체 수 기준 */
    loadingMore: '다음 사진을 불러오는 중…',
  },

  import: {
    /** 검출 프로젝트의 도구 메뉴: 폴더 안의 사진을 모두 가져온다 */
    pickFolder: '폴더에서 사진 가져오기',
    /** 양품/불량 프로젝트에 하위 폴더 없는 폴더를 넣었을 때 */
    loneFolder: (folder: string, count: number) =>
      `'${folder}' 폴더에 하위 폴더가 없어 사진 ${n(count)}장을 이름표 없이 가져왔습니다.`,
  },

  /** 이상 영역 프로젝트의 가져오기 미리 보기: 폴더 이름으로 알아본 양품·불량 */
  anomalyImport: {
    recognized: (good: number, defect: number, other: number) =>
      [
        `폴더 이름으로 양품 ${n(good)}장, 불량 ${n(defect)}장을 알아보았습니다. 가져오면 그대로 나누어 들어갑니다.`,
        other > 0 ? `다른 폴더나 폴더 밖의 사진 ${n(other)}장은 이름표 없이 들어옵니다.` : '',
      ]
        .filter(Boolean)
        .join(' '),
    split: '폴더대로 나누어 가져오기',
  },

  /** 다른 도구의 이름표 가져오기: 사진과 이름표의 짝 */
  labelMatch: {
    noneTitle: '이름표와 짝을 찾은 사진이 없습니다.',
    noneBody: (photos: number) =>
      `이대로 가져오면 사진 ${n(photos)}장이 박스·영역·이름표 없이 들어옵니다. 이름표 파일에 적힌 사진 이름이 고른 사진의 파일 이름과 같은지 확인하십시오. 경로가 달라도 파일 이름이 하나뿐이면 짝을 찾습니다.`,
    few: (matched: number, photos: number) =>
      `사진 ${n(photos)}장 중 ${n(matched)}장만 이름표와 짝을 찾았습니다. 나머지 ${n(photos - matched)}장은 이름표 없이 들어옵니다.`,
    importWithout: '이름표 없이 사진만 가져오기',
    /** 가져오기를 마친 뒤 첫 줄: 실제로 일어난 일 */
    done: (added: number, matched: number, reviewed: boolean) =>
      matched === 0
        ? `사진 ${n(added)}장을 이름표 없이 가져왔습니다. 이름표와 짝을 찾은 사진이 없었습니다.`
        : matched >= added
          ? reviewed
            ? `사진 ${n(added)}장을 확인한 이름표로 가져왔습니다.`
            : `사진 ${n(added)}장을 가져왔습니다. 아직 확인하지 않은 이름표이므로 사진마다 확인하십시오.`
          : `사진 ${n(added)}장을 가져왔습니다. 이름표가 들어간 사진 ${n(matched)}장${reviewed ? '(확인한 이름표)' : '(확인하지 않은 이름표)'}, 이름표 없이 들어온 사진 ${n(added - matched)}장입니다.`,
  },
} as const;
