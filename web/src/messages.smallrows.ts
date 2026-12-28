/** 여러 화면의 짧은 안내. 용어는 messages.ts의 용어집을 따른다. */
import { num } from './domain/num';

/** 문자 읽기: 전사 CSV 가져오기 */
export const transcriptFile = {
  readAsCp949: 'UTF-8이 아니어서 CP949(엑셀 기본)로 읽었습니다. 가져온 한글이 맞는지 확인하십시오.',
  unreadable:
    '파일의 글자를 읽을 수 없어 가져오지 않았습니다. 스프레드시트 프로그램에서 ‘CSV UTF-8’ 형식으로 저장한 뒤 다시 고르십시오.',
} as const;

/** 오늘: 이 사람이 일하는 프로젝트인지 서버가 확인하지 못해 이름을 적지 않은 중지 알림의 다음 할 일 */
export const unnamedStop =
  '맡은 프로젝트가 목록에 없거나 열리지 않으면 이 알림을 관리자에게 전하고 확인을 요청하십시오.';

/** 관리 → 사전 학습 파일: 없어도 되는 파일(YOLOX-S)의 상태 설명. 승인된 상태는 공통 문장을 쓴다. */
export const optionalPretrained = {
  rotated: {
    missing: '회전 박스 모델에만 필요한 파일입니다. 서버에서 지정한 위치에 파일을 설치하십시오.',
    invalid:
      '회전 박스 모델의 파일이 승인 대상과 다릅니다. 서버에서 게시자의 원본 파일로 바꾸십시오.',
    unapproved:
      '회전 박스 모델의 파일을 확인했습니다. 사용 조건을 검토한 뒤 승인 근거를 기록하십시오.',
  },
  missing:
    '필수 파일이 아닙니다. 이 파일이 없으면 자동 학습은 YOLOX-Tiny로 검출 모델을 학습합니다. 승인하면 GPU 서버의 자동 학습이 장치 메모리가 충분할 때 이 모델로 학습합니다.',
  invalid:
    '설치 폴더의 파일이 승인 대상 파일과 다릅니다. 게시자의 원본 파일을 올려 바꾸십시오. 이 상태에서는 자동 학습이 YOLOX-Tiny로 검출 모델을 학습합니다.',
  unapproved:
    '설치된 파일의 해시가 일치합니다. 사용 조건을 검토한 뒤 승인 근거를 기록하십시오. 승인하면 이후의 모든 자동 검출 학습에서 GPU 서버의 장치 메모리가 충분할 때 쓰는 모델이 YOLOX-Tiny에서 YOLOX-S로 바뀝니다.',
  done: (model: string, uploaded: boolean) =>
    (uploaded
      ? `${model} 파일의 전체 SHA-256이 일치해 설치하고 승인 기록을 남겼습니다.`
      : `서버에 복사한 ${model} 파일의 전체 SHA-256을 확인하고 승인 기록을 남겼습니다.`) +
    ' 이미 학습한 모델은 다시 학습하지 않아도 됩니다.',
} as const;

/** 운영 현황의 자동 불합격 중지 알림: 기준을 다시 맞추기까지 모자란 사진 수 */
export const rejectRefit = {
  photos: (n: number) => `기준을 다시 맞추려면 확인한 사진이 ${num(n)}장 더 필요합니다.`,
  rejects: (n: number) => `모델이 불량으로 본 사진 가운데 확인한 사진이 ${num(n)}장 더 필요합니다.`,
  counts: (confirmed: number, minimum: number, rejects: number, minimumRejects: number) =>
    `확인한 사진 ${num(confirmed)}장 / 최소 ${num(minimum)}장 · 그중 모델이 불량으로 본 사진 ${num(rejects)}장 / 최소 ${num(minimumRejects)}장`,
} as const;

/** 학습 시작 화면: 운영 검사에 필요한 승인된 사전 학습 파일이 이 서버에 있는가 */
export const pretrainedOnServer = {
  state: {
    approved: '승인된 파일 있음',
    unapproved: '승인 대기',
    missing: '설치되지 않음',
    invalid: '해시 불일치',
    disabled: '서버 설정에서 사용 안 함',
  },
  title: '운영 검사에는 승인된 사전 학습 파일이 필요합니다',
  line: (state: string) => `이 서버의 영역 분할용 파일: ${state}`,
} as const;
