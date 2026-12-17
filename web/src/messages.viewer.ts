/**
 * 사진 뷰어(확대·이동·밝기·대비·좌표) 문구. 박스 편집기, 한 장씩 확인, 크게 보기가 함께 쓴다.
 * 용어는 messages.ts의 용어집을 따른다. 밝기·대비는 "보기"만 바꾸며 사진과 모델 입력을 바꾸지 않는다는 것을 늘 함께 말한다.
 */

const pct = (n: number) => `${Math.round(n)}%`;

export const viewer = {
  toolbar: '사진 보기 도구',
  stageAria: (name: string) => `${name} 사진 보기. 휠로 확대·축소, 끌어서 이동합니다.`,
  stageAriaEditor: (name: string) =>
    `${name} 사진 보기. 휠로 확대·축소, 스페이스를 누른 채 끌거나 가운데 단추로 끌어서 이동합니다.`,
  zoomIn: '확대',
  zoomOut: '축소',
  zoomFit: '맞춤',
  zoomActual: '100%',
  zoomFitTitle: '화면에 맞춤 (0)',
  zoomActualTitle: '원본 픽셀 크기 100% (Shift+0)',
  zoomPreviewTitle: '미리 보기의 픽셀 크기 100% (Shift+0)',
  previewWithCoordinates: '미리 보기 · 좌표는 원본 기준',
  previewOnly: '배율과 좌표는 미리 보기 기준',
  previewCoordTitle: '포인터 아래 미리 보기 픽셀 좌표 (왼쪽 위가 0, 0)',
  zoomInTitle: '확대 (+)',
  zoomOutTitle: '축소 (−)',
  zoomValue: (scale: number) => pct(scale * 100),
  zoomValueAria: (scale: number) => `배율 ${pct(scale * 100)}`,
  adjust: '밝기·대비',
  adjustTitle: '사진을 보는 밝기와 대비만 바꿉니다',
  brightness: '밝기',
  contrast: '대비',
  adjustValue: pct,
  adjustReset: '원래대로',
  adjustNote: '보기만 바뀝니다. 저장된 사진과 모델이 판정하는 사진은 그대로입니다.',
  adjustedBadge: (b: number, c: number) => `보기 조정 중 · 밝기 ${pct(b)} · 대비 ${pct(c)}`,
  coordNone: 'X — · Y —',
  coord: (x: number, y: number) =>
    `X ${x.toLocaleString('ko-KR')} · Y ${y.toLocaleString('ko-KR')}`,
  coordTitle: '포인터 아래 원본 픽셀 좌표 (왼쪽 위가 0, 0)',
  sizeLine: (w: number, h: number) =>
    `원본 ${w.toLocaleString('ko-KR')} × ${h.toLocaleString('ko-KR')} px`,
  detailLoading: '원본 해상도를 불러오는 중…',
  detailFailed: '원본 해상도를 불러오지 못해 줄인 사진으로 보입니다.',
  navigator: '전체 사진에서 지금 보는 자리. 눌러서 옮깁니다.',
  keys: '휠 확대·축소 · + − 배율 · 0 맞춤 · Shift+0 100% · 끌기 이동',
  keyRows: {
    zoom: ['휠, + −', '확대·축소'],
    fit: ['0', '화면에 맞춤'],
    actual: ['Shift+0', '원본 픽셀 100%'],
    panEditor: ['스페이스+끌기, 가운데 단추 끌기', '확대한 사진 이동'],
    panKeys: ['사진 보기에서 방향키', '확대한 사진 이동'],
  },
} as const;
