/**
 * 사진 보기(ZoomStage)의 새 문구. 용어는 messages.ts의 용어집과 messages.viewer.ts를 따른다.
 * 원본 크기를 모르는 동안에는 배율을 %로 말하지 않는다: 미리 보기의 100%는 원본의 100%가 아니다.
 */
const times = (n: number) => (n < 9.95 ? n.toFixed(1) : String(Math.round(n)));

export const stage = {
  /** 100% 단추의 설명: 원본 픽셀 하나가 브라우저 픽셀 하나다 (화면 장치의 픽셀이 아니다) */
  actualTitle: '원본 픽셀 하나를 브라우저 픽셀 하나로 보기 (Shift+0)',
  /** 원본 크기를 모를 때의 배율 */
  fitted: '맞춤',
  timesFitted: (n: number) => `맞춤의 ${times(n)}배`,
  timesFittedAria: (n: number) =>
    `맞춤의 ${times(n)}배로 보는 중. 원본에 대한 배율은 알 수 없습니다.`,
  previewActual: '미리 보기 크기',
  previewActualTitle:
    '미리 보기 픽셀 하나를 브라우저 픽셀 하나로 보기 (Shift+0). 원본 100%가 아닙니다.',
  originalNotSeen: '미리 보기입니다. 원본은 보지 못했습니다.',
  originalNotSeenTitle:
    '원본 크기를 받지 못해 줄인 사진으로 보입니다. 배율과 좌표는 미리 보기 기준입니다.',
  overviewTitle:
    '전체 사진에서 지금 보는 자리. 눌러서 옮깁니다. 옅게 칠한 부분은 이 크기로 본 자리입니다.',
} as const;
