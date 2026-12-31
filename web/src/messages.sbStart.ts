/** 로그인과 작업 준비 화면에서 다음에 할 일을 알리는 문구입니다. */
export const sbStart = {
  defaultStrength: (speed: string) =>
    `이 서버에서는 비교할 다른 후보를 사전 학습 파일로 시작할 수 없어 기본 모델 1개만 학습합니다. 학습 강도는 기본값인 ‘${speed}’입니다.`,
  watch: '실시간 검사',
  watchDenied: '실시간 검사를 시작할 권한이 없습니다.',
  fileName: (expected: string) =>
    `승인 대상 파일 이름과 다릅니다. 게시자가 배포한 ${expected} 파일을 선택하십시오.`,
  fileSize:
    '사전 학습 파일의 크기가 1 KiB 미만이거나 4 GiB를 넘습니다. 게시자가 배포한 원본 파일을 확인하십시오.',
  account: '계정 사용이 중지되었을 수도 있습니다. 사용 중지 여부는 관리자에게 문의하십시오.',
  emptyFolder: '이 폴더에 검사할 사진이 없습니다. 사진을 넣고 폴더를 다시 확인하십시오.',
  choosePhotos: '이 컴퓨터에서 검사할 사진이나 사진이 있는 폴더를 선택하십시오.',
} as const;
