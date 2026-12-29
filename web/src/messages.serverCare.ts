/**
 * 관리자가 화면에서 하는 서버 관리: 백업 시작, 보관 개수, 복원 점검, 출력 사본의 보관 기한, 업그레이드 준비.
 * 어조는 합니다체, 버튼·제목은 짧은 명사구. 용어는 messages.ts의 용어집을 따른다.
 */
import type { BackupControls, UpgradeReadiness } from './api/generated';
import { josa } from './domain/josa';

const ko = (n: number) => n.toLocaleString('ko-KR');
/** 측정하지 않은 수를 0으로 표시하지 않는다. */
const known = (n: number | null | undefined) => (n == null ? '—' : ko(n));
type Work = UpgradeReadiness['runningWork'];
type Block = NonNullable<BackupControls['start']['blockedBy']>;
type DrillState = NonNullable<BackupControls['drill']>['state'];

const hours = (seconds: number) => {
  const h = Math.round(seconds / 3600);
  return h >= 48 && h % 24 === 0 ? `${ko(h / 24)}일` : `${ko(h)}시간`;
};

/** 백업이 서비스를 멈출 때 만나는 작업 */
const work = (w: Work) =>
  [
    w.training ? `학습 ${ko(w.training)}건` : '',
    w.inspections ? `검사 ${ko(w.inspections)}건` : '',
    w.other ? `그 밖의 작업 ${ko(w.other)}건` : '',
  ]
    .filter(Boolean)
    .join(' · ');

export const care = {
  password: '본인 비밀번호',
  passwordHint:
    '본인 확인에만 사용하며 저장하지 않습니다. 실행한 사람과 시각은 감사 기록에 남습니다.',
  failed: '요청을 처리하지 못했습니다. 화면을 다시 읽어 상태를 확인하십시오.',
  copy: '명령 복사',
  copied: '복사했습니다.',
  copyFailed: '복사하지 못했습니다. 명령을 직접 선택해 복사하십시오.',
  working: '처리 중',
  by: (name: string | null | undefined, when: string | null) =>
    [name, when].filter(Boolean).join(' · '),
};

export const schedule = {
  interval: '예약 간격',
  every: (seconds: number | null | undefined) =>
    seconds == null
      ? '확인 불가'
      : seconds === 86400
        ? '하루 한 번'
        : `최대 ${hours(seconds)} 간격`,
  alert: '기한 초과 알림',
  alertAfter: (seconds: number | null | undefined) =>
    seconds == null
      ? '확인 불가. 아래 ‘설치 담당자용’의 설정을 확인하십시오.'
      : seconds > 0
        ? `마지막 성공 후 ${hours(seconds)}이 지나면 알림`
        : '꺼짐',
  alertShort:
    '알림 기한이 예약 간격보다 짧아 백업이 제때 끝나도 기한 초과로 알립니다. 설치 담당자에게 알림 기한을 예약 간격보다 길게 바꾸도록 요청하십시오.',
  /** 명령과 환경 변수 이름은 이 접힘에만 둔다 */
  installer: '설치 담당자용',
  scheduleNote: '서버에서 이 명령으로 백업 예약을 확인하거나 켭니다.',
  alertSetting:
    '서비스 환경 파일에서 기한 초과 알림의 기한은 MODU_BACKUP_MAX_AGE_SECONDS(초), 예약 백업 보관 개수는 MV_BACKUP_KEEP입니다.',
  running: '백업이 진행 중입니다.',
  reason: '실패 사유',
  noReason: '사유 기록 없음. 서버의 백업 로그를 확인하십시오.',
  cut: (when: string | null) =>
    `${when ? `${when} ` : ''}예약 백업이 결과 없이 끝나 실패로 표시합니다. 서버 전원이 꺼졌거나 백업이 강제로 종료되었을 수 있습니다. 서버의 백업 로그를 확인하고 다시 백업하십시오.`,
  ahead:
    '마지막 성공 시각이 서버의 현재 시각보다 늦습니다. 서버 시계가 뒤로 바뀐 것으로 보입니다. 시계를 확인하고 다시 백업하십시오.',
  missing: '설치된 백업 예약이 없습니다. 아래 ‘설치 담당자용’의 명령으로 예약을 설치하십시오.',
  missingNote:
    '이 명령은 서비스를 잠시 멈추고 서비스와 백업 예약을 함께 등록합니다. 서버를 deploy/run으로 직접 실행하고 있다면 먼저 종료하십시오.',
  inactive: '백업 예약이 꺼져 있습니다. 아래 ‘설치 담당자용’의 명령으로 예약을 켜십시오.',
  other:
    '이 계정에 설치된 백업 예약은 다른 데이터 폴더를 백업합니다. 아래 ‘설치 담당자용’의 명령으로 예약 설정을 확인하십시오.',
  unknown: '예약 상태를 확인하지 못했습니다. 아래 ‘설치 담당자용’의 명령으로 확인하십시오.',
  requestedBy: (name: string) => `${name} 실행`,
};

export const startBackup = {
  title: '지금 백업',
  lead: '예약 백업과 같은 작업을 바로 시작합니다. 백업하는 동안 서비스가 멈추며, 끝나면 자동으로 다시 시작합니다.',
  effect: (seconds: string | null, size: string | null) =>
    [
      seconds
        ? `최근 백업에는 ${josa(seconds, '이/가')} 걸렸습니다.`
        : '최근 백업의 소요 시간을 알 수 없습니다.',
      size ? `파일 크기는 약 ${size}입니다.` : '',
    ]
      .filter(Boolean)
      .join(' '),
  line: '서비스가 멈춘 동안 라인의 판정 요청에 응답하지 않습니다. 실시간 검사와 진행 중인 검사는 다시 시작한 뒤 이어집니다.',
  work: (w: Work) => `지금 실행 중 · ${work(w)}`,
  accept: (w: Work) =>
    `실행 중인 ${[w.training ? `학습 ${ko(w.training)}건` : '', w.other ? `작업 ${ko(w.other)}건` : ''].filter(Boolean).join('과 ')}이 중단되며 자동으로 다시 시작하지 않는다는 것을 확인했습니다.`,
  submit: '백업 시작',
  started:
    '백업을 시작했습니다. 곧 서버 연결이 끊어지며, 백업이 끝나면 다시 연결됩니다. 이 화면을 열어 두면 결과를 표시합니다.',
  done: {
    succeeded: '백업이 끝났습니다.',
    failed: '백업이 실패했습니다. 최근 백업의 실패 사유를 확인하십시오.',
  },
  blocked: {
    no_team: '팀 서버에서만 백업을 시작할 수 있습니다.',
    schedule_unknown: '예약 상태를 확인할 수 없어 화면에서 백업을 시작할 수 없습니다.',
    no_schedule: '백업 예약을 설치하면 화면에서 백업을 시작할 수 있습니다.',
    other_installation: '설치된 예약이 다른 데이터 폴더를 백업하므로 화면에서 시작할 수 없습니다.',
    not_the_service:
      '이 서버가 설치된 서비스로 실행되고 있지 않습니다. 백업이 서버를 멈추고 다시 시작할 수 없으므로 서버에서 직접 백업하십시오.',
    backup_running: '백업이 진행 중입니다.',
    maintenance_running: '서버에서 백업 또는 업그레이드가 진행 중입니다.',
    drill_running: '복원 점검이 끝나거나 취소된 뒤에 시작할 수 있습니다.',
    disk_nearly_full: '다음 백업을 저장할 공간이 부족하여 시작할 수 없습니다.',
  } satisfies Record<Block, string>,
};

export const keep = {
  title: '보관 개수',
  lead: (upgrades: number | null | undefined) =>
    `예약 백업이 성공할 때마다 오래된 예약 백업을 지우고 이 개수만 남깁니다. ${upgrades ? `업그레이드 전 백업은 최근 ${ko(upgrades)}개를 남깁니다. ` : ''}직접 만든 백업은 지우지 않습니다.`,
  label: '예약 백업 보관 개수',
  current: (count: number) => `현재 ${ko(count)}개`,
  saved: (who: string) => `이 화면에서 저장한 값입니다. ${who}`,
  environment: '설치 설정의 값입니다. 지정하지 않으면 7개입니다.',
  precedence: (environment: number | null | undefined) =>
    `이 화면에서 저장한 값이 설치 설정${environment ? `(${ko(environment)}개)` : ''}보다 우선합니다.`,
  size: (count: number, size: string) =>
    `${ko(count)}개를 보관하면 최근 백업 기준 약 ${size}가 필요합니다.`,
  fewer: (files: number | undefined, to: number) =>
    `다음 예약 백업이 성공하면 새 백업을 포함해 최근 예약 백업 ${ko(to)}개를 남기고 그보다 오래된 예약 백업을 지웁니다. ${files == null ? '현재 백업 파일 수를 확인할 수 없습니다.' : `현재 백업 폴더의 파일은 모두 ${ko(files)}개입니다.`} 지운 백업은 되돌릴 수 없습니다.`,
  invalid: '1부터 9,999까지의 정수를 입력하십시오.',
  submit: '저장',
  clear: '설치 설정 값 사용',
  done: '보관 개수를 저장했습니다. 다음 예약 백업부터 적용합니다.',
  locked: '이 서버의 백업 예약을 확인할 수 있을 때 바꿀 수 있습니다.',
  broken: '보관 개수를 확인할 수 없어 예약 백업이 중단됩니다. 보관 개수를 다시 저장하십시오.',
};

export const drill = {
  title: '복원 점검',
  lead: '가장 최근 백업을 임시 폴더에 복원하여 백업에 기록된 사진·모델·판정 수량, 파일 해시, 검사 기록과 감사 기록, 계정과 권한을 대조한 뒤 임시 폴더를 지웁니다. 서비스를 멈추지 않으며 운영 데이터를 읽거나 바꾸지 않습니다.',
  scope:
    '비밀 파일, 데이터 폴더 밖의 검사 폴더, 새 서버에서의 실제 시작은 확인하지 않습니다. 디스크와 CPU를 함께 쓰므로 검사량이 적은 시간에 실행하십시오.',
  submit: '복원 점검 시작',
  cancel: '점검 취소',
  last: '마지막 점검',
  none: '복원 점검 기록이 없습니다.',
  state: {
    running: '진행 중',
    succeeded: '일치',
    unverified: '대조 기준 부족',
    failed: '실패',
    interrupted: '중단됨',
    cancelled: '취소됨',
  } satisfies Record<DrillState, string>,
  running: '복원 점검을 진행하는 중입니다. 다른 화면으로 이동해도 계속됩니다.',
  note: {
    unverified:
      '복원은 끝났지만 이전 형식의 백업이라 일부 항목을 대조할 기준이 없습니다. 새로 백업한 뒤 다시 점검하십시오.',
    failed:
      '이 백업으로는 복원하지 못할 수 있습니다. 사유를 확인하고 새로 백업한 뒤 다시 점검하십시오.',
    interrupted: '서버가 종료되어 점검을 마치지 못했습니다. 다시 점검하십시오.',
  } as Partial<Record<DrillState, string>>,
  archive: '점검한 백업',
  notLatest:
    '가장 최근 백업 파일이 서버의 백업 폴더에 없어 그 이전 백업을 점검했습니다. 최근 백업 파일의 위치를 확인하십시오.',
  result: '복원한 수량',
  counts: (d: NonNullable<BackupControls['drill']>) =>
    `프로젝트 ${known(d.projects)}개 · 사진 ${known(d.photos)}장 · 모델 ${known(d.models)}개 · 판정 ${known(d.decisions)}건`,
  took: '소요 시간',
  reason: '사유',
  leftover: '임시 폴더를 모두 지우지 못했습니다. 서버를 다시 시작하면 한 번 더 지웁니다.',
  locked: '백업 파일이 없으면 점검할 수 없습니다. 먼저 백업하십시오.',
};

export const copies = {
  title: '출력 사본 보관 기한',
  lead: '검사할 때 등록한 출력 폴더에 복사한 사진을 보관할 기간입니다. 기한이 지난 사본은 한 시간 간격으로 확인하여 지웁니다. 프로젝트에 보관한 원본 사진과 판정 기록은 지우지 않습니다.',
  loading: '보관 기한을 읽는 중입니다.',
  loadFailed: '보관 기한을 읽지 못했습니다.',
  label: '보관 일수',
  labelHint: '0으로 저장하면 자동으로 지우지 않습니다.',
  current: (days: number) => (days ? `현재 ${ko(days)}일` : '현재 자동으로 지우지 않음'),
  saved: (who: string) => `이 화면에서 저장한 값입니다. ${who}`,
  environment: '설치 설정의 값입니다.',
  installer: '설치 담당자용',
  installerNote: '설치 설정은 서비스 환경 파일의 MODU_INSPECTION_COPY_RETENTION_DAYS(일)입니다.',
  precedence: (days: number | null | undefined) =>
    `이 화면에서 저장한 값이 설치 설정${days == null ? '' : `(${ko(days)}일)`}보다 우선합니다. 서비스를 다시 시작하지 않아도 한 시간 안에 적용됩니다.`,
  marked:
    '보관 기한은 저장한 뒤에 만든 사본에 적용합니다. 서버가 저장하면서 기록한 사본만 지웁니다. 이전 버전이 만들었거나 저장하는 도중에 서버가 멈춘 사본처럼 기록이 없는 사본은 이 기한에 포함할 수 없으며, 장수를 아래 ‘검사 사본 정리’에 표시합니다.',
  covers: (at: string) => `${at} 뒤에 만든 사본에 적용합니다.`,
  coversAll: (n: number) => `기한을 정할 때 이미 있던 사본 ${ko(n)}장도 포함하여 적용합니다.`,
  left: (n: number) => `그 전에 만든 사본 ${ko(n)}장은 지우지 않습니다.`,
  coversUnknown:
    '보관 기한을 적용한 시각을 확인할 수 없어 사본을 지우지 않고 있습니다. 보관 기한을 다시 저장하십시오.',
  earlier: '이미 있는 사본',
  earlierLead: (n: number | null | undefined) =>
    n == null
      ? '이미 있는 사본의 수를 확인하지 못해 새 기한을 적용할 수 없습니다.'
      : `서버가 기록한 사본 ${ko(n)}장이 이미 있습니다. 새 기한을 적용할지 선택하십시오.`,
  earlierKeep: '저장한 뒤에 만든 사본에만 적용',
  earlierInclude: '이미 있는 사본에도 적용',
  earlierConfirm: (n: number) =>
    `이미 있는 사본 ${ko(n)}장에도 적용합니다. 기한이 지난 사본은 한 시간 안에 지워지며 되돌릴 수 없습니다.`,
  clearNote: (days: number) =>
    `‘설치 설정 값 사용’을 누르면 그 뒤에 만든 사본에 ${ko(days)}일을 적용합니다.`,
  invalid: '0부터 36,500까지의 정수를 입력하십시오.',
  submit: '저장',
  clear: '설치 설정 값 사용',
  done: '보관 기한을 저장했습니다.',
  broken:
    '저장한 보관 기한을 확인할 수 없어 사본을 지우지 않고 있습니다. 보관 기한을 다시 저장하십시오.',
};

export const upgrade = {
  nav: '업그레이드 준비',
  title: '업그레이드 준비',
  lead: '업그레이드, 되돌리기와 운영 데이터 복원은 서비스를 멈추므로 서버에서 명령으로 실행합니다.',
  loading: '업그레이드 준비 상태를 읽는 중입니다.',
  failed: '업그레이드 준비 상태를 읽지 못했습니다.',
  stateTitle: '현재 상태',
  folder: '설치 폴더',
  data: '데이터 폴더',
  version: '실행 중인 버전',
  unknown: '확인 불가',
  installed: (revision: string) =>
    `설치 폴더의 버전(${revision})이 실행 중인 버전과 다릅니다. 서비스를 다시 시작했는지 확인하십시오.`,
  changes: '설치 폴더의 변경',
  changesNone: '없음',
  changesSome: (n: number) => `${ko(n)}개`,
  changesNote:
    '설치 폴더에 변경한 파일이 있으면 업그레이드가 시작되지 않습니다. 서버에서 git status로 확인하십시오.',
  bundle:
    '오프라인 묶음으로 설치한 서버입니다. 업그레이드 도구를 사용할 수 없으므로 새 버전을 다른 빈 폴더에 설치하십시오.',
  space: '여유 공간',
  spaceValue: (free: string, minimum: string) => `${free} · 최소 여유 ${minimum}`,
  spaceLow: (size: string) =>
    `업그레이드 전 백업(약 ${size})을 만들면 최소 여유 공간보다 적게 남습니다. 먼저 공간을 확보하십시오.`,
  spaceUnknown:
    '마지막 백업의 크기를 알 수 없어 업그레이드 전 백업에 필요한 공간을 확인하지 못했습니다. 서버에서 데이터 폴더의 크기와 여유 공간을 비교하십시오.',
  backup: '마지막 백업',
  backupNone: '성공한 백업 기록 없음',
  work: '실행 중인 작업',
  workNone: '없음',
  workValue: work,
  workNote:
    '업그레이드하면 실행 중인 학습은 중단되며 자동으로 다시 시작하지 않습니다. 학습을 마치거나 중지하십시오.',
  maintenance: '서버에서 백업 또는 업그레이드가 진행 중입니다. 끝난 뒤 시작하십시오.',
  checkTitle: '사전 점검',
  checkLead:
    '설치된 버전의 사전 점검을 실행합니다. 데이터를 바꾸지 않습니다. 업그레이드 명령은 서비스를 멈추기 전에 새 버전의 사전 점검을 다시 실행하므로 그 결과를 최종 기준으로 삼으십시오.',
  checkRun: '사전 점검 실행',
  checkRunning: '사전 점검을 진행하는 중입니다.',
  checkNone: '사전 점검 기록이 없습니다.',
  checkAt: '마지막 점검',
  checkOk: '업그레이드할 때 바뀌는 항목이 없습니다.',
  checkFindings: (n: number) => `업그레이드할 때 바뀌는 항목 ${ko(n)}개`,
  checkOmitted: (n: number) =>
    `이 밖에 ${ko(n)}개가 더 있습니다. 서버에서 업그레이드 명령의 출력을 확인하십시오.`,
  checkAck:
    '운영 모델 지정이 해제되는 프로젝트가 있습니다. 목록을 확인하십시오. 아래 업그레이드 명령에는 해제에 동의하는 --ack-pretrained-removal 옵션이 들어 있습니다.',
  checkFailed: '사전 점검을 마치지 못했습니다.',
  checkOther: '다른 버전에서 실행한 점검입니다. 다시 실행하십시오.',
  stepsTitle: '서버에서 실행할 명령',
  stepsLead:
    '서비스 계정으로 서버에 로그인하여 순서대로 실행하십시오. 경로는 이 서버의 값입니다. 업그레이드 도구는 학습 장치와 선택 구성을 설치된 그대로 이어받습니다.',
  upgradeTitle: '소스 저장소로 업그레이드',
  pause: '1. 작업하는 동안 백업 예약을 멈춥니다.',
  run: '2. 새_커밋_SHA를 공급받은 커밋 번호로 바꾸어 실행합니다. 업그레이드 도구가 서비스를 멈추고 백업한 뒤 설치하고 다시 시작합니다. 출력된 이전 커밋과 백업 경로를 보관하십시오.',
  resume: '3. 로그인, 운영 모델, 라인 판정을 확인한 뒤 백업 예약을 다시 켭니다.',
  rollbackTitle: '되돌리기',
  rollback: (previous: string, archive?: string | null) =>
    `이전 버전(${previous})과 그 버전의 데이터로 되돌립니다. ${archive ? `업그레이드할 때 만든 사본이 없으므로 업그레이드 전 백업(${archive})으로 되돌리는 명령을 이어서 안내합니다. ` : ''}되돌리면 사라질 기록과 취소될 변경의 목록이 먼저 나오며, 확인한 뒤 출력된 명령을 다시 실행해야 되돌립니다. 업그레이드 이후의 데이터는 이름을 바꾼 폴더에 남습니다. 백업 예약을 먼저 멈추십시오.`,
  rollbackNone:
    '업그레이드할 때 만든 사본과 업그레이드 전 백업이 없어 되돌릴 버전이 없습니다. 업그레이드하면 이곳에 명령이 표시됩니다.',
  restoreTitle: '운영 데이터 복원',
  restore:
    '가장 최근 백업으로 운영 데이터를 바꿉니다. 백업 이후의 사진과 판정은 복원되지 않으며, 지금의 데이터는 이름을 바꾼 폴더에 남습니다. 다른 백업을 쓰려면 MV_BACKUP_NAME을 바꾸십시오. 복원 후에는 입력 변화 감시를 처음부터 다시 시작합니다.',
  bundleTitle: '받은 설치 파일로 업그레이드',
  bundleCheck:
    '별도로 전달받은 SHA-256과 첫 명령의 출력을 대조한 뒤 묶음을 풀고 파일 목록을 확인합니다. 마지막 명령이 오류 없이 끝나야 합니다. COMMIT-SELECTION은 받은 파일 이름으로 바꾸십시오. 확인을 마친 새 버전은 다른 빈 폴더에 설치합니다.',
  guide: '업그레이드 안내',
};
