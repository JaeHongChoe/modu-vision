/**
 * 작업 화면(사진 화면, 편집기, 한 장씩 확인, 크게 보기)의 배치와 단축키 문구.
 * 픽셀 값 표시, 단축키 목록(?), 사진 크기 조절을 함께 둔다. 용어는 messages.ts 머리의 용어 목록을 따른다.
 */
import type { KeyRow } from './messages.editor';

export const pixel = {
  gray: (v: number) => `값 ${v}`,
  rgb: (r: number, g: number, b: number) => `R ${r} G ${g} B ${b}`,
  loading: '값 읽는 중',
  failed: '값을 읽지 못함',
  title:
    '포인터 아래 원본 픽셀 값입니다. 저장된 사진의 값이며 밝기·대비 조정과 화면 배율에 영향을 받지 않습니다.',
} as const;

const commonWithoutPhotos: readonly KeyRow[] = [
  ['?', '단축키 보기'],
  ['F1', '이 화면의 설명서 열기'],
  ['Esc', '선택 해제, 창 닫기'],
];

/** 단축키 목록 (?). 모든 작업 화면이 같은 키를 같은 뜻으로 쓴다. */
/** 확정 입력 보호 (confirmGate.ts): 단축키 목록과 화면 안내가 같은 말을 한다 */
const CONFIRM_RULE =
  '사진이 나온 지 0.4초 뒤부터 받고, 키를 뗐다가 다시 눌러야 다음 확정을 받습니다';

/** 확대해 보는 키 (사진 보기가 받는다). 맞춤으로 돌아가는 0은 사진 보기 줄에 있다. */
const SEE_KEYS: readonly KeyRow[] = [
  ['N', '확대한 채 다음 부분 보기 (마지막 부분 다음에는 전체 사진)'],
  ['L', '마지막으로 쓴 배율과 자리로 보기'],
  ['G', '가장 작은 불량을 알아볼 수 있는 배율로, 모델이 표시한 자리부터 (크기를 모르면 100%)'],
];

export const shortcuts = {
  button: '단축키',
  buttonTitle: '이 화면의 단축키 보기 (?)',
  open: '키보드 사용법 보기',
  /** 크게 보기 아래 줄: 나머지 키는 목록에서 */
  more: '? 모든 단축키',
  title: '단축키',
  intro: '이 화면에서 쓰는 키입니다. 같은 키는 모든 작업 화면에서 같은 일을 합니다.',
  close: '닫기',
  section: {
    screen: '이 화면',
    viewer: '사진 보기',
    common: '모든 작업 화면',
  },
  screenName: {
    board: '사진 화면',
    editor: '편집기',
    lightbox: '크게 보기',
    boxEditor: '박스 편집기',
    maskEditor: '마스크 편집기',
    assistEditor: '보조 도구',
    review: '한 장씩 확인',
    region: '읽을 영역 편집기',
  } as Record<string, string>,
  commonWithoutPhotos,
  common: [...commonWithoutPhotos, ['[  ]', '이전·다음 사진']] as readonly KeyRow[],
  viewer: [
    ['휠, +  −', '확대·축소 (포인터 자리를 중심으로)'],
    ['0', '화면에 맞춤'],
    ['Shift+0', '원본 픽셀 100%'],
    ['두 번 누르기', '맞춤 ↔ 100% (크게 보기, 한 장씩 확인)'],
    ['사진 보기를 누른 뒤 방향키', '확대한 사진 옮기기'],
  ] as readonly KeyRow[],
  viewerPanView: ['끌기', '확대한 사진 옮기기'] as KeyRow,
  viewerPanEditor: ['스페이스+끌기, 가운데 단추 끌기', '확대한 사진 옮기기'] as KeyRow,
  board: [
    ['방향키', '사진 사이 이동'],
    ['Space  /  Enter', '사진 고르기·고르기 해제'],
    ['Shift+누르기', '이어진 사진 여러 장 고르기'],
    ['Esc', '고른 사진 모두 해제'],
  ] as readonly KeyRow[],
  lightbox: [
    ['←  →  /  [  ]', '이전·다음 사진'],
    ['Home  /  End', '처음·마지막 사진'],
    ['Esc', '크게 보기 닫기'],
  ] as readonly KeyRow[],
  lightboxDigits: ['1–9', '아래 단추에 적힌 이름표로 옮기기'] as KeyRow,
  reviewUnavailable: [
    ['←  →  /  [  ]', '이전·다음 사진 (J·K도 가능)'],
    ['Z  /  Ctrl+Z', '방금 확정한 것 되돌리기'],
    ...SEE_KEYS,
    ['Esc', '한 장씩 확인 닫기'],
  ] as readonly KeyRow[],
  lineReview: [
    ['P', '합격으로 확정 (사진을 다시 보고 한 번 더 누르십시오)'],
    ['F', '불합격으로 확정'],
    ['Z  /  Ctrl+Z', '방금 확정한 것 되돌리기'],
    ...SEE_KEYS,
    ['Esc', '오늘로 돌아가기'],
  ] as readonly KeyRow[],
  reviewSecond: (overlay: boolean): readonly KeyRow[] =>
    [
      ['A', '판정에 동의'],
      ['D', '다른 의견'],
      ['A · D', CONFIRM_RULE],
      ['Z', '방금 기록한 답 되돌리기'],
      ...(overlay ? [['O', '찾은 영역 표시 켜고 끄기'] as const] : []),
      ...SEE_KEYS,
      ['Esc', '오늘로 돌아가기'],
    ] as readonly KeyRow[],
  /** 첫 확인자의 의견을 표시하지 않는 두 사람 확인 */
  reviewSecondBlind: (overlay: boolean): readonly KeyRow[] =>
    [
      ['P', '합격으로 판정'],
      ['F', '불합격으로 판정'],
      ['P · F', CONFIRM_RULE],
      ['Z', '방금 기록한 답 되돌리기'],
      ...(overlay ? [['O', '찾은 영역 표시 켜고 끄기'] as const] : []),
      ...SEE_KEYS,
      ['Esc', '오늘로 돌아가기'],
    ] as readonly KeyRow[],
  reviewBinary: (overlay: boolean): readonly KeyRow[] =>
    [
      ['←  →  /  [  ]', '이전·다음 사진 (J·K도 가능)'],
      [
        'P',
        '합격으로 확정 (모델이 양품으로 본 사진은 한 번, 모델이 불량으로 봤거나 판정하지 못한 사진, 확대한 뒤 일부만 보았거나 원본을 보지 못한 사진 등은 안내가 뜬 뒤 한 번 더)',
      ],
      ['F', '불합격으로 확정'],
      ['P · F', CONFIRM_RULE],
      ['Z  /  Ctrl+Z', '방금 확정한 것 되돌리기'],
      ...(overlay ? [['O', '찾은 영역 표시 켜고 끄기'] as const] : []),
      ...SEE_KEYS,
      ['Esc', '한 장씩 확인 닫기'],
    ] as readonly KeyRow[],
  /** 검사 이력에 해석할 수 없는 항목이 있어 불합격만 저장되는 사진 */
  reviewRejectOnly: (overlay: boolean): readonly KeyRow[] =>
    [
      ['←  →  /  [  ]', '이전·다음 사진 (J·K도 가능)'],
      ['F', '불합격으로 확정'],
      ['F', CONFIRM_RULE],
      ...(overlay ? [['O', '찾은 영역 표시 켜고 끄기'] as const] : []),
      ['Esc', '한 장씩 확인 닫기'],
    ] as readonly KeyRow[],
  reviewSorting: (digits: string | null, overlay: boolean): readonly KeyRow[] => [
    ['←  →  /  [  ]', '이전·다음 사진 (J·K도 가능)'],
    ...(digits ? [[digits, '종류로 확정'] as const, [digits, CONFIRM_RULE] as const] : []),
    ['Z  /  Ctrl+Z', '방금 확정한 것 되돌리기'],
    ...(overlay ? [['O', '모델이 참고한 영역 표시 켜고 끄기'] as const] : []),
    ...SEE_KEYS,
    ['Esc', '한 장씩 확인 닫기'],
  ],
} as const;

/** 사진 화면의 사진 크기 */
export const thumbs = {
  label: '사진 크기',
  small: '작게',
  medium: '보통',
  large: '크게',
  title: '사진 화면의 사진 크기를 바꿉니다. 이 브라우저에 기억합니다.',
} as const;

/** 한 장씩 확인의 사진 위 이동 단추 묶음 */
export const stageNav = {
  group: '사진 넘기기',
} as const;
