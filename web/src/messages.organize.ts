/**
 * 자료 정리(사진 이름 검색·태그·촬영 정보 필터·저장한 시점)의 문구. 어조와 용어는 messages.ts의 용어집을 따른다.
 *
 * 이 영역의 용어 — 같은 것은 한 이름으로만 부른다.
 *   태그          ← 라벨, 꼬리표, 표식 (사진에 붙이는 자유 문구. 이름표·불량 종류와 다르며 학습에 쓰이지 않는다)
 *   촬영 정보      ← 메타데이터, 속성 (LOT · 카메라 · 촬영 일시 세 가지)
 *   촬영 일시      ← 촬영 시간, 촬영 날짜 (필터의 날짜 칸만 `촬영일`)
 *   저장한 시점        ← 버전, 데이터셋 버전 (사진 목록·이름표·박스·나눔·태그·촬영 정보를 이름 붙여 남긴 기록)
 *   가져온 묶음    ← 업로드, 배치 (사진 추가 한 번에 들어온 사진들)
 *   조건          ← 필터 (화면 문장). 단추는 `조건 지우기`
 */

import { particle } from './domain/josa';

const n = (count: number) => count.toLocaleString('ko-KR');

export const organize = {
  bar: {
    region: '자료 정리',
    /** 박스·마스크 편집기의 머리글 단추: 자료 정리 막대를 편다 */
    find: '사진 찾기',
    finishEditing:
      '편집을 마친 뒤 사진 찾기와 자료 정리를 계속할 수 있습니다. 변경 사항을 저장하거나 되돌리십시오.',
    search: '사진 이름 검색',
    searchPlaceholder: '사진 이름 일부',
    tag: '태그',
    anyTag: '태그 전체',
    untagged: '태그 없음',
    lot: 'LOT',
    anyLot: 'LOT 전체',
    camera: '카메라',
    anyCamera: '카메라 전체',
    takenFrom: '촬영일 시작',
    takenTo: '촬영일 끝',
    takenRange: '촬영일',
    dayPlaceholder: 'yyyy-mm-dd',
    chooseDay: (field: string) => `${field} 달력 열기`,
    invalidDay: (field: string) =>
      `‘${field}’에 올바른 날짜를 yyyy-mm-dd 형식으로 입력하거나 칸을 비우십시오.`,
    reversedDays: (range: string) =>
      `${range}의 시작일이 종료일보다 늦습니다. 날짜를 확인하십시오.`,
    more: '조건 더 보기',
    less: '조건 접기',
    missing: '촬영 정보 없음',
    anyMissing: '빠진 정보 무관',
    missingOption: { lot: 'LOT 없음', camera: '카메라 없음', taken: '촬영 일시 없음' },
    batch: '가져온 묶음',
    anyBatch: '가져온 묶음 전체',
    batchOption: (at: string | null, count: number) =>
      at ? `${at} 가져옴 · ${n(count)}장` : `가져온 시각 모름 · ${n(count)}장`,
    snapshot: '저장한 시점과 비교',
    anySnapshot: '비교 안 함',
    scope: '비교 방식',
    scopes: {
      in: '저장한 시점에 있던 사진',
      added: '추가된 사진',
      changed: '이름표 수정',
      infoChanged: '태그·촬영 정보만 변경',
    },
    clear: '조건 지우기',
    removeChip: (what: string) => `${what} 조건 빼기`,
    result: (matched: number, total: number) =>
      `조건에 맞는 사진 ${n(matched)}장 · 전체 ${n(total)}장`,
    searching: '찾는 중…',
    loadingPhotos: (loaded: number, matched: number) =>
      `맞는 사진을 받는 중입니다 (${n(loaded)}/${n(matched)}장).`,
    stillLoading: '사진 목록을 아직 받는 중이므로 편집기에 보이는 사진이 늘어날 수 있습니다.',
    noMatch: '조건에 맞는 사진이 없습니다. 조건을 줄이거나 지우십시오.',
    filteredNote:
      '조건에 맞는 사진만 보입니다. 검색 조건은 학습·검증·시험에 사용할 사진을 바꾸지 않습니다.',
    failed: '조건에 맞는 사진을 찾지 못했습니다.',
    selectionChanged:
      '선택한 사진이 달라져 변경하지 않았습니다. 사진 목록을 확인한 뒤 다시 시도하십시오.',
    updateServer: '조건에 맞는 사진에 일괄 작업을 하려면 서버를 업데이트하십시오.',
    editMatches: (count: number) => `맞는 사진 ${n(count)}장에 태그·정보 지정…`,
    chip: {
      q: (q: string) => `이름에 “${q}”`,
      tag: (t: string) => `태그 ${t}`,
      untagged: '태그 없음',
      lot: (v: string) => `LOT ${v}`,
      camera: (v: string) => `카메라 ${v}`,
      taken: (from: string | null, to: string | null) =>
        `촬영일 ${from ?? '처음'} ~ ${to ?? '마지막'}`,
      leftOut: '독립 시험 불량으로 세지 않은 사진',
      batch: (label: string) => `가져온 묶음 ${label}`,
      snapshot: (name: string, scope: string) => `${name}: ${scope}`,
    },
  },

  info: {
    open: '태그·정보…',
    openAria: (count: number) => `선택한 사진 ${n(count)}장의 태그와 촬영 정보 지정`,
    title: '태그와 촬영 정보',
    targetSelected: (count: number) => `선택한 사진 ${n(count)}장`,
    targetMatches: (count: number) => `조건에 맞는 사진 ${n(count)}장`,
    targetOne: '지금 사진 1장',
    lead: '태그와 촬영 정보는 사진을 찾고 나누는 데만 쓰이며 학습과 판정에는 쓰이지 않습니다.',
    loading: '지금 값을 불러오는 중…',
    loadFailed: '태그와 촬영 정보를 불러오지 못했습니다. 연결 상태를 확인하고 다시 시도하십시오.',
    selectionChanged:
      '선택한 사진이 달라져 변경하지 않았습니다. 이 창을 닫고 사진 목록을 확인한 뒤 다시 시도하십시오.',
    tagsNow: '붙어 있는 태그',
    noTags: '붙어 있는 태그가 없습니다.',
    tagCount: (tag: string, count: number) => `${tag} · ${n(count)}장`,
    removeTag: (tag: string) => `${tag} 떼기`,
    keepTag: (tag: string) => `${tag} 떼지 않기`,
    willRemove: '뗄 태그',
    addTag: '붙일 태그',
    addTagPlaceholder: '예: 긁힘 의심',
    addTagButton: '추가',
    addTagHint: '쉼표(,), 세미콜론(;), 세로선(|) 없이 40자 이내로 입력합니다.',
    tagInvalid: '태그는 1~40자로 입력하고 쉼표(,), 세미콜론(;), 세로선(|)은 쓰지 마십시오.',
    dropAdd: (tag: string) => `${tag} 붙이지 않기`,
    field: { lot: 'LOT', camera: '카메라', taken: '촬영 일시' },
    modes: { keep: '그대로', set: '지정', clear: '지우기' },
    now: (values: string) => `지금: ${values}`,
    nowNone: '지금: 없음',
    nowMissing: (count: number) => `없음 ${n(count)}장`,
    nowRange: (first: string, last: string) => (first === last ? first : `${first} ~ ${last}`),
    valueOf: (what: string) => `${what} 값`,
    valueMissing: (what: string) => `${what} 값을 입력하십시오.`,
    apply: '적용',
    cancel: '취소',
    nothing: '바꿀 내용을 하나 이상 고르십시오.',
    applied: (count: number) => `사진 ${n(count)}장의 태그와 촬영 정보를 바꿨습니다.`,
    failed: '태그와 촬영 정보를 바꾸지 못했습니다.',
    readOnly: '보기 전용 권한으로는 태그와 촬영 정보를 바꿀 수 없습니다.',
    strip: {
      none: '태그와 촬영 정보가 없습니다.',
      tags: (tags: string[]) => `태그 ${tags.join(', ')}`,
      lot: (v: string) => `LOT ${v}`,
      camera: (v: string) => `카메라 ${v}`,
      taken: (v: string) => `촬영 ${v}`,
      filtered: (count: number) => `조건에 맞는 사진 ${n(count)}장만 보입니다.`,
      clear: '조건 지우기',
      region: '지금 사진의 태그와 촬영 정보',
    },
  },

  csv: {
    menu: '촬영 정보 불러오기(CSV)',
    title: '촬영 정보 불러오기',
    lead: 'CSV 파일의 줄마다 사진 이름과 LOT, 카메라, 촬영 일시, 태그를 적어 여러 사진에 한 번에 지정합니다. 먼저 미리 보고, 확인한 뒤 적용합니다.',
    columnsTitle: '열 이름',
    columns: [
      ['파일', '사진 이름 (필수). 폴더가 붙어 있으면 마지막 이름만 봅니다.'],
      ['LOT', 'LOT 번호'],
      ['카메라', '카메라 이름'],
      ['촬영일', '2026-12-01 또는 2026-12-01 13:45 형식'],
      ['태그', '여러 개는 세미콜론(;)으로 나눕니다. 기존 태그에 더해집니다.'],
    ] as const,
    rules:
      '첫 줄에 열 이름을 적고, 파일 열과 다른 열 하나 이상이 있어야 합니다. 빈 칸은 바꾸지 않습니다. UTF-8 또는 CP949(엑셀 기본)로 저장한 파일을 받습니다.',
    pick: 'CSV 파일 고르기',
    picked: (name: string) => `고른 파일: ${name}`,
    preview: '미리 보기',
    previewing: '확인하는 중…',
    summary: (rows: number, matched: number) =>
      `${n(rows)}줄 중 ${n(matched)}줄이 사진과 맞습니다.`,
    photos: (photos: number) => `적용할 사진은 ${n(photos)}장입니다.`,
    columnsFound: (names: string[]) => `읽은 열: ${names.join(', ')}`,
    columnName: {
      file: '파일',
      lot: 'LOT',
      camera: '카메라',
      taken: '촬영일',
      tags: '태그',
    } as Record<string, string>,
    problemsTitle: (count: number) => `적용하지 않을 줄 ${n(count)}개`,
    problemsMore: (shown: number, count: number) =>
      `처음 ${n(shown)}개만 보입니다. 나머지 ${n(count - shown)}개도 적용하지 않습니다.`,
    problemHead: { line: '줄', name: '사진 이름', reason: '사유' },
    reasons: {
      not_found: '이 이름의 사진이 없습니다',
      ambiguous: '같은 이름의 사진이 여러 장입니다',
      invalid_value: '값의 형식이 맞지 않습니다',
      too_many_tags: '태그가 너무 많습니다',
    } as Record<string, string>,
    apply: (matched: number) => `${n(matched)}장에 적용`,
    applied: (matched: number) => `사진 ${n(matched)}장에 촬영 정보를 적용했습니다.`,
    nothingMatched: '사진과 맞는 줄이 없어 적용할 수 없습니다. 파일 열의 이름을 확인하십시오.',
    failed: 'CSV 파일을 읽지 못했습니다.',
  },

  snapshot: {
    menu: '자료 시점 저장',
    title: '자료 시점 저장',
    lead: '지금의 사진 목록과 이름표, 학습·검증·시험 나눔, 태그와 촬영 정보를 기록합니다. 사진 파일은 복사하지 않습니다. 모델을 학습할 때 쓴 사진 묶음은 별도로 기록합니다.',
    name: '시점 이름',
    namePlaceholder: '예: 1차 학습 전 검토',
    note: '메모 (선택)',
    create: '자료 시점 저장',
    creating: '만드는 중…',
    created: (name: string) => `자료 시점 ‘${name}’${particle(name, '을/를')} 저장했습니다.`,
    createFailed: '자료 시점을 저장하지 못했습니다.',
    readOnly: '자료 시점은 사진 등록 또는 라벨 권한이 있는 사람이 저장합니다.',
    empty: '아직 저장한 시점이 없습니다.',
    listTitle: '저장한 시점',
    head: {
      name: '이름',
      created: '만든 시각',
      author: '만든 사람',
      photos: '사진',
      labels: '이름표·불량 종류',
      actions: '작업',
    },
    unknownAuthor: '—',
    labelCount: (label: string, count: number) => `${label}\u00a0${n(count)}장`,
    compare: '지금과 비교',
    hide: '비교 닫기',
    download: '목록 내려받기',
    downloadAria: (name: string) => `${name} 사진 목록 CSV 내려받기`,
    downloadFailed: '사진 목록을 내려받지 못했습니다.',
    remove: '지우기',
    removeAria: (name: string) => `${name} 저장한 시점 지우기`,
    removeTitle: (name: string) => `저장한 시점 ‘${name}’${particle(name, '을/를')} 지울까요?`,
    removeBody:
      '저장한 시점 기록만 지워지며 사진과 이름표는 그대로입니다. 지운 시점은 되돌릴 수 없습니다.',
    removeConfirm: '지우기',
    removed: '저장한 시점을 지웠습니다.',
    removeFailed: '저장한 시점을 지우지 못했습니다.',
    manageOnly: '저장한 시점 지우기는 프로젝트 담당자만 할 수 있습니다.',
    diffTitle: (name: string) => `‘${name}’${particle(name, '와/과')} 지금 비교`,
    diffLoading: '비교하는 중…',
    diffFailed: '지금 사진과 비교하지 못했습니다.',
    listFailed: '저장한 시점 목록을 불러오지 못했습니다.',
    diff: {
      added: '추가된 사진',
      removed: '삭제된 사진',
      changed: '이름표를 수정한 사진',
      infoChanged: '태그·촬영 정보만 바뀐 사진',
      unchanged: '같은 사진',
    },
    count: (v: number) => `${n(v)}장`,
    show: {
      in: '저장한 시점의 사진 보기',
      added: '추가된 사진 보기',
      changed: '이름표 수정 보기',
      infoChanged: '태그·촬영 정보 변경 보기',
    },
    comparisonNote:
      '이름표 수정에는 박스·영역과 확인 상태를 바꾼 기록도 포함합니다. 사진을 열면 기존 검색 조건을 이 비교 조건으로 바꿉니다.',
    removedNote: '삭제된 사진은 목록 내려받기의 ‘지금과 비교’ 열에서 확인할 수 있습니다.',
    noteLine: (note: string) => `메모: ${note}`,
  },
} as const;
