/**
 * 사용자 관리의 문구: 사용 중지 확인, 임시 비밀번호 만들기, 새 사용자 양식의 칸별 안내.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다. 사용자 이름과 비밀번호는 인자로만 받는다.
 */

const ko = (n: number) => n.toLocaleString('ko-KR');

/** 사용 중지: 서버가 하는 일(shared_accounts.update_user)과 맡은 확인의 규칙(review_claims.CLAIM_TTL)을 그대로 적는다 */
export const stopUser = {
  title: (person: string) => `‘${person}’의 사용을 중지하시겠습니까?`,
  effect:
    '모든 기기에서 바로 로그아웃되고 다시 로그인할 수 없습니다. 저장하기 전의 작업은 서버에 남지 않습니다. 프로젝트 역할과 지금까지의 기록은 남으며, ‘사용 재개’를 누르면 다시 로그인할 수 있습니다.',
  claims:
    '이 사용자가 맡은 사진은 바로 풀리지 않고 맡은 지 30분이 지나면 풀립니다. 그 전에는 담당자나 관리자가 프로젝트 설정의 ‘맡은 확인’에서 넘겨받거나 맡기를 해제할 수 있습니다.',
  /** 맡은 사진 수, 프로젝트와 모두 풀리는 시각은 서버가 센 값이다 (S192) */
  held: (
    work: { count: number; projects?: { name: string; count: number }[]; unread?: number },
    freeAt: string | null,
  ) => {
    const missing = work.unread
      ? ` 프로젝트 ${ko(work.unread)}개의 맡은 확인은 읽지 못했습니다.`
      : '';
    if (!work.count)
      return (work.unread ? '읽은 프로젝트에는' : '지금') + ' 맡은 확인이 없습니다.' + missing;
    const where = (work.projects ?? [])
      .slice(0, 3)
      .map((p) => `${p.name} ${ko(p.count)}건`)
      .join(', ');
    const more = (work.projects?.length ?? 0) - 3;
    return `맡은 확인 ${ko(work.count)}건(${where}${more > 0 ? ` 외 프로젝트 ${ko(more)}개` : ''})은 바로 풀리지 않습니다. ${freeAt ? `${freeAt}까지 모두` : '맡은 지 30분이 지나면'} 풀려 다른 사람이 확인할 수 있으며, 먼저 풀려면 프로젝트 설정의 ‘맡은 확인’에서 해제하십시오.${missing}`;
  },
  heldReading: '맡은 확인을 세는 중입니다.',
  heldUnknown: '맡은 확인이 몇 건인지 읽지 못했습니다.',
  keep: '아니요',
  confirm: '사용 중지',
  done: (person: string) =>
    `‘${person}’의 사용을 중지했습니다. 모든 기기에서 로그아웃되었으며 다시 로그인할 수 없습니다. 맡은 사진이 있으면 맡은 지 30분이 지나거나 담당자가 해제할 때 풀립니다.`,
} as const;

/** 다른 탭에서 다른 사람이 로그인했는데, 저장하지 않은 편집이 있어 이 탭을 떠나지 않은 경우 */
export const otherPerson = {
  title: '로그인한 사람이 바뀌었습니다',
  body: '이 PC에서 다른 사람이 로그인했으므로 앞사람의 화면을 닫았습니다.',
  open: '오늘 열기',
} as const;

/** 새 사용자 양식. 안내는 그 칸 바로 아래에 둔다. */
export const userForm = {
  close: '닫기',
  manageFor: (name: string) => `${name} 관리`,
  usernameHint:
    '로그인과 기록에 쓰며 나중에 바꿀 수 없습니다. 영문자, 숫자와 _ . @ - 만 써서 3~80자로 정하십시오. 예: inspector-kim',
  displayNameHint:
    '화면에서 사람을 부르는 이름입니다. 한글과 띄어쓰기를 쓸 수 있고 80자까지입니다. 비워 두면 로그인 아이디를 씁니다. 예: 김검사',
  passwordHint: '처음 로그인할 때 본인이 새로 정합니다.',
  passwordRuleTitle: '규칙 보기',
  passwordRule:
    '직접 정하면 12자 이상이어야 하고 반복, 1234·qwerty 같은 연속, 로그인 아이디, 흔한 비밀번호는 쓸 수 없습니다. 본인에게 전달할 임시 비밀번호이므로 가리지 않고 보여 줍니다.',
  generate: '임시 비밀번호 만들기',
  /** 사용자 목록의 줄마다 있는 단추: 화면 낭독기에는 누구의 것인지도 알린다 */
  generateFor: (username: string) => `${username}의 임시 비밀번호 만들기`,
  /** 기본 역할이 허용하는 일과 프로젝트 역할을 정하는 곳 (한 줄) */
  roleLine:
    '팀 전체 기본 역할이 ‘보기 전용’인 프로젝트에서는 보기와 보고서 내려받기만 할 수 있습니다. 판정·이름표·학습을 맡길 역할은 여기나 ‘프로젝트 설정 → 사람과 역할’에서 정합니다.',
  handover: (username: string) => `‘${username}’에게 전달할 임시 비밀번호`,
  handoverNote:
    '이 비밀번호는 저장되지 않으며 이 화면을 떠나면 다시 볼 수 없습니다. 직접 만나거나 사내 보안 절차로 전달하십시오.',
  copy: '비밀번호 복사',
  copied: '복사했습니다. 전달한 뒤에는 클립보드에 다른 내용을 복사해 두십시오.',
  copyFailed: '복사하지 못했습니다. 비밀번호를 직접 선택해 복사하십시오.',
  clear: '화면에서 지우기',
} as const;
