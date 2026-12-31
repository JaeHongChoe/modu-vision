/**
 * 프로젝트 설정(접근·사람과 역할·두 사람 확인·현장 연결), 오늘의 "내가 확인할 것", 맡은 항목 막대,
 * 역할 때문에 일부만 보이는 화면의 문구. 어조와 용어는 messages.ts 머리의 용어집을 따른다.
 * 사용자 이름·프로젝트 이름·파일 이름은 인자로만 받는다.
 */

import { josa, particle } from './domain/josa';
import { num } from './domain/num';
import { deletedInspection } from './messages.deleted';

/** 낱말 끝소리에 맞춘 조사 '으로/로'를 붙인다 (받침이 없거나 ㄹ이면 '로') */
export function ro(word: string): string {
  return josa(word, '으로/로');
}

export const permission = {
  manage: '프로젝트 담당자 또는 서버 관리자만 이 작업을 할 수 있습니다.',
  export: '보기 전용 권한으로는 모델 패키지와 사진 자료를 내려받을 수 없습니다.',
  ownPhoto: '본인이 등록한 사진 한 장씩만 삭제할 수 있습니다.',
  defaultRole: '팀 전체 기본 역할',
  saveDefaultRole: '기본 역할 저장',
  defaultRoleSaved: '기본 역할을 저장했습니다.',
  secureReview:
    '안전한 연결에서만 명단을 확인할 수 있습니다. 서버 인증서와 접속 주소를 확인하십시오.',
  savingMembers: '프로젝트 권한을 저장하는 중입니다. 최신 명단이 나타나면 변경할 수 있습니다.',
  viewerDownload:
    '보기 전용도 결정 기록과 보고서를 내려받을 수 있습니다. 보고서에는 사진이 포함될 수 있습니다.',
  membersChanged:
    '역할이나 접근 권한이 바뀌었습니다. 최신 명단을 확인한 뒤 변경할 내용을 다시 선택하십시오.',
  defaultRoleRestricted:
    '서버 관리자 또는 담당자 권한이 있는 프로젝트 소유자만 기본 역할을 바꿀 수 있습니다.',
} as const;

/** 프로젝트 설정의 소유권 이전 (서버 관리자만) */
export const ownership = {
  title: '프로젝트 소유권 이전',
  current: (who: string) => `현재 소유자 · ${who}`,
  target: '새 프로젝트 소유자',
  choose: '구성원을 선택하십시오.',
  submit: '소유권 이전',
  done: '프로젝트 소유권을 이전했습니다.',
  confirmTitle: '프로젝트 소유권을 이전하시겠습니까?',
  confirmBody: (project: string, who: string, change: string, previous: string) =>
    `‘${project}’의 새 소유자 ${who} · ${change}. 운영 모델 지정과 팀 전체 기본 역할 변경 권한을 갖습니다. 새 소유자에게 지정했던 개별 역할은 해제됩니다. ${previous}`,
  previous: (who: string, change: string) => `이전 소유자 ${who} · ${change}.`,
  absent: '이전 소유자는 사용 중인 구성원 명단에 없습니다.',
  clear: '개별 역할 해제',
  clearTitle: '소유자의 개별 역할을 해제하시겠습니까?',
  clearBody: (project: string, who: string, before: string) =>
    `‘${project}’의 소유자 ${who} · ${before} → 담당자. 운영 모델 지정과 팀 전체 기본 역할 변경을 포함한 프로젝트 관리 권한을 다시 갖습니다.`,
  restored: (who: string) => `${who}님의 개별 역할을 해제하고 담당자 권한을 복원했습니다.`,
  previousAdmin: (who: string) => `이전 소유자 ${who} 님은 관리자 권한을 유지합니다.`,
  confirm: '이전',
  owner: '프로젝트 소유자',
} as const;

export type RoleKey = 'manager' | 'labeller' | 'inspector' | 'viewer' | 'team' | 'admin' | 'none';

/** 역할 이름과 그 역할이 할 수 있는 일 (fake/access.ts의 동작 목록과 같다) */
export const roles: Record<RoleKey, { name: string; can: string }> = {
  manager: {
    name: '담당자',
    can: '사진과 학습, 검사 판정, 프로젝트 설정과 역할을 관리합니다. 운영 모델 지정은 소유자와 관리자만 합니다.',
  },
  labeller: { name: '라벨러', can: '사진에 이름표를 붙이고 확인 요청을 처리합니다.' },
  inspector: { name: '검사자', can: '검사 결과를 확인하고 판정을 확정합니다.' },
  viewer: { name: '보기 전용', can: '사진과 결과를 확인하고 결정 기록과 보고서를 내려받습니다.' },
  team: { name: '팀원', can: '사진을 추가하고 이름표 지정, 학습, 검사 판정을 합니다.' },
  admin: { name: '관리자', can: '모든 프로젝트와 서버 설정을 관리합니다.' },
  none: { name: '역할 없음', can: '이 프로젝트를 열 수 없습니다.' },
};
/** 표에서 고를 수 있는 역할의 순서 */
export const assignable = ['manager', 'labeller', 'inspector', 'viewer'] as const;

export const settings = {
  title: '프로젝트 설정',
  singleLead: '이 프로젝트의 검사 기준, 이름표 품질과 검사 영역을 관리합니다.',
  teamLead: '이 프로젝트의 검사 기준, 접근 권한, 확인 규칙과 현장 연동을 관리합니다.',
  back: '오늘',
  backToResult: '결과 확인',
  backToResultAfterSave: '결과 확인으로 이동',
  saving: '저장 중…',

  access: {
    title: '프로젝트 접근',
    legend: '프로젝트를 열 수 있는 사람',
    current: '지금 설정',
    team: {
      label: '팀 전체',
      body: '로그인한 팀원 모두가 프로젝트를 열 수 있습니다.',
      effect: '역할을 지정하지 않은 사람에게는 기본 역할을 적용합니다.',
    },
    assigned: {
      label: '지정한 사람만',
      body: '역할을 받은 사람과 관리자만 이 프로젝트를 엽니다.',
      effect: '역할이 없는 팀원에게는 이 프로젝트가 보이지 않습니다.',
    },
    previewTitle: '바꾸기 전에 확인하십시오',
    change: (before: string, after: string) => `${before} → ${after}`,
    affected: (n: number) => `기본 역할이 바뀌는 사용자 ${num(n)}명`,
    gaining: (n: number) => `새로 접근할 사용자 ${num(n)}명`,
    keep: '개별 역할과 소유자, 관리자 권한은 그대로 유지합니다.',
    fullList: '전체 명단 보기',
    losing: (n: number) => `바꾸면 ${num(n)}명이 이 프로젝트를 열 수 없게 됩니다.`,
    losingNone: '바꿔도 이 프로젝트를 열 수 없게 되는 사람은 없습니다.',
    losingHint: '계속 작업할 사람에게는 먼저 아래 표에서 역할을 지정하십시오.',
    widening: '바꾸면 로그인한 팀원 모두가 이 프로젝트를 열 수 있습니다.',
    confirmAssigned: '지정한 사람만 허용',
    confirmTeam: '팀 전체로 바꾸기',
    cancel: '취소',
    saved: (label: string, time: string) => `접근을 ${ro(label)} 바꿨습니다 · ${time}`,
  },

  people: {
    title: '사람과 역할',
    teamNote: '개별 역할을 지정하지 않은 팀원은 프로젝트 기본 역할을 받습니다.',
    assignedNote: '역할이 없는 사람은 이 프로젝트를 열 수 없습니다.',
    name: '이름',
    role: '역할',
    can: '할 수 있는 일',
    roleLabel: (name: string) => `${name} 역할`,
    defaultOption: (role: string) => `기본 역할 (${role})`,
    noneAssigned: '역할 없음',
    adminFixed: '관리자 (서버)',
    search: '이름으로 찾기',
    noMatch: (q: string) => `‘${q}’에 맞는 사람이 없습니다.`,
    empty: '이 서버에 등록된 사람이 없습니다.',
    count: (n: number) => `${n.toLocaleString('ko-KR')}명`,
    range: (a: number, b: number, n: number) =>
      `${num(a)}–${num(b)} / ${n.toLocaleString('ko-KR')}명`,
    prev: '이전',
    next: '다음',
    saved: (name: string, role: string, time: string) =>
      `${name}의 역할을 ${ro(role)} 바꿨습니다 · ${time}`,
    savedDefault: (name: string, role: string, time: string) =>
      `${name}에게 팀 전체 기본 역할(${role})을 적용합니다 · ${time}`,
  },

  second: {
    summary: '두 사람 확인',
    note: '사람이 내린 합격을 다른 사람이 한 번 더 확인할지 정합니다.',
    lead: '켜 두면 사람이 합격으로 판정한 사진은 모두, 먼저 판정한 사람이 아닌 다른 사람이 같은 판정을 내릴 때까지 합격으로 세지 않고 재검으로 둡니다. 끄면 한 사람의 합격으로 확정됩니다. 다른 기록의 합격은 이어받지 않습니다.',
    /** 서버는 불합격 표본 비율로 표본 확인 비율과 이 설정(0 또는 100) 중 큰 값을 쓴다 (field_evidence) */
    samples:
      '켜 두면 불합격 표본에도 적용됩니다. 사람 확인 없이 불합격으로 확정될 사진도 모두 재검으로 보내 사람이 확인합니다. 그만큼 재검이 늘어납니다.',
    percent: '두 사람 확인',
    off: '사용 안 함',
    on: '모든 합격을 두 사람이 확인',
    /** 서버 값 0은 꺼짐, 그 밖의 값은 켜짐 (review_claims.percent) */
    state: (p: number) => (p ? '켜짐' : '꺼짐'),
    hint: '끄면 두 번째 확인을 기다리던 합격도 한 사람의 판정으로 확정됩니다. 켜고 끈 기록은 접근 이력에 남습니다.',
    unread: '설정 확인 필요',
    current: '현재 설정을 확인할 수 없어 바꿀 수 없습니다. 서버 관리자에게 문의하십시오.',
    readError: (reason: string) => `현재 설정을 읽지 못해 변경할 수 없습니다. ${reason}`,
    changed: (before: number, after: number) =>
      `두 사람 확인 설정이 다른 곳에서 바뀌었습니다(${before ? '켜짐' : '꺼짐'} → ${after ? '켜짐' : '꺼짐'}). 현재 설정을 불러온 뒤 다시 고르십시오.`,
    readCurrent: '현재 설정 불러오기',
    malformed: '서버에서 올바른 설정을 받지 못했습니다.',
    /** 켜기 전에 이미 내린 판정에 미치는 건수 (second_check_raise) */
    raise: (r: {
      waiting: number;
      fallen: number;
      ended: number;
      deleted?: number;
      passFolder: number | null;
      notices: number;
    }) =>
      r.waiting === 0 && r.ended === 0
        ? '이미 내린 판정 중 재검이 되는 합격은 없습니다. 켠 뒤에 내리는 합격은 모두 두 번째 확인을 기다립니다.'
        : [
            `지금 합격인 판정 ${r.ended}건이 재검이 됩니다.`,
            // 기다리는 판정에는 다른 이유로 이미 재검인 것도 있을 수 있다. 그때만 위의 수보다 큰 까닭을 말한다.
            r.waiting > 0 &&
              `한 사람이 합격으로 확정한 판정 ${r.waiting}건은 두 번째 확인을 기다립니다.${
                r.waiting > r.ended - r.fallen ? ' 이 수에는 이미 재검인 판정도 들어 있습니다.' : ''
              }`,
            deletedInspection.beforeSwitch(r.ended, r.deleted ?? 0),
            r.fallen > 0 &&
              `모델의 합격 ${r.fallen}건은 한 사람만 확인한 불량이 자동 합격의 근거에서 빠져 재검이 됩니다.`,
            r.passFolder === null
              ? '출력 폴더를 지금 읽을 수 없어 옮길 파일 수를 알 수 없습니다. 합격 폴더에 있는 이 판정의 파일은 폴더를 다시 읽을 수 있을 때 재검 폴더로 옮깁니다.'
              : r.passFolder > 0 &&
                `합격 폴더에 있는 이 판정의 파일 ${r.passFolder}건은 재검 폴더로 옮깁니다.`,
            r.notices > 0
              ? `통보 주소에는 정정 통보 ${r.notices}건을 보냅니다.`
              : '통보 주소에 새로 보내는 정정 통보는 없습니다.',
            '이미 다음 공정으로 넘어간 부품은 통보로 되돌아오지 않습니다.',
          ]
            .filter(Boolean)
            .join(' '),
    /** 끄기 전에 다시 합격이 되는 판정, 합격 폴더로 옮기는 파일, 새로 보내는 합격 통보의 건수 */
    lower: (r: { standing: number; passFolder: number | null; notices: number }) =>
      r.standing === 0
        ? '꺼도 새로 합격이 되는 판정은 없습니다.'
        : [
            `재검 ${r.standing}건이 합격이 됩니다. 두 번째 확인을 기다리던 합격이 확정되고, 이 확인을 기다리느라 멈췄던 자동 합격의 근거도 다시 셉니다.`,
            r.passFolder === null
              ? '출력 폴더를 지금 읽을 수 없어 옮길 파일 수를 알 수 없습니다. 이 판정의 파일은 폴더를 다시 읽을 수 있을 때 합격 폴더로 옮깁니다.'
              : r.passFolder > 0 && `이 판정의 파일 ${r.passFolder}건은 합격 폴더로 옮깁니다.`,
            r.notices > 0
              ? `통보 주소에 합격 통보 ${r.notices}건을 보냅니다.`
              : '통보 주소에 새로 보내는 합격 통보는 없습니다.',
          ]
            .filter(Boolean)
            .join(' '),
    lowerLoading: '끄면 몇 건이 다시 합격이 되는지 계산하는 중…',
    lowerUnknown:
      '끄면 다시 합격이 되는 판정의 건수를 확인하지 못했습니다. 적용하면 두 번째 확인을 기다리던 합격이 확정되고, 그 파일은 합격 폴더로 옮기며, 통보 주소에 합격으로 통보합니다.',
    raiseLoading: '켜면 이미 내린 합격 중 몇 건이 재검이 되는지 계산하는 중…',
    raiseUnknown:
      '켜면 재검이 되는 합격의 건수를 확인하지 못했습니다. 적용하면 한 사람이 확정한 합격은 두 번째 확인을 기다리고, 합격 폴더의 파일은 재검 폴더로 옮기며, 통보 주소에 합격으로 통보한 판정은 재검으로 정정 통보를 보냅니다.',
    now: (p: number) => `지금 ${p ? '켜짐' : '꺼짐'}`,
    nowHint: (p: number) => `지금은 ${p ? '켜져' : '꺼져'} 있습니다.`,
    apply: '설정 적용',
    saved: (p: number, time: string) => `두 사람 확인을 ${p ? '켰습니다' : '껐습니다'} · ${time}`,
    copiesWait: (n: number) => `현재 판정의 폴더로 옮기지 못한 사본 ${n}건이 있습니다.`,
    copiesOpen: '운영 현황에서 확인',
    disagreements: '이견이 있는 사진',
    photo: '사진',
    photoState: '상태',
    label: '반려한 이름표',
    noName: '이름 없는 사진',
    toSettle: '정리 대기',
    toSettleWho: '담당자나 관리자가 사진을 열어 이견을 정리해야 합니다.',
    settled: '정리함 · 다른 한 사람의 양품 확인 대기',
    /** 정리한 사람도 불합격을 낸 사람도 아닌 사람의 양품이 하나 더 있어야 한다 */
    settledWho: (rejecters: string[], settler: string | null) =>
      `불합격을 낸 ${rejecters.length ? `${rejecters.join(', ')}님` : '사람'}이 판정을 거두거나, ${settler ? `정리한 ${settler}님` : '정리한 사람'}이 아닌 다른 한 사람이 양품으로 확인해야 합격이 됩니다.`,
    when: '날짜',
    first: '먼저 확인한 사람',
    second: '다시 확인한 사람',
    comment: '의견',
    basis: '첫 확인자의 이름과 의견',
    /** 이름표의 두 번째 확인은 첫 이름표를 보고 한다 */
    basisLabel: '이름표 확인',
    noComment: '의견 없음',
    empty:
      '이견이 있는 사진이 없습니다. 두 번째 확인이나 검사 화면에서 사람들의 판정이 다르면 여기에 표시하고, 이견이 없어지면 뺍니다.',
    blind: '첫 확인자의 이름과 의견을 표시하지 않고 확인',
    blindHint:
      '켜 두면 두 번째 의견을 낼 수 있는 사람에게 본인 판정을 저장할 때까지 첫 확인자의 이름과 의견을 표시하지 않습니다. 판정 시각, 메모, 이력도 함께 표시하지 않습니다. 합격으로 판정해 기다리는 사진은 검사자에게 일반 재검으로 나오고, 프로젝트 담당자와 관리자에게는 두 번째 확인을 맡은 동안 표시하지 않습니다. 저장한 판정이 첫 의견과 같으면 동의로, 다르면 다른 의견으로 기록합니다. 사진의 현재 판정과 장수는 모든 사람에게 같습니다. 불합격은 바로 불합격으로, 합격은 두 번째 확인을 마칠 때까지 재검으로 표시하므로 첫 판정을 알 수 있습니다. 선별 검사의 두 사람 확인에는 적용하지 않습니다.',
    blindNow: (on: boolean) => `첫 확인자의 이름과 의견 표시${on ? ' 안 함' : ''}`,
    blindSaved: (on: boolean, time: string) =>
      `첫 확인자의 이름과 의견을 ${on ? '표시하지 않도록' : '표시하도록'} 바꿨습니다 · ${time}`,
    blindChanged:
      '설정이 다른 곳에서 바뀌었습니다. 현재 설정을 불러왔습니다. 다시 확인한 뒤 바꾸십시오.',
    part: '부품 직접 확인만으로 합격 허용',
    partHint:
      '라인 기록에 적용합니다. 켜 두면 부품을 직접 확인한 사람이 확인한 내용을 적어 첫 합격을 기록할 수 있고, 기록에는 부품 직접 확인으로 표시됩니다. 끄면 이 계정에 사진을 보여 준 기록이 있는 합격만 받습니다. 두 번째 확인과 검사 사진에는 켜져 있어도 적용하지 않습니다.',
    partNow: (on: boolean) => (on ? '부품 직접 확인 합격 허용' : '부품 직접 확인 합격 허용 안 함'),
    partSaved: (on: boolean, time: string) =>
      `부품 직접 확인만으로 합격을 ${on ? '허용하도록' : '허용하지 않도록'} 바꿨습니다 · ${time}`,
  },

  pace: {
    title: '검토 속도',
    lead: '비운영 검사에서 내린 판정도 포함합니다. 사람별로 기간 안에 내린 판정 수, 사진이 화면에 나온 뒤 1초 안에 내린 판정 수, 표시 시간을 측정하지 않은 판정 수(표시 시간이 없는 API 요청이나 이전 화면에서 내린 판정)를 셉니다. 1초 안의 판정이 많으면 사진을 충분히 보지 않았을 수 있습니다. 합격은 서버가 이 계정에 사진을 보낸 지 0.4초가 지났고, 측정한 표시 시간도 0.4초 이상일 때만 받습니다.',
    period: '기간',
    days: (n: number) => `최근 ${n}일`,
    reviewer: '검토자',
    decisions: '판정',
    fast: '1초 안',
    unmeasured: '측정 안 됨',
    count: (n: number) => n.toLocaleString('ko-KR'),
    empty: '이 기간에 기록된 사람의 판정이 없습니다.',
    unreadable: (n: number) =>
      `전체 판정 기록 중 ${n.toLocaleString('ko-KR')}건을 읽지 못했습니다. 이 기간의 판정 수가 실제보다 적을 수 있습니다.`,
    readError: (reason: string) => `검토 속도 기록을 읽지 못했습니다. ${reason}`,
  },

  copies: {
    summary: '합격 사본 확인 이력',
    note: '합격 폴더에 없던 사본과 등록 해제한 폴더에 남은 사본의 조치 내용을 봅니다.',
    removed: (folder: string, file: string) =>
      `등록 해제한 폴더 '${folder}'에서 꺼낸 사본 · ${file}`,
    lead: '프로젝트 접근 이력에 남은 최근 최대 10,000건 중 확인 기록을 최신순으로 표시합니다.',
    failed: '합격 사본 확인 이력을 읽지 못했습니다.',
    empty: '보관된 이력에 합격 사본을 확인한 기록이 없습니다.',
    when: '기록 시각',
    who: '기록한 사람',
    target: '검사와 사진',
    action: '확인한 내용',
    more: (n: number) => `이전 기록 ${num(n)}건 더 보기`,
  },
  claims: {
    summary: '맡은 확인',
    note: '누가 언제부터 맡았는지 봅니다.',
    noteCount: (n: number) => `${n.toLocaleString('ko-KR')}건 맡음`,
    lead: '맡은 지 30분이 지나면 자동으로 풀립니다. 담당자와 관리자는 다른 사람이 맡은 항목을 넘겨받거나 풀 수 있습니다.',
    free: '맡기 해제',
    freeAria: (kind: string, who: string) => `${who}님이 맡은 ${kind} 맡기 해제`,
    freed: (who: string, kind: string, time: string) =>
      `${who}님이 맡은 ${kind}${particle(kind, '을/를')} 풀었습니다 · ${time}`,
    what: '확인할 일',
    target: '대상',
    who: '맡은 사람',
    since: '맡은 때',
    until: '자동 해제',
    me: '나',
    sinceValue: (time: string, minutes: number) =>
      minutes < 1 ? `${time} · 방금` : `${time} · ${minutes}분 전`,
    photo: (id: string) => `사진 ${id}`,
    run: (id: string) => `검사 ${id}`,
    photoNamed: (name: string) => name,
    runNamed: (run: string, photo: string | null) => (photo ? `${run} · ${photo}` : run),
    take: '넘겨받기',
    takeAria: (kind: string, who: string) => `${who}님이 맡은 ${kind} 넘겨받기`,
    noteLabel: '메모',
    noteHint: '선택. 넘겨받는 이유는 접근 이력에 함께 남습니다.',
    confirm: '넘겨받기',
    cancel: '취소',
    taken: (who: string, kind: string, time: string) =>
      `${who}님이 맡은 ${kind}${particle(kind, '을/를')} 넘겨받았습니다 · ${time}`,
    open: '확인 시작',
    empty: '지금 맡은 사람이 있는 확인이 없습니다.',
    failed: '맡은 확인을 불러오지 못했습니다.',
  },

  connections: {
    summary: '라인 연동',
    note: '라인 키와 통보 방식(웹훅, 메일)을 확인합니다.',
    what: '연결',
    state: '상태',
    who: '설정한 사람',
    keys: '라인 키',
    keysOn: (n: number) => `사용 중 ${num(n)}개`,
    hook: '통보(웹훅)',
    on: '켜짐',
    off: '없음',
    whoUnknown: '기록 없음',
    lead: '키 수는 회수하지 않은 라인 키의 수입니다. 장비의 사진 도착과 입력 중지 여부는 운영 현황에서 확인하십시오.',
    failed: '라인 연동 상태를 읽지 못했습니다.',
    /** 라인 연동을 제공하지 않는 버전 */
    notices: {
      summary: '통보 설정',
      note: '통보 방식(웹훅, 메일)을 확인합니다.',
      failed: '통보 설정을 읽지 못했습니다.',
      keysLeft: (n: number) => `회수하지 않음 ${num(n)}개`,
    },
    overview: '운영 현황',
    manage: '관리 화면에서 바꾸기',
  },

  refused: {
    title: '프로젝트 설정은 담당자가 바꿉니다',
    refresh: '내 권한 다시 확인',
    body: (role: string) =>
      `이 프로젝트에서 내 역할은 ‘${role}’입니다. 설정이나 역할을 바꾸려면 프로젝트 담당자나 서버 관리자에게 요청하십시오.`,
    back: '오늘로',
  },
} as const;

export const modelHold = {
  count: (n: number) => `합격 ${num(n)}장 보류`,
  unknown: '보류 사유와 조치 방법을 프로젝트 담당자에게 확인하십시오.',
  reason: {
    model_not_designated: '운영 모델이 바뀌었습니다. 현재 운영 모델을 확인하십시오.',
    pass_rule_changed: '판정 기준이나 자동 합격 목표가 바뀌었습니다. 저장한 기준을 확인하십시오.',
    normal_label_required: '양품 이름표가 없습니다. 양품 이름표를 지정하십시오.',
    normal_label_changed: '양품 이름표가 바뀌었습니다. 학습 때의 이름표와 대조하십시오.',
    inspection_region_hidden: '검사 영역에 가린 곳이 있습니다. 가린 영역을 확인하십시오.',
    inspection_region_changed: '검사 영역이 바뀌었습니다. 현재 영역으로 모델을 다시 평가하십시오.',
    inspection_region_unreadable:
      '판정 당시의 검사 영역을 읽을 수 없습니다. 영역 설정을 확인하십시오.',
    model_files_changed:
      '운영 모델 파일이 없거나 바뀌었습니다. 확인된 사본을 복원하고 모델을 다시 지정하십시오.',
    learning_check_failed:
      '운영 모델의 학습 성과를 자동으로 확인하지 못했습니다. 다시 학습한 모델을 운영 모델로 지정하십시오.',
    model_files_unconfirmed:
      '운영 모델 파일이 판정 당시와 같은지 확인할 수 없습니다. 모델 파일을 확인하십시오.',
    pass_candidate_held:
      '저장한 평가가 자동 합격 기준에 미치지 못합니다. 평가 결과를 확인하십시오.',
    label_added_after_training:
      '학습 뒤 새 불량 이름표가 추가되었습니다. 평가 근거를 확인하고 다시 학습하십시오.',
  } as Record<string, string>,
  link: {
    model: '운영 모델 확인',
    settings: '자동 합격 기준 확인',
    region: '검사 영역 확인',
    evidence: '자동 합격 근거 확인',
    normal: '양품 이름표 확인',
  },
  available: '직접 확인할 수 있는 사진만 셉니다. 다른 사람이 맡은 사진은 열 수 없습니다.',
  unavailable:
    '현재 이 목록에서 직접 확인할 수 있는 재검 사진이 없습니다. 위의 보류 사유를 확인하십시오.',
  fileWarning:
    '운영 모델 파일이 판정 당시와 같은지 확인할 수 없습니다. 이전에 자동으로 합격한 사진을 한 장씩 확인하십시오.',
} as const;

export const queue = {
  preparing: '이전 결정 기록을 정리하는 중입니다. 잠시 후 자동으로 다시 확인합니다.',
  notInTime: '서버가 제한된 시간 안에 내용을 읽지 못했습니다. 잠시 후 자동으로 다시 확인합니다.',
  overdue: '읽은 지 10초가 지나 이전 내용을 표시하지 않습니다. 자동으로 다시 확인합니다.',
  /** 오늘의 확인 목록은 할 수 있는 일로 나눈다: 검사 사진(재검)이 먼저, 그다음 이름표 */
  loading: '재검과 이름표 확인 목록을 불러오고 있습니다.',
  partial: '불러온 항목',
  totalsOnly: '불러온 항목만 표시합니다. 검사 요약에서 확인한 재검 수입니다.',
  progress: (loaded: number, total: number) =>
    `프로젝트 ${num(total)}개 중 ${num(loaded)}개를 불러왔습니다. 불러온 항목만 표시합니다.`,
  /** 읽을 수 없는 검사의 사진은 목록과 건수에 없다. 이름은 운영 현황의 안내 '읽을 수 없는 검사가 있습니다'에 있다 */
  leftOut: (project: string, inspections: number, photos: number) =>
    photos
      ? `${project}: 읽을 수 없는 검사 ${num(inspections)}건의 사진 ${num(photos)}장은 이 목록에 없습니다.`
      : `${project}: 읽을 수 없는 검사 ${num(inspections)}건은 이 목록에서 확인하지 못했습니다.`,
  leftOutLink: '운영 현황에서 검사 확인',
  titleReview: '재검 확인',
  scope:
    '이 목록에서는 다른 사람이 맡은 사진을 뺍니다. 검사를 열면 그 검사의 확인 대기를 모두 셉니다.',
  /** 한 사람이 불합격으로 확정한 사진의 두 사람 확인. 이미 불합격이므로 재검에 넣지 않는다. */
  titleRejects: '불합격 두 번째 확인',
  rejectsNote:
    '한 사람이 불합격으로 확정한 사진을 다른 사람이 한 번 더 확인합니다. 이미 불합격이므로 재검 건수에는 들어 있지 않습니다.',
  titleLabels: '이름표 확인',
  claimRule: '맡은 항목은 다른 사람의 목록에서 빠지고, 맡은 지 30분이 지나면 자동으로 풀립니다.',
  filter: '확인할 일',
  all: '전체',
  kinds: {
    photo: '이름표 확인',
    proposal: '제안 확인',
    inspection: '재검',
    line: '라인 재검',
    blocked: '다시 확인',
    expert: '전문가 확인',
    second: '두 사람 확인',
    correction: '이름표 확인 요청',
  },
  /** 사진을 보관하지 않은 라인 기록의 묶음. 사진이 있는 라인 재검과 따로 센다. */
  lineNoPhoto: '사진 없는 라인 재검',
  lineNoPhotoWhy: '사진이 보관되지 않았거나 읽을 수 없어 부품을 직접 확인합니다',
  count: (n: number) => `${n.toLocaleString('ko-KR')}건`,
  countPhotos: (n: number) => `${n.toLocaleString('ko-KR')}장`,
  mine: (n: number) => (n > 1 ? `내가 맡음 ${num(n)}건` : '내가 맡음'),
  mineSince: (n: number, time: string) =>
    `${n > 1 ? `내가 맡음 ${num(n)}건` : '내가 맡음'} · ${time}부터`,
  open: '맡은 사람 없음',
  firstBy: (who: string) => `${who}님이 먼저 확인함`,
  firstPhoto: (detail: string) => `첫 사진 · ${detail}`,
  independent: '독립 표시',
  because: (why: string) => `요청 이유: ${why}`,
  /** 사람들의 의견이 갈린 사진의 묶음과, 그 단추가 여는 사진 */
  disputed: '의견이 갈린 사진',
  opens: (no: string | null, name: string | null) =>
    [no && `No. ${no}`, name].filter(Boolean).join(' · '),
  blockedWhy: '이전 판정을 그대로 적용할 수 없습니다. 판정 근거를 다시 확인하십시오.',
  claim: '맡고 확인 시작',
  resume: '계속 확인',
  release: '맡기 해제',
  claimAria: (kind: string, project: string) => `‘${project}’ ${kind} 맡고 확인 시작`,
  resumeAria: (kind: string, project: string) => `‘${project}’ ${kind} 계속 확인`,
  releaseAria: (kind: string, project: string) => `‘${project}’ ${kind} 맡기 해제`,
  released: '맡기를 해제했습니다.',
  showAll: (title: string, n: number) => `${title} 목록 모두 보기 (${num(n)}개)`,
  showFewer: (title: string) => `${title} 목록 처음 5개만 보기`,
  missing: '확인하지 못한 프로젝트',
  missingCount: (n: number) => `확인하지 못한 프로젝트 ${num(n)}개 보기`,
  missingPhoto: '재검할 사진의 검사 기록을 확인할 수 없습니다. 담당자에게 문의하십시오.',
  missingChecking: '업그레이드 확인을 진행하는 중입니다. 확인이 끝난 뒤 다시 읽으십시오.',
  failed: '일부 프로젝트의 할 일을 불러오지 못했습니다.',
  allFailed: '재검과 이름표 확인 목록을 불러오지 못했습니다.',
} as const;

export const expertCheck = {
  send: '전문가 확인 요청',
  title: '전문가 확인 요청',
  reason: '확인이 필요한 이유',
  sent: '담당자에게 확인을 요청했습니다.',
  save: '목록에 추가',
  localTitle: '전문가 확인 메모',
  localHint: '나중에 직접 확인할 내용을 기록합니다. 다른 사람에게 전송되지 않습니다.',
  saved: '오늘의 ‘전문가 확인’ 목록에 추가했습니다.',
  next: '다른 내용 추가',
  noteHint: '선택 사항입니다. 확인 결과를 기록할 수 있습니다.',
} as const;

export const claim = {
  title: '내가 맡은 확인',
  noLongerMine: '이 사진의 확인이 끝났거나 맡은 사람이 바뀌었습니다.',
  refreshFailed: '이 사진을 누가 맡았는지 확인하지 못했습니다.',
  firstBy: (who: string, decision: string) => `${who}님이 먼저 확인한 판정: ${decision}`,
  order: (total: number) => `남은 요청 1 / ${total.toLocaleString('ko-KR')}`,
  decisions: { confirmed: '확인 완료', OK: '합격', NG: '불합격' } as Record<string, string>,
  reason: (why: string) => `요청 이유: ${why}`,
  note: '의견',
  noteHint: '선택. 다른 의견이면 이유를 적어 두십시오.',
  agree: '판정에 동의',
  disagree: '다른 의견',
  resolve: '확인 완료',
  release: '맡기 해제',
} as const;

/** 역할 때문에 일부만 보이는 화면 */
export const limited = {
  roleNote: (role: string) => `내 역할: ${role}`,
  train: {
    title: '학습',
    heading: '학습은 담당자와 팀원이 시작합니다',
    body: '이 역할로는 학습을 시작하거나 설정을 바꿀 수 없습니다. 사진과 결과는 볼 수 있습니다.',
    photos: '사진과 이름표 보기',
    result: '결과 확인',
  },
  photos: {
    title: '사진과 이름표',
    lead: '사진과 이름표를 볼 수 있습니다. 바꾸는 일은 라벨러와 담당자가 합니다.',
    jump: '사진 번호',
    show: '사진 열기',
    unreviewed: '미확인',
    reviewed: '확인함',
    good: '양품',
    boxes: (n: number) => `박스 ${num(n)}개`,
    mask: '마스크',
    filter: '표시할 불량 종류',
    allKinds: '모든 불량 종류',
    showBoxes: '박스 보기',
    hideBoxes: '박스 숨기기',
    showMask: '마스크 보기',
    hideMask: '마스크 숨기기',
    changed: '사진 목록이 바뀌어 이 쪽에 표시할 사진이 없습니다.',
    reset: '처음부터 보기',
    target: '두 번째로 확인할 사진입니다. 위에서 판정에 동의하거나 다른 의견을 남기십시오.',
    label: '이름표',
    noLabel: '이름표 없음',
    empty: '아직 사진이 없습니다. 담당자가 사진을 올리면 여기에 표시됩니다.',
    range: (a: number, b: number, n: number) =>
      `${num(a)}–${num(b)} / ${n.toLocaleString('ko-KR')}장`,
    prev: '이전',
    next: '다음',
  },
  result: {
    title: '결과 확인',
    figures: '평가 상세 수치',
    noModel: '아직 학습한 모델이 없습니다. 담당자가 학습을 마치면 결과가 여기에 표시됩니다.',
    runs: '검사 기록',
    run: '검사',
    source: '사진',
    when: '시작',
    open: '열기',
    folder: (name: string) => `폴더 ${name}`,
    uploaded: (n: number) => `올린 사진 ${num(n)}장`,
    noRuns:
      '열 수 있는 검사 기록이 없습니다. 폴더 검사를 시작하려면 팀원이나 담당자에게 요청하십시오.',
    waitReview: '검사 기록이 표시되면 ‘열기’를 눌러 재검할 사진을 확인하십시오.',
    reloadRuns: '검사 기록 다시 불러오기',
    operate: '운영',
    operateLead: '검사 기록, 재검 확인, 운영 모델과 결정 기록은 운영에서 봅니다.',
    operateOpen: '운영으로',
    drift: '변화 감지',
    driftLead: '운영 모델의 현장 판정이 평소와 달라졌는지 날마다 봅니다.',
    driftOpen: '변화 감지 보기',
  },
  rows: {
    title: '검사 결과',
    readOnly: '현재 역할로는 검사 결과를 볼 수 있습니다. 판정을 확정할 권한은 없습니다.',
    back: '검사 목록',
    status: '상태와 처리량',
    number: '번호',
    photo: '사진',
    verdict: '판정',
    open: '확인',
    openAria: (name: string) => `${name} 확인`,
    /** 판정할 것이 남지 않은 사진: 여는 것뿐이다 */
    view: '보기',
    viewAria: (name: string) => `${name} 보기`,
    more: '더 보기',
    empty: '이 검사에는 사진이 없습니다.',
    claimed: '맡은 검사 사진',
    linked: '검사 기록의 사진',
    toResult: '검사 결과로',
    blind: '표본 확인 사진이므로 모델 판단을 보이지 않습니다.',
    linkNotFound:
      '해당 사진을 찾을 수 없습니다. 검사 목록에서 검사 번호와 사진 번호를 확인하십시오.',
    notFound: '맡은 사진을 이 검사에서 찾을 수 없습니다. 이미 다른 곳에서 확정했을 수 있습니다.',
  },
} as const;
