/** 서버 폴더를 고르는 화면의 문구. 폴더는 사람이 고르며, 화면이 이름 순서로 대신 고르지 않는다. */
export const folderChoice = {
  /** 선택 상자: 아직 고르지 않은 상태 */
  none: '선택하지 않음',
  /** 선택 상자 아래: 고르기 전에는 시작·복사 단추를 누를 수 없다 */
  required: '선택한 폴더가 없습니다. 목록에서 폴더를 선택하십시오.',
} as const;

const count = (photos: number, more: boolean) =>
  `${photos.toLocaleString('ko-KR')}장${more ? ' 이상' : ''}`;

/** 두 시작 화면: 고른 폴더가 어느 폴더이고 지금 사진이 몇 장 있는지. 세지 못한 수를 0으로 쓰지 않는다. */
export const folderFacts = {
  /** 선택 상자의 항목 */
  training: (name: string) => `${name} (학습 사진을 가져온 폴더)`,
  path: '서버 경로',
  counting: '폴더의 사진 수를 확인하고 있습니다.',
  unreadable:
    '이 폴더를 열 수 없어 검사를 시작할 수 없습니다. 서버 관리자에게 폴더의 연결 상태와 읽기 권한 확인을 요청하십시오.',
  /** 정한 시간 안에 폴더가 열리지도 거절되지도 않았다 (끊긴 네트워크 드라이브) */
  silent:
    '이 폴더가 응답하지 않아 검사를 시작할 수 없습니다. 서버 관리자에게 폴더의 연결 상태 확인을 요청한 뒤 다시 확인하십시오.',
  /** 폴더 검사: 서버가 한 번에 받는 수보다 많은 것을 세었다 */
  tooMany:
    '이 폴더에는 사진이 5,000장보다 많아 한 번에 검사할 수 없습니다. 사진을 5,000장 이하의 폴더로 나누어 등록한 뒤 다시 선택하십시오.',
  recheck: '폴더 다시 확인',
  /** 폴더 검사 */
  once: {
    photos: (photos: number, more: boolean) =>
      photos === 0 && !more
        ? '이 폴더에 검사할 사진이 없습니다.'
        : `이 폴더에 사진 ${count(photos, more)}이 있습니다.`,
    unknown: '이 폴더의 사진 수를 확인하지 못했습니다.',
  },
  /** 실시간 검사. 완료 표시 방식은 완료 표시가 있는 사진만 검사한다. */
  live: (marker: boolean) => ({
    photos: (photos: number, more: boolean) =>
      photos === 0 && !more
        ? '이 폴더에 아직 사진이 없습니다. 시작한 뒤에 들어오는 사진을 검사합니다.'
        : `이 폴더에 이미 사진 ${count(photos, more)}이 있습니다. ${
            marker
              ? '시작하면 이 가운데 완료 표시가 있는 사진도 검사합니다.'
              : '시작하면 이 사진들도 검사합니다.'
          }`,
    unknown: '이 폴더의 사진 수를 확인하지 못했습니다. 이미 있는 사진도 시작하면 검사합니다.',
  }),
} as const;

/**
 * 실시간 검사의 시작 막대: 들어오는 방식마다 서버가 어떤 파일을 판정하는가 (watch.py의 scan). 세 방식 모두 대기 시간을 지키고,
 * 완료 표시 방식은 완료 표시를 찾은 뒤부터 잰다.
 */
export const arrivalRule = {
  /** '기본'에는 저장이 끝났다는 신호가 없다: 방식을 고르는 곳과 자동 합격의 조건을 보이는 곳이 같은 문장을 쓴다 */
  settledNoPass:
    '사진이 들어오는 방식을 ‘기본’으로 고른 실시간 검사는 저장이 끝난 파일인지 확인할 수 없으므로 자동 합격하지 않습니다.',
  settled: (seconds: number) => `${seconds}초 동안 바뀌지 않으면 판정`,
  rename: (seconds: number, pattern: string) =>
    `임시 이름 패턴(${pattern})과 맞지 않는 파일이 ${seconds}초 동안 바뀌지 않으면 판정`,
  marker: (seconds: number) => `완료 표시 파일을 확인한 뒤 ${seconds}초 동안 바뀌지 않으면 판정`,
} as const;
