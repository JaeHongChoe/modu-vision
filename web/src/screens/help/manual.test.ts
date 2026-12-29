import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { firstGuide, pages } from '../../messages.help';
import { account, newUser } from '../../messages.team';
import { lifecycle } from '../../messages.lifecycle';
import { rateText } from '../../domain/trends';
import { mail, sso } from '../../messages.notify';
import { search, trends } from '../../messages.trends';
import { admin } from '../../messages.admin';
import { serverFolders } from '../../messages.inspect';
import { ownership, permission, settings } from '../../messages.access';
import { evidence } from '../../messages.evidence';
import { evalCharts } from '../../messages.evalcharts';
import {
  assistant,
  board,
  data,
  inspection,
  missCounts,
  modelPackage,
  training,
} from '../../messages';
import { timing } from '../../messages.timing';
import { field as fieldLabels } from '../../messages.field';
import { enhancement } from '../../messages.enhancement';
import { backups, pretrained, summary } from '../../messages.adminSetup';
import { calibration } from '../../messages.calibration';
import { drafts } from '../../messages.assist';
import { prelabelPanel } from '../../messages.editor';
import { home } from '../../messages.home';
import { stats } from '../../messages.labelQuality';
import { gpu, line } from '../../messages.line';
import { assistantLocal } from '../../messages.assistantLocal';
import { operation, overview } from '../../messages.operation';
import { organize } from '../../messages.organize';
import { photoWork } from '../../messages.photowork';
import { region } from '../../messages.region';
import { result2 } from '../../messages.result2';
import { rotated } from '../../messages.rotated';
import { routing } from '../../messages.routing';
import { dataTools, exchange, prelabel } from '../../messages.site';
import { synthetic } from '../../messages.synthetic';
import { trainingState } from '../../messages.trainingState';
import { weak } from '../../messages.weak';
import { headingIds, parseMarkdown, plainText, slugify, type Block, type Inline } from './markdown';
import {
  CARDS,
  cardHelpHref,
  helpFor,
  helpPath,
  pictureUrl,
  resolveLink,
  screenTable,
} from './manual';

const MANUAL = resolve(import.meta.dirname, '../../../../docs/manual');
const read = (slug: string) => readFileSync(join(MANUAL, `${slug || 'README'}.md`), 'utf8');
const ids = (slug: string) => new Set(headingIds(parseMarkdown(read(slug))));

function inlines(blocks: Block[], out: Inline[] = []): Inline[] {
  const walk = (nodes: Inline[]) => {
    for (const n of nodes) {
      out.push(n);
      if (n.kind === 'strong' || n.kind === 'link') walk(n.children);
    }
  };
  for (const b of blocks) {
    if (b.kind === 'heading' || b.kind === 'paragraph') walk(b.children);
    else if (b.kind === 'list') b.items.forEach((item) => inlines(item, out));
    else if (b.kind === 'quote') inlines(b.children, out);
    else if (b.kind === 'table') [b.head, ...b.rows].forEach((row) => row.forEach(walk));
  }
  return out;
}

describe('화면 안의 사용 설명서', () => {
  it('결과의 시험 사진과 비운영 검사를 구별하며 출하 제한을 알린다', () => {
    const guide = read('quick-start').split('## 4. 결과 읽기')[1]!.split('## 5.')[0]!;
    expect(guide).toContain('`시험 사진`은 학습 중에 따로 남겨 둔 사진입니다.');
    expect(guide).toContain('`비운영 검사`는 운영 모델로 지정하지 않은 모델로');
    expect(guide).toContain('결과를 출하 판정이나 자동 합격 근거로 쓰지 마십시오.');
    expect(read('glossary')).toContain('| 비운영 검사 |');
    expect(routing.trial).toContain('운영 모델로 지정하지 않은 모델을 쓰는 비운영 검사');
  });

  it('이름은 제안만 하고 양품 이름표를 사람이 확인하는 방법을 사진 가져오기에서 설명한다', () => {
    const start = read('quick-start')
      .split('## 2. 연습 프로젝트에서 사진 정리')[1]!
      .split('## 3.')[0]!;
    expect(read('glossary')).toContain('| ' + board.normalTitle + ' |');
    expect(start).toContain('`' + board.normalTitle + '`');
    expect(start).toContain('`' + board.normalAsk + '`');
    expect(start).toContain('제안만으로는 저장하지 않으므로');
    expect(start).not.toContain('자동으로 선택');
    expect(start).toContain('`' + board.normalNone + '`');
    expect(start).toContain('`' + board.normalSave + '`');
    expect(start).toContain('자동 합격 조건은 따로 충족해야 합니다');
  });

  it('첫 관리자 설치부터 CPU 시험 실행과 관리자 복구까지 같은 명령으로 안내한다', () => {
    const guide = read('references').split('## 로그인 유지 시간 설정')[0]!;
    const deploy = readFileSync(join(MANUAL, '../deploy.md'), 'utf8');
    const installer = readFileSync(join(MANUAL, '../../deploy/install'), 'utf8');
    for (const text of [guide, deploy]) {
      expect(text).toContain('두 번 입력');
      expect(text).toMatch(
        /CUDA_VISIBLE_DEVICES= MV_INSPECTION_DEVICE=cpu MV_DEVICE=cpu \\\s+deploy\/run/,
      );
      expect(text).toContain(
        '.team-backend/bin/python -m backend.team_server reset-admin-password',
      );
      expect(text).toContain('--data "$MV_DATA" --admin "$MV_ADMIN"');
      expect(text).toContain('account.password.local');
      expect(text).toContain('기기 표시가 무효가 됩니다');
      expect(text).toContain('계정과 브라우저별 로그인 실패 횟수를 초기화하고 차단을 해제합니다');
      expect(text).not.toContain('일시 잠금은 풀리지 않습니다');
    }
    expect(guide).toContain('deploy/check-prerequisites');
    expect(guide).toContain('MV_DEVICE=cpu deploy/install');
    expect(guide).toContain('deploy/offline/start');
    expect(guide).toContain('curl --cacert');
    expect(installer.trim().split('\n').at(-1)).toMatch(/설치를 마쳤습니다.*HTTPS.*deploy\/run/);
  });

  it('가속 안내는 양쪽 처리 실패와 분류 변경, 속도 저하, 이전 측정을 구분한다', () => {
    const section = read('administrator').split('### 검사 실행 가속')[1]?.split('\n##')[0] ?? '';
    const steps = parseMarkdown(section).find((block) => block.kind === 'list');
    expect(steps?.ordered).toBe(true);
    const refusal = steps?.items[2]?.find((block) => block.kind === 'list');
    const reasons = refusal?.items.map((item) =>
      inlines(item)
        .map((node) => ('text' in node ? node.text : ''))
        .join(''),
    );
    expect(reasons).toContainEqual(expect.stringMatching(/종류 분류.*이름표.*확신도.*0\.001/));
    expect(reasons).toContainEqual(expect.stringMatching(/기준 실행.*가속 실행.*처리하지 못한/));
    expect(reasons).toContainEqual(expect.stringMatching(/90% 미만/));
    expect(reasons?.some((reason) => reason.includes('엄격해진'))).toBe(false);
    expect(section).toMatch(/1배 미만.*느렸/);
    expect(section).toMatch(/측정 결과를 판정에 쓰지 않습니다/);
    expect(section).toMatch(/재확인.*충족하지 못하면.*이전 측정/);
    expect(section).toMatch(/CPU.*GPU용 실행 프로그램.*CPU용 실행 환경/);
  });

  it('사용자 추가에서 정할 수 있는 역할 수와 기본 역할을 확인하는 방법을 알린다', () => {
    const guide = read('administrator');
    expect(guide).toContain(newUser.roleLimit);
    expect(guide).toContain(newUser.keepDefault);
    expect(guide).toContain(newUser.colEffective);
    expect(guide).toContain(newUser.requestSize);
  });

  it('비밀번호의 상한과 변경 결과가 불확실할 때 확인하는 방법을 안내한다', () => {
    for (const slug of ['quick-start', 'administrator']) {
      const guide = read(slug);
      expect(guide).toContain('12자 이상 1,024자 이하');
      expect(guide).toContain(account.passwordUnknown);
      expect(guide).toContain('별도 브라우저에서 새 비밀번호로 로그인');
    }
    const quick = read('quick-start');
    expect(quick).toContain(account.passwordOver(['새 비밀번호 확인']));
    expect(quick).toContain(account.passwordSize);
  });
  it('로그아웃 범위와 사내 계정 연결 실패의 대처를 실제 문구로 안내한다', () => {
    const quick = read('quick-start');
    expect(quick).toContain('모든 기기에서 로그아웃');
    expect(quick.split('### 로그아웃')[1]?.split('### 비밀번호 변경')[0]).toContain(
      '모든 기기에서 로그아웃',
    );
    expect(quick).toContain('입력한 비밀번호는 지워집니다.');
    expect(quick).toContain('공용 기기의 화면을 잠그십시오.');
    expect(quick).toContain('`앞선 로그인이 끝나`');
    expect(quick).toContain('다른 사람이 요청한 변경은 대신 처리하지 마십시오.');
    const guide = read('administrator');
    expect(guide).toContain('[로그아웃 범위](quick-start.md#로그아웃)');
    expect(guide).toContain(sso.linkFailed);
    expect(guide).toContain(sso.unlinkUnknown.split('. ')[0]);
    expect(guide).toContain('다른 기기의 로그인이 끝났다고 단정하지 마십시오.');
  });
  it('로그인 상태를 읽지 못했을 때와 사내 계정 로그인 중 공간이 부족할 때의 대처를 구별한다', () => {
    for (const slug of ['quick-start', 'administrator']) {
      expect(read(slug)).toContain(account.checkSession);
      expect(read(slug)).toContain('로그인 상태만 다시 확인');
    }
    const guide = read('administrator');
    expect(guide).toContain(sso.errors.disk_nearly_full!.split('. ')[0]);
    expect(guide).toContain(sso.checkResult);
  });
  it('관리 안내의 역할별 경로와 확정분 수율 예시가 실제 화면과 일치한다', () => {
    const guide = read('administrator');
    expect(guide).toContain(`\`관리\` → \`${admin.users}\``);
    const section = guide.split('### 통보(메일)')[1]!.split('## 6.')[0]!;
    expect(section).toContain(mail.types.reject_suspended);
    expect(guide).toContain('다시 보내기 전에 최근 전송 시도와 수신 기록을 대조합니다.');
    expect(section).toContain(mail.reviewRefused(2));
    expect(section).toContain('주소 설정이 바뀌었습니다.');
    expect(section).toContain('같은 전송 번호로 수락을 확인한 주소를 제외합니다.');
    expect(section).toContain('시험 메일은 새 전송 번호로 저장된 주소 모두에 보냅니다.');
    expect(section).toContain('같은 메일이 두 번 도착할 수 있습니다.');
    expect(section).toContain('`프로젝트 설정`');
    expect(section).toContain('`라인 연동`을 펼칩니다.');
    expect(section).toContain('`통보(메일)`에서 `받을 주소`');
    expect(guide).toContain(`**${trends.fixScale}**`);
    expect(guide).toContain('판정 번호별로 마지막 판정만 셉니다.');
    expect(guide).toContain('한 판정을 두 번 수정해도 1장입니다.');
    expect(guide).toContain('범위가 5%p보다 넓으면 ‘—’로 두고 `확인 대기 N장`');
    expect(guide).toContain(`\`${trends.method}\``);
    expect(guide).toContain('일부를 확정했고 확인 대기가 검사의 20% 이상이면');
    expect(guide).toContain('같은 사진을 두 번 검사해 판정 번호가 두 개 생기면 2장입니다.');
    expect(guide).toContain(`| 18장 | ${rateText(6 / 17)} | ${rateText(11 / 18)} | 11장 | 1장 |`);
  });
  it('운영 추이에서 첫 주와 마지막 주의 범위를 알리고 하루 장수를 찾는 방법을 설명한다', () => {
    const guide = read('administrator').split('### 운영 추이')[1]!.split('### 변화 감지')[0]!;
    expect(guide).toContain('`1년`(365일)');
    expect(guide).toContain('93일 이상');
    expect(guide).toContain('첫 주와 마지막 주에는 조회 기간에 해당하는 날만 포함합니다.');
    expect(guide).toContain('그날 또는 그 주의');
    expect(guide).toContain('`' + trends.table.week + '`');
    expect(guide).toContain('`' + trends.x.week + '`');
    for (const section of [guide, read('pilot')]) {
      expect(section).toContain(
        '위쪽 ' +
          trends.period +
          ' 선택에서 `' +
          trends.periods[7] +
          '`을 고르고 `' +
          trends.table.show +
          '`',
      );
      expect(section).toContain('오늘 날짜의 행');
    }
  });
  it('여러 불량을 함께 센 사진과 기타 막대를 펼치는 방법을 구별한다', () => {
    const guide = read('administrator').split('### 운영 추이')[1]!.split('### 변화 감지')[0]!;
    expect(guide).toContain('종류별 장수의 합');
    expect(guide).toContain('같은 종류가 여러 곳에 있어도 한 번');
    expect(guide).toContain('9종 이상');
    expect(guide).toContain('상위 7종');
    for (const control of [
      trends.pareto.other(4),
      trends.pareto.expand(4),
      trends.pareto.collapse(4),
      trends.table.openRow,
    ])
      expect(guide).toContain('`' + control + '`');
    expect(guide).toContain('기타로 묶기 전');
    expect(guide).toContain('이름 전체');
  });
  it('폴더를 올릴 때 이름의 바이트 제한과 분류 이름표의 글자 수를 구별한다', () => {
    const guide = read('quality')
      .split('## 3. 사진과 이름표 등록')[1]!
      .split('### 박스 그리기')[0]!;
    expect(guide).toContain('`' + data.pickFolder + '`');
    expect(guide).toContain('UTF-8로 각각 240바이트');
    expect(guide).toContain('`' + board.rename + '`');
    expect(guide).toContain('앞뒤 공백을 제외하고 1~100자');
  });
  it('관리자와 시험 운영 안내는 자동 합격 보류 사진 전체와 놓쳤을 불량의 조회 조건을 구분한다', () => {
    for (const page of ['administrator', 'pilot']) {
      const guide = read(page);
      const row = guide.split('\n').find((line) => line.includes(trends.hold.openMisses));
      expect(row).toContain(`\`${trends.hold.openHeld}\``);
      expect(row).toContain(`놓쳤을 불량이 있으면 \`${trends.hold.openMisses}\``);
      expect(row).toContain('다른 모델');
      for (const phrase of [
        trends.hold.currentOnly,
        trends.hold.before,
        trends.hold.thatDay,
        trends.hold.idColumn,
        trends.hold.showHash,
      ])
        expect(guide).toContain(`\`${phrase}\``);
      expect(guide.indexOf(trends.hold.currentOnly)).toBeLessThan(
        guide.indexOf(trends.hold.openHeld),
      );
    }
  });
  it('검색과 내보내기의 범위, 한 파일의 한도와 다음 쪽을 구별한다', () => {
    const text = read('administrator')
      .split('## 5. 결정 기록과 웹훅')[1]
      ?.split('### 통보(웹훅)')[0];
    expect(text).toBeTruthy();
    for (const word of [
      line.decisions.csv,
      line.decisions.jsonl,
      line.decisions.exportContinue(200),
      line.decisions.exportContinue(1000),
    ])
      expect(text).toContain(`\`${word}\``);
    expect(text).toContain('모델 번호');
    for (const section of [text, read('reports')]) {
      expect(section).toContain('조회한 기간의 결정 기록 전체');
      expect(section).toContain(trends.table.exportScope);
      expect(section).toContain('검색 조건에 맞는 기록을 최신순으로 최대 200건씩');
      expect(section).toContain('표와 같은 순서로 최대 1,000건씩');
      expect(section).not.toContain('검색 조건은 파일에 적용되지 않습니다.');
    }
  });

  it('운영 추이에서 조회한 기간을 유지한 채 기록을 찾고 비운영 검사와 부품 번호를 파일에서 대조한다', () => {
    const guide = read('administrator');
    const chart = guide.split('### 운영 추이')[1]!.split('### 변화 감지')[0]!;
    const records = guide.split('## 5. 결정 기록과 웹훅')[1]!.split('### 통보(웹훅)')[0]!;
    expect(chart).toContain('`' + search.title + '`을 펼칩니다');
    expect(chart).toContain('앞뒤 공백을 제외하고 128자');
    expect(chart).toContain('선택한 기간');
    expect(chart).toContain('[결정 기록](#5-결정-기록과-웹훅)');
    expect(chart).toContain('사진 이름이나 부품 번호의 한글');
    expect(records).toContain('담당자, 팀원, 검사자, 라벨러, 보기 전용');
    for (const label of [
      search.fieldLabel,
      ...Object.values(search.field),
      search.activeTitle,
      search.clear,
    ])
      expect(records).toContain('`' + label + '`');
    expect(records).toContain('날짜를 바꿔도 검색 조건은 유지됩니다.');
    expect(records).toContain('이전 조회 기간');
    expect(records).toContain('이른 시각부터');
    expect(records).toContain('새 기록부터');
    for (const section of [records, read('reports')]) {
      expect(section).toContain('CSV에서는 `검사 구분`과 `부품 번호`를 확인합니다.');
      expect(section).not.toContain('CSV에는 비운영 검사 여부와 부품 번호가 없습니다.');
      expect(section).toContain('`' + line.decisions.jsonl + '`');
      expect(section).toContain('`trial`');
      expect(section).toContain('`partId`');
      expect(section).toContain('`decisionId`');
    }
  });
  it('부품 번호와 사진별 요청 키, 한 검사 안에서의 묶음과 라인 대조 시간을 구분한다', () => {
    const guide = read('auto-pass');
    expect(ids('auto-pass').has('현장-확인을-묶는-기준')).toBe(true);
    const section = guide.split('### 현장 확인을 묶는 기준')[1]!.split('### ')[0]!;
    for (const word of [
      '근거 확인 필요',
      '놓친 불량 비율 목표',
      '미측정',
      '계산할 수 없음',
      '합격 후보도 사람이 확인',
      '사진이 들어 있는 하위 폴더 이름',
      '상위 폴더가 달라도',
      '화면에는 부품 번호를 입력하는 칸이 없습니다.',
      '한 번의 검사 안에서',
      '다른 검사에 나누어',
      '한 요청에 번호는 하나',
      '사진마다 다른 요청 키',
      '최근 24시간 안의 비슷한 라인 사진',
      '같은 사진 해시',
      '순환 번호',
      '`bundleId`',
      '`partId`',
    ])
      expect(section).toContain(word);
    expect(guide).not.toContain('업로드·폴더 검사는 같은 `bundleId`를 보내야');
    for (const slug of ['administrator', 'pilot', 'glossary'])
      expect(read(slug)).toContain('(auto-pass.md#현장-확인을-묶는-기준)');
    const example = read('administrator').split('## 4. 라인 키와 장비 연결')[1]!.split('## 5.')[0]!;
    for (const term of [
      '`PART_ID`',
      '`REQUEST_ID`',
      '`partId`',
      '1~128자',
      '응답에서 부품 번호를 확인할 수 없으면 `재검`',
      '현장 확인 묶음이 없는 응답',
      '`상세 보기`에서 사진 해시를 대조하십시오.',
      '같은 사진·부품 번호·모델·시간 제한·요청 키',
    ])
      expect(example).toContain(term);
  });
  it('라인 판정에서 모델을 바꾼 뒤의 요청 키 충돌과 첫 요청 거절을 구분한다', () => {
    const admin = read('administrator');
    const reference = read('references');
    const sdk = readFileSync(join(MANUAL, '../rebuild/line-gateway.md'), 'utf8');
    expect(ids('administrator').has('라인-판정-재전송')).toBe(true);
    for (const source of [admin, reference, sdk]) {
      expect(source).toContain('라인 키가 달라도');
      expect(source).toContain('프로젝트 전체');
    }
    expect(reference).toContain('(administrator.md#라인-판정-재전송)');
    expect(reference).toContain('`PART_ID`');
    expect(reference).toContain('`상세 보기`에서 사진 해시를 대조하십시오.');
    for (const source of [admin, sdk]) {
      for (const detail of [
        '이미 사용한 요청 키',
        '처음 보낸 요청',
        '이전 모델의 판정',
        '`model_not_designated`',
        '`idempotency_conflict`',
        '`redesignation_confirmation_required`',
        '`decision_pending`',
        '파일 이름',
        '사진 바이트',
        '`partId`',
        '`bundleId`',
      ])
        expect(source).toContain(detail);
      expect(source).not.toContain('키는 계속 보류');
    }
    const setup = admin.split('## 4. 라인 키와 장비 연결')[1]!.split('## 5.')[0]!;
    for (const name of ['LINE_KEY', 'REQUEST_ID', 'PART_ID']) {
      expect(setup).toContain('- `' + name + '`');
    }
    expect(setup).toContain('영문 대소문자, 숫자와 `._:-`');
    expect(setup).toContain('라인 키 하나당 분당 120회');
    expect(setup).toContain('앞뒤 공백 없이 1~128자');
    expect(setup).not.toContain(
      '송신기는 운영 모델을 다시 확인하고 같은 요청 키와 사진으로 다시 보내십시오.',
    );
  });
  it('라인 키 이름은 발급과 수정에서 같은 한도를 안내한다', () => {
    const guide = read('administrator')
      .split('`라인 키 이름`')[1]!
      .split('`수정할 라인 키 이름`')[0]!;
    expect(guide).toContain('발급과 수정 모두 앞뒤 공백을 빼고 1~100자를 한 줄로 입력');
    expect(guide).toContain('`이름 없음`');
    expect(guide).toContain('키 번호');
  });

  it('라인 PC 안내와 관리자 설명서가 같은 설치 절과 점검 절을 연다', () => {
    const chapter = ids('line-connection');
    expect(chapter.has('2-설치')).toBe(true);
    expect(chapter.has('5-점검-명령')).toBe(true);
    expect(read('line-connection')).toContain('암시적 I/O(클래스 1');
    expect(read('limits')).toContain('(line-connection.md#6-plc-연결)');
    expect(read('limits')).toContain('실제 장비에서 사용할 수 있는지는 현장에서 별도로 확인');
    expect(read('limits')).not.toContain('암시적 입출력은 제공하지 않습니다');
    const guide = readFileSync(join(MANUAL, '../rebuild/line-gateway.md'), 'utf8');
    const install = guide.split('## 연결과 설치')[1]!.split('## PLC 주소와 신호 순서')[0]!;
    expect(install).toContain('(../manual/line-connection.md#2-설치)');
    expect(install).toContain('(../manual/line-connection.md#5-점검-명령)');
    expect(install).not.toContain('pip install');
    expect(read('administrator')).toContain('(line-connection.md#2-설치)');
  });

  it('목차의 쪽은 모두 있고 제목이 설명서의 첫 제목과 같다', () => {
    const entries = [...read('').matchAll(/^(\d+)\. \[.+?\]\(([\w-]+)\.md\)/gm)];
    expect(entries.map((m) => [Number(m[1]), m[2]])).toEqual(
      pages.map(({ slug }, i) => [i + 1, slug]),
    );
    for (const page of pages) {
      const first = parseMarkdown(read(page.slug)).find((b) => b.kind === 'heading');
      expect(first && first.kind === 'heading' ? first.text : '', page.slug).toBe(page.title);
    }
    // 목차에 없는 쪽은 내부 검증 기록뿐이다
    const files = readdirSync(MANUAL).filter((f) => f.endsWith('.md'));
    const listed = new Set(['README.md', ...pages.map((p) => `${p.slug}.md`)]);
    expect(files.filter((f) => !listed.has(f))).toEqual(['verification-findings.md']);
  });

  it('라인 연동과 백업 카드마다 설명서 절이 있고, 초점이나 포인터가 있는 카드의 절을 연다', () => {
    for (const [card, [slug, anchor]] of Object.entries(CARDS))
      expect(ids(slug).has(anchor), `${card} → ${slug}#${anchor}`).toBe(true);
    // 키·통보·메일 카드는 서로 다른 절이다
    expect(new Set([CARDS.lineKeys, CARDS.webhook, CARDS.mail].map(([, a]) => a)).size).toBe(3);
    const existing = [CARDS.lineKeys, CARDS.webhook, CARDS.mail, CARDS.backup];
    expect(new Set(existing.map(([, a]) => a)).size).toBe(4);
    const storageAndAlerts = [
      ...existing,
      CARDS.originals,
      CARDS.retention,
      CARDS.linePhotos,
      CARDS.copyRetention,
    ];
    expect(new Set(storageAndAlerts.map(([, a]) => a)).size).toBe(8);
    expect(new Set(Object.values(CARDS).map(([, a]) => a)).size).toBe(9);
    // 시험 환경에는 DOM이 없어 F1이 묻는 두 가지(초점이 있는 카드, 포인터가 올라간 카드)만 흉내 낸다
    const card = (help: string) => ({ dataset: { help } });
    const page = (focused: string | null, hovered: string[]) =>
      ({
        activeElement: { closest: () => (focused ? card(focused) : null) },
        querySelectorAll: () => hovered.map(card),
      }) as unknown as Document;
    expect(cardHelpHref(page(null, []))).toBeNull();
    expect(cardHelpHref(page(null, ['/help/administrator#a', '/help/administrator#b']))).toBe(
      '/help/administrator#b',
    );
    expect(cardHelpHref(page('/help/administrator#a', ['/help/administrator#b']))).toBe(
      '/help/administrator#a',
    );
  });

  it('화면마다 가리키는 쪽과 절이 설명서에 있다', () => {
    for (const [pattern, slug, anchor] of screenTable) {
      if (anchor) expect(ids(slug).has(anchor), `${pattern} → ${slug}#${anchor}`).toBe(true);
    }
    expect(helpFor('/p/abc/operate/inspect/run1')).toEqual({
      slug: 'inspector',
      anchor: '2-한-장씩-확인',
    });
    expect(helpFor('/p/abc/data')).toEqual({ slug: 'quality', anchor: '3-사진과-이름표-등록' });
    // 맡은 두 사람 확인은 사진 화면과 같은 주소에서 열린다: 맡은 일에 맞는 절을 연다
    const second = (source: string) => ({ photoId: 'p1', assignment: { kind: 'second', source } });
    expect(helpFor('/p/abc/data', second('photo'))).toEqual({
      slug: 'labelling-guide',
      anchor: '4-두-사람의-일치',
    });
    expect(ids('labelling-guide').has('4-두-사람의-일치')).toBe(true);
    expect(helpFor('/p/abc/data', second('inspection'))).toEqual({
      slug: 'inspector',
      anchor: '2-한-장씩-확인',
    });
    expect(
      helpFor('/p/abc/operate/inspect/run1', second('inspection'), {
        inspect: true,
        operate: false,
      }),
    ).toEqual({
      slug: 'inspector',
      anchor: '검사-사진의-두-사람-확인',
    });
    expect(
      helpFor('/p/abc/operate/inspect/run1', second('inspection'), {
        inspect: false,
        operate: false,
      }),
    ).toEqual({
      slug: 'inspector',
      anchor: '검사-기록-열기',
    });
    expect(ids('inspector').has('검사-사진의-두-사람-확인')).toBe(true);
    expect(helpFor('/p/abc/data', { photoId: 'p1', assignment: { kind: 'label' } }).slug).toBe(
      'quality',
    );
    expect(helpFor('/p/abc/train', second('photo')).slug).toBe('quality');
    // 더 좁은 화면이 넓은 화면의 절에 가려지지 않는다
    expect(helpFor('/p/abc/operate/model/acceleration').anchor).toBe('검사-실행-가속');
    expect(helpFor('/p/abc/operate/inspect/watch').anchor).toBe('검사-시작');
    expect(helpFor('/p/abc/operate/model/calibration').anchor).toBe(
      '6-첫날-기준-맞춤과-자동-불합격-중지',
    );
    expect(helpFor('/p/abc/operate/model/field').anchor).toBe('현장에서-배운-것');
    expect(helpFor('/p/abc/operate/model/package').anchor).toBe('모델-패키지');
    expect(helpFor('/p/abc/operate/drift').anchor).toBe('변화-감지');
    expect(helpFor('/p/abc/settings/region').anchor).toBe('검사-영역');
    expect(helpFor('/p/abc/operate/model').anchor).toBe('운영-모델-지정');
    expect(helpFor('/p/abc/operate/trends').anchor).toBe('운영-추이');
    expect(helpFor('/p/abc/operate').anchor).toBe('운영-영역');
    expect(helpFor('/p/abc/label-quality').slug).toBe('labelling-guide');
    expect(helpFor('/admin').anchor).toBe('6-관리-요약');
    expect(helpFor('/admin/pretrained').anchor).toBe('사전-학습-파일-등록');
    expect(helpFor('/admin/gpus').anchor).toBe('gpu');
    expect(helpFor('/admin/assistant').anchor).toBe('9-도우미-공급자');
    expect(helpFor('/')).toEqual({ slug: 'quick-start', anchor: '' });
    expect(helpFor('/nowhere')).toEqual({ slug: '', anchor: '' });
    expect(helpPath('auto-pass', '5-화면-표시와-담당자-설정')).toBe(
      '/help/auto-pass#' + encodeURIComponent('5-화면-표시와-담당자-설정'),
    );
  });

  it('폴더 등록 복구와 GPU 배정 안내가 관리 화면과 일치한다', () => {
    const guide = read('administrator');
    const folders = guide.split('## 2. 서버 폴더 등록')[1]!.split('## 3.')[0]!;
    for (const label of [
      admin.folders.refresh,
      admin.folders.reload,
      admin.folders.unverified,
      admin.folders.newName,
      admin.folders.remove,
      admin.folders.outputName,
      admin.folders.jumpToForm,
      admin.folders.jumpToList,
      admin.folders.seeFolder,
      admin.folders.accepted,
      admin.folders.search,
      admin.folders.showAll,
      overview.checkSpace,
    ])
      expect(folders).toContain('`' + label + '`');
    expect(folders).toContain(serverFolders.example);
    for (const label of [
      admin.allowed.title,
      admin.allowed.addTitle,
      admin.allowed.path,
      admin.allowed.password,
      admin.allowed.add,
      admin.allowed.fixed,
      admin.allowed.readOnly,
      admin.allowed.remove,
      admin.allowed.inUseFolders,
      admin.allowed.inUseRuns,
    ])
      expect(folders).toContain('`' + label + '`');
    expect(folders).toContain(admin.folders.roots);
    for (const term of ['마지막 공백 뒤에', '한 줄', '4,096자']) {
      expect(folders).toContain(term);
      expect(
        [admin.folders.pathSpace, admin.folders.pathLine, admin.folders.pathLength].join(' '),
      ).toContain(term);
    }
    expect(folders).toContain(admin.folders.nameLength);
    expect(folders).toContain('`' + admin.folders.sameName + '`');
    expect(folders).toContain('`' + admin.folders.sameCopy + '`');
    expect(folders).toContain('`' + admin.folders.checkEach + '`');
    for (const text of [folders, admin.folders.missing])
      expect(text).toContain('다시 등록하기 전에 다른 관리자가 등록을 해제했는지 확인');
    for (const label of [
      '요청한 표시 이름',
      '현재 표시 이름',
      admin.folders.previousInput,
      admin.folders.previousOutput,
    ])
      expect(folders).toContain('`' + label + '`');
    expect(folders).toContain('요청한 내용이 현재 등록 목록과 다르면');
    expect(admin.folders.mismatch).toContain('요청한 내용이 현재 등록 목록과 다릅니다');
    expect(folders).toContain('연속 공백이나 보이지 않는 문자');
    expect(folders).toContain('입력·복사 경로를 대조');
    for (const page of [folders, read('quality')])
      expect(page).toContain(assistant.endings.ambiguousFolder.title);
    expect(guide).toContain('선택한 이름이 바뀌면 검사를 시작하지 말고');
    expect(read('inspector')).toContain('같은 이름이 여럿이면 복사하지 말고');
    expect(admin.folders.addLead).toContain('읽기·쓰기');
    expect(folders).toContain('읽기·쓰기');
    for (const text of [folders, serverFolders.exampleNote]) {
      expect(text).toContain('Linux 서버');
      expect(text).toContain('콜론(:)');
      expect(text).not.toContain('Windows 서버');
    }
    const gpuGuide = guide.split('### GPU')[1]!.split('## 9. 도우미 공급자')[0]!;
    expect(gpuGuide).toContain('다음 배정부터');
    expect(gpuGuide).not.toContain('다음에 접수');
    for (const label of [
      '작업 예약',
      '고른 GPU만 사용',
      '저장된 설정 불러오기',
      '서버의 학습 대기열',
      gpu.queueColReason,
      gpu.rules,
      gpu.jobId,
    ])
      expect(gpuGuide).toContain('`' + label + '`');
  });

  it('검사 유형·이름표 품질 탭·설정과 작업 주소에 해당하는 절을 먼저 가리킨다', () => {
    const where = (path: string, anchor: string, view?: Parameters<typeof helpFor>[2]) => {
      const target = helpFor('/p/sample/' + path, undefined, view);
      expect(target.anchor, path).toBe(anchor);
      expect(ids(target.slug).has(anchor), path).toBe(true);
    };
    where('data', '박스-그리기', { task: 'location' });
    where('data', '불량-영역-칠하기', { task: 'segmentation' });
    where('settings', '프로젝트-접근', { task: 'kinds', teamSettings: false });
    where('operate/trends', '권한-요청', { projectUnavailable: true });
    where('train', '화질-개선', { task: 'enhancement', search: '?view=preview' });
    where('train', '사진-쌍-복원-학습', {
      task: 'enhancement',
      search: '?view=preview',
      enhancementTab: 'pairs',
    });
    where('train/enhancement', '사진-쌍-복원-학습', { enhancementTab: 'pairs' });
    where('train/advanced/models', '운영-모델-지정');
    for (const [path, hash, card] of [
      ['/admin/line-keys', '#webhook-title', CARDS.webhook],
      ['/admin/line-keys', '#alert-mail-title', CARDS.mail],
      ['/admin/storage', '#backup-title', CARDS.backup],
    ] as const) {
      expect(helpFor(path, undefined, { hash })).toEqual({ slug: card[0], anchor: card[1] });
      expect(helpFor(path, undefined, { hash, administrator: false })).toEqual({
        slug: 'quick-start',
        anchor: '권한-요청',
      });
    }
    for (const [hash, anchor] of [
      ['#originals-title', '사진-원본과-재색인'],
      ['#retention-title', '모델-자동-정리'],
    ] as const) {
      expect(helpFor('/admin/storage/', undefined, { hash })).toEqual({
        slug: 'administrator',
        anchor,
      });
      expect(ids('administrator').has(anchor)).toBe(true);
      expect(helpFor('/admin/storage', undefined, { hash, administrator: false })).toEqual({
        slug: 'quick-start',
        anchor: '권한-요청',
      });
    }
    expect(helpFor('/admin/storage').anchor).toBe('7-저장-공간과-보관');
    where('train/enhancement', '화질-개선');
    where('result/enhancement', '검사-영향-확인');
    where('train/advanced/search', '후보-시험');
    where('settings', '프로젝트-접근');
    const manager = { teamSettings: true, manage: true, administrator: false };
    for (const [hash, anchor] of [
      ['#line-key-title', '4-라인-키와-장비-연결'],
      ['#issued-keys-title', '4-라인-키와-장비-연결'],
      ['#webhook-title', '통보웹훅'],
      ['#alert-mail-title', '통보메일'],
    ] as const) {
      where('settings', anchor, { ...manager, hash });
      where('settings', '권한-요청', { ...manager, hash, manage: false });
      where('settings', '권한-요청', { ...manager, hash, projectUnavailable: true });
      where('settings', '프로젝트-접근', { ...manager, hash, administrator: true });
      where('settings', '담당자-설정과-각-선택의-대가', { ...manager, hash, teamSettings: false });
    }
    where('label-quality', '1-불량-정의서에-적을-항목');
    where('label-quality', '일치-점수', { search: '?view=agreement', manage: true });
    where('label-quality', '사람별-작업량', { search: '?view=people', manage: true });
    where('label-quality', '1-불량-정의서에-적을-항목', { search: '?view=people', manage: false });
    where('train', '권한-요청', { operate: false });
    where('train/advanced/search', '권한-요청', { operate: false });
    where('operate/inspect/watch', '권한-요청', { manage: false });
    where('operate/inspect', '검사-기록-열기', { operate: false });
    where('operate/inspect/run1', '검사-기록-열기', { operate: false, inspect: false });
    where('operate/inspect/run1', '2-한-장씩-확인', { operate: false, inspect: true });
    where('operate/model', '지정-이력-보기', { operate: false });
    where('operate/model/field', '권한-요청', { operate: false });
    where('operate/model/package', '권한-요청', { export: false });
    where('result', '학습-결과-보기', { operate: false });
    where('result', '결과-확인-화면의-자동-합격-카드', { hash: '#pass-evidence' });
    where('settings', '권한-요청', { manage: false });
    where('settings', '담당자-설정과-각-선택의-대가', { teamSettings: false });
    where('settings', '담당자-설정과-각-선택의-대가', { hash: '#pass-targets' });
    where('data', '사진과-이름표-보기', { label: false });
    where('data', '3-사진과-이름표-등록', { label: true, operate: false });
    where('result', '학습-결과-보기', { operate: false, task: 'reading' });
    where('data', '사진과-이름표-보기', { label: false, task: 'enhancement' });
    where('result/inspect/watch', '검사-시작');
    where('result/field', '현장에서-배운-것');
    where('result/package', '모델-패키지');
    where('result/drift', '변화-감지');
    expect(helpFor('/admin/users', undefined, { administrator: false })).toEqual({
      slug: 'quick-start',
      anchor: '권한-요청',
    });
    expect(helpFor('/admin/users', undefined, { administrator: true })).toEqual({
      slug: 'administrator',
      anchor: '계정',
    });
    where('data', '문자-읽기-읽을-영역', { task: 'reading' });
    where('train', '리더-만들기', { task: 'reading' });
    where('result', '문자-읽기-결과', { task: 'reading' });
    where('data', '사진-쌍-준비', { task: 'enhancement' });
    where('train', '사진-쌍-복원-학습', { task: 'enhancement' });
    where('result', '복원-결과', { task: 'enhancement' });
    where('result/package', '복원-모델-패키지', { task: 'enhancement' });
    expect(helpFor('/account/password')).toEqual({ slug: 'quick-start', anchor: '비밀번호-변경' });
  });

  it('첫 샘플과 외부 자료의 장수, 시험과 검증 회차를 구분한다', () => {
    const guide = read('quick-start');
    const sample = guide.split('### 샘플로 먼저 해 보기')[1]!.split('## 2.')[0]!;
    expect(sample).toContain(home.sampleGuide.data);
    expect(sample).toContain('`양품` 12장과 `불량` 12장');
    expect(sample).toContain(home.sampleGuide.okNg);
    expect(sample).toContain('기존 샘플');
    for (const term of [
      '전체 51장',
      '양품 40장과 불량 7장',
      '47장',
      '`이름표 없음` 4장',
      '27회차',
      '30회차',
      '7장 중 파일이 바뀐 1장',
      '6장을 다시 평가해 5장',
      '세 프로젝트',
    ])
      expect(guide).toContain(term);
    for (const slug of ['quality', 'quick-start']) {
      const text = read(slug);
      expect(text).toContain('시험 사진 40장에서 불량 7장 중 1장을 놓치고');
      expect(text).toContain('정답 38장과 정확도 95%');
      expect(text).toContain('불량 7장 중 1장');
      expect(text).not.toContain('images/team-result.png');
    }
  });
  it('자료 정리 그림의 수치와 집계 단위를 화면에서 쓰는 문구로 안내한다', () => {
    const guide = read('data-organize');
    for (const term of [
      organize.bar.result(12, 24),
      organize.csv.summary(5, 3),
      organize.csv.apply(3),
      organize.snapshot.show.added,
      organize.snapshot.show.changed,
      photoWork.bulk.assignTitle(4),
      photoWork.excluded.count(2),
      photoWork.excluded.selected(1),
      photoWork.excluded.restore,
      '이름표가 바뀐 2장',
      '5번째 줄',
      '6번째 줄',
    ])
      expect(guide).toContain(term);
  });
  it('이름표를 가져오고 확인하는 단계를 실제 설정과 연결한다', () => {
    const quality = read('quality');
    const book = read('labelling-guide');
    for (const guide of [quality, book]) {
      expect(guide).toContain('제어 문자 없이 1~100자');
      expect(guide).not.toContain('제어 문자 없이 1~80자');
    }
    for (const term of [
      exchange.pickFolder,
      exchange.serverFolder,
      exchange.previewTitle,
      exchange.notApplied,
      exchange.mapTitle,
      exchange.previewAgain,
      exchange.appliedTitle,
      exchange.appliedLabels,
      '이전 위치가 연결',
      '이름표 파일도 포함',
      '이름표 없이 들어온 사진 수',
    ])
      expect(quality).toContain(term);
    expect(quality).not.toMatch(/images\/import(?:-done)?\.png/);
    for (const term of [
      stats.peopleTitle,
      stats.confirmed,
      stats.days(7),
      stats.days(30),
      stats.days(90),
      '제출한 뒤의 화면',
      '6건',
      '종류별 비교 건수를 더해',
      '14장',
      '12장',
      '분류 사진을 반려',
    ])
      expect(book).toContain(term);
  });
  it('잘못된 초안을 채택하지 않도록 그림에서 빠진 불량과 미확인 상태를 짚는다', () => {
    const guide = read('quality');
    for (const term of [
      drafts.acceptAll,
      drafts.rejectAll,
      drafts.reviewOpen,
      prelabelPanel.other,
      '이 사진의 박스 0개',
      '이 사진의 초안 1개',
      '점선 초안 3개',
      '점선 박스 밖',
      '칠한 영역이 없습니다.',
      '10 / 14장',
      '누르지 마십시오',
    ])
      expect(guide).toContain(term);
    expect(guide).toContain('초안 채택');
    expect(guide).toContain('400%');
    expect(guide).toContain('130%');
  });
  it('화면에서 확인할 승인 상태와 현장 검사를 보류하는 조건을 구별한다', () => {
    const quality = read('quality');
    const guide = read('administrator');
    for (const term of [
      ...Object.values(pretrained.state),
      pretrained.fields.sha,
      pretrained.fields.size,
      pretrained.fields.note,
      line.watch.attempts,
      '.batch.ready',
      '분당 240장',
      '36장 중 16장',
      operation.dialog.colCandidate,
      operation.dialog.rowDefects,
      operation.dialog.rowMissed,
      operation.dialog.colCurrent,
      operation.dialog.reasonRequired,
      assistant.settings.usageDetails,
      assistant.settings.usageRefresh,
      assistant.settings.usageByProject,
      assistant.settings.usageByUser,
    ])
      expect(guide).toContain(term);
    for (const term of [
      trainingState.pretrained.title,
      weak.scratchTitle,
      region.status.reevaluate,
      operation.dialog.reasonRequired,
      '검증 사진에서 2장, 시험 사진에서 1장',
      '검증 불량 사진 19장 중 3장',
      '불량 62곳 중 4곳',
      '찾지 못한 곳은 58곳',
      '실제 불량',
      '재검이 34장',
      '확인한 사진',
      '가상 장치',
      '38.0 ms',
      '44.8 ms',
    ])
      expect(quality).toContain(term);
    expect(guide).not.toContain('images/pretrained.png');
    expect(guide).toContain('판정이 완화된 사진이 1장');
    expect(guide).toContain('이른 시각부터');
    expect(quality).toContain('`' + result2.mistakes.kindFalse + ' 0`');
    expect(quality).toContain(
      '`0장`이라고 표시돼도 확인할 사진이 없다는 뜻으로 해석하지 마십시오.',
    );
    expect(quality).not.toContain('모델 비교·보고서가 모두 같은 수를 보입니다');
    expect(quality).toContain('다시 평가해도 새로 학습할 때까지 합격 후보는 모두 재검입니다.');
    expect(quality).toContain('다시 평가하면 이전 저장 평가는 자동 합격 근거에서 빠집니다.');
    expect(quality).not.toMatch(/images\/(?:compare-photos|result-weak)\.png/);
  });
  it('검출과 분할의 판단 요약은 놓친 사진과 위치를 구분하고 예전 결과의 단위도 설명한다', () => {
    const guide = read('quality')
      .split('## 5. 결과를 읽고 개선')[1]!
      .split('### 검출 오판정 사진')[0]!;
    expect(guide).toContain(result2.decision.use);
    expect(guide).toContain(result2.decision.table.caption);
    for (const word of ['passed', 'review', 'rejected', 'called', 'missedTag'] as const)
      expect(guide).toContain('`' + result2.decision.table[word] + '`');
    expect(guide).toContain(missCounts.locationsPhotos(0));
    expect(guide).toContain(weak.headline.low(10, 1, weak.unit.detection));
    expect(guide).toContain(weak.headline.zero(10, weak.unit.segmentation));
    expect(guide).toContain(weak.detailSummary);
    expect(guide).toContain('이전 결과');
    expect(guide).not.toContain('검출·분할은 곳');
  });

  it('사용할 수 없는 모델은 지정 전에 멈추며 실제 모델 개선 단추를 안내한다', () => {
    const guide = read('quality')
      .split('## 5. 결과를 읽고 개선')[1]!
      .split('1. 놓친 불량을 먼저')[0]!;
    expect(guide).toContain(operation.currentReplace);
    expect(guide).toContain(result2.decision.replacing);
    expect(guide).toContain(result2.decision.verdict.improve);
    expect(guide).toContain(result2.decision.improveAdd);
    expect(guide).toMatch(/승인된 사전 학습 파일.{1,70}지정하지 마십시오/);
    expect(guide).not.toContain('맨 아래 사용 막대의 첫 단추');
  });

  it('회전 박스의 방향 지정과 축 정렬, 머리 방향 검증을 구별한다', () => {
    const book = read('quality');
    const guide = book.split('### 회전 박스와 머리 방향')[1]!.split('### ')[0]!;
    for (const term of [
      rotated.shapeLabel,
      rotated.shapeRotated,
      rotated.angleLabel,
      rotated.angleApply,
      rotated.directionOn,
      rotated.directionSet,
      rotated.directionFlip,
      rotated.directionClear,
      rotated.toAxis,
      '1.05배',
    ])
      expect(guide).toContain(term);
    const result = book.split('### 회전 박스 판정')[1]!.split('### ')[0]!;
    for (const term of [
      rotated.metricsTitle,
      rotated.metricsAngleMedian,
      rotated.alignTitle,
      rotated.alignReview,
      rotated.uprightTitle,
      rotated.uprightUnavailable,
      rotated.candidatesTitle,
      rotated.candHead,
    ])
      expect(result).toContain(term);
    expect(result).toContain('현장에서 검증한');
    expect(read('limits')).toContain('quality.md#회전-박스-판정');
  });

  it('첫 모델 이후의 고급 단추와 후보 시험에서 모델 비교까지 실제 경로를 안내한다', () => {
    const advanced = read('quality').split('## 6. 고급 설정을 여는 때')[1]!;
    const start = advanced.split('### 후보 시험')[0]!;
    expect(start).toContain('첫 모델');
    expect(start).toContain('`' + training.improveTitle + '`');
    expect(start).toContain('`' + training.improveOpen + '`');
    expect(start).not.toContain('고급 학습 열기');
    const modelPath = ['학습', training.improveOpen, training.tabModels]
      .map((s) => '`' + s + '`')
      .join(' → ');
    expect(read('administrator').split('### 운영 모델 지정')[1]!.split('### ')[0]!).toContain(
      modelPath,
    );
    const search = advanced.split('### 후보 시험')[1]!.split('### 화질 개선')[0]!;
    for (const label of [
      training.searchStart,
      training.searchCancel,
      training.searchStopConfirm,
      training.selected,
      training.tabModels,
      training.hideCandidates,
      training.colSplit,
      training.compare,
    ])
      expect(search).toContain('`' + label + '`');
    expect(search).not.toContain('완료한 후보 비교');
    expect(search).toContain('검증 사진 기준');
    expect(search).toContain(training.rowTied);
    expect(search).toContain(training.colMissed);
    expect(search).toContain('불량을 양품으로 오분류');
    expect(search).toContain('저장한 판정 기준에서 놓친 불량');
    expect(search).toContain('오분류한 불량 사진 보기');
    expect(search).toContain('두 모델의 판정이 같아도');
    expect(search).toContain('모두 놓쳐도');
    expect(search).toContain('시험 사진으로 따로');
  });

  it('보정 미리 보기와 영향 확인을 오갈 때 적용할 방법과 수치를 다시 대조한다', () => {
    const part = read('quality').split('### 화질 개선')[1]!.split('### 자동 합격의 근거')[0]!;
    const path = [training.improveOpen, training.tabEnhancement]
      .map((s) => '`' + s + '`')
      .join(' → ');
    expect(part).toContain(path);
    expect(part).not.toContain('화질 개선 열기');
    for (const label of [
      enhancement.tabRecipe,
      enhancement.tabPairs,
      enhancement.openImpact,
      enhancement.impactRecipeOther,
      enhancement.impactMethod,
      enhancement.recipeSet,
      enhancement.recipeCurrent,
      enhancement.recipeTurnOff,
    ])
      expect(part).toContain('`' + label + '`');
    expect(part).toContain('검증과 시험에 각각 양품과 불량');
    expect(part).toContain(enhancement.recipeOffDefault);
    expect(part).toContain('설정을 불러오지 못했을');
    expect(part).toContain('다시 선택');
    expect(part).toContain('다음 학습부터');
    expect(part).toContain('재검');
  });

  it('폴더 짝짓기와 검사 프로젝트의 직접 추가, 사진 복원 전용 화면을 구분한다', () => {
    const guide = read('quality');
    const pairs = guide.split('### 사진 쌍 복원 학습')[1]!.split('### 복원 결과')[0]!;
    for (const label of [
      enhancement.referenceFolder,
      enhancement.inputFolder,
      enhancement.matchPairs,
      enhancement.addPair,
      enhancement.pairModeSynthetic,
      enhancement.addSelected(8),
      enhancement.pairsHeading(8, 8),
    ])
      expect(pairs).toContain('`' + label + '`');
    expect(pairs).toContain('사진 복원 프로젝트에서만');
    expect(pairs).toContain('검사 프로젝트에서는 직접');
    const result = guide.split('### 복원 결과')[1]!.split('### 복원 모델 패키지')[0]!;
    expect(result).toContain('`' + enhancement.modelsTitle + '`');
    expect(result).toContain('`' + enhancement.restorationModel + '`');
    expect(result).toContain('검사 프로젝트');
    expect(result).toContain('미리보기');
    expect(result).toContain('검사 전처리');
    expect(result).toContain('같은 분');
    expect(result).toContain('모델을 구분할 수 없으면');
    expect(result).toContain('검증 2쌍과 시험 2쌍');
  });

  it('결과 설명은 미리 보는 모델의 기준과 보류 중 실제 재검, 저장 조건을 구분한다', () => {
    const quality = read('quality');
    const preview = quality.split('### ' + evalCharts.title)[1]!.split('### ')[0]!;
    const control = evalCharts.control;
    for (const label of [
      operation.notOperating,
      control.savedTraining('').trim(),
      control.saved('').trim(),
      control.jumpZero,
      control.jumpServer,
      control.zeroNone,
      evalCharts.confusionHint,
      evalCharts.reset,
      evalCharts.save,
    ])
      expect(preview).toContain('`' + label + '`');
    expect(preview).not.toContain('지금 운영 중인 값으로 돌아갑니다');
    expect(preview).toContain('자동 합격을 허용한다고 가정');
    expect(preview).toContain('보류 안내의 재검 장수');
    expect(preview).toContain('판정 기준을 바꾸는 것만으로는');
    expect(preview).not.toContain('결과 맨 위의 혼동 행렬도');
    expect(preview).toContain('`첫날 기준 맞춤`');
    expect(preview).toContain('`' + calibration.colCurrent + '`');
    expect(preview).toContain('첫날 기준 맞춤에서 정한 판정 기준 99.01%');
    expect(preview).toContain('불합격 기준이 60%에서 88%로');
    expect(preview).toContain('이미 시작한 검사에서 판정 기준이 바뀌었다고 가정하지 마십시오');
    expect(preview).toContain('학습할 때 판정 기준을 정하지 못했거나');
    expect(preview).toContain('자동 판정 기준이 같거나 더 엄격');
    expect(preview).not.toContain('판정 기준을 정한 분류 모델은 판정 기준을 미리 보기로만');
    const evidence = quality.split('### 자동 합격의 근거')[1]!.split('## ')[0]!;
    expect(evidence).toContain('하루');
    expect(evidence).toContain('1,000장');
    expect(evidence).not.toContain('단추만 먼저');
  });

  it('진행 줄의 현장 확인 수만으로 저장 평가를 충족할 수 없음을 안내한다', () => {
    const guide = read('auto-pass')
      .split('### 결과 확인 화면의 자동 합격 카드')[1]!
      .split('### ')[0]!;
    expect(guide).toContain('저장 평가에서 불량 3장 중 1장을 놓쳤다면');
    expect(guide).toContain('97개를 모두 막아도 저장 평가 미충족으로 계속 보류');
    expect(read('auto-pass')).not.toContain('다른 보류 사유가 없으면 남은 불량 부품 수');
  });

  it('분류 기준값을 저장할 때 감사 기록에 남는 내용과 따로 보관할 사유를 안내한다', () => {
    const guide = read('auto-pass').split('### 보류 중의 판정 경로')[1]!.split('## 3.')[0]!;
    expect(guide).toContain('`' + evalCharts.save + '`');
    expect(guide).toContain('최근 14일');
    expect(guide).toContain('비운영 검사를 제외');
    expect(guide).toContain('검사한 날');
    expect(guide).toContain('변경 전후의 값');
    expect(guide).toContain('quality.md#5-결과를-읽고-개선');
    expect(guide).toContain('합격 후보를 재검으로 셉니다.');
    expect(guide).toContain('사유를 입력하는 칸');
    expect(guide).not.toContain('저장과 되돌리기는 사유와 함께');
  });

  it('첫날 기준 맞춤에 쓸 수 있는 모델과 실제 확인 사진의 조건을 구별한다', () => {
    const part = read('auto-pass')
      .split('### 첫 묶음을 확인하고 기준 맞추기')[1]!
      .split('### ')[0]!;
    expect(part).toContain(calibration.unavailable.unsupported_task);
    expect(part).toContain(calibration.unavailable.no_pass_gate);
    for (const label of [
      calibration.progressTitle,
      calibration.trainingCutoff('').trimEnd(),
      calibration.colCurrent,
      calibration.colProposed,
      calibration.apply,
      calibration.rollback,
    ])
      expect(part).toContain('`' + label + '`');
    expect(part).toContain('최소 100장');
    expect(part).toContain('학습·평가에 쓴 사진');
    expect(part).toContain('같은 사진은 마지막으로 확정한 판정 한 건만');
    expect(part).toContain('50% 이상');
    expect(part).toContain('10장 이상');
  });

  it('첫날의 과검출 예와 평가에 쓴 양품의 분모, 표본 확인 전 상한의 한계를 밝힌다', () => {
    const part = read('auto-pass').split('## 6.')[1]!.split('### 첫 묶음')[0]!;
    expect(part).not.toContain('**무작위로 고른** 시험 사진으로 잰 값');
    expect(part).toContain('검증 사진 6장');
    expect(part).toContain('시험 양품');
    expect(part).toContain('양품 320장 중 29장');
    expect(part).toContain('약 9.1%');
    expect(part).toContain('양품 3장');
    expect(part).toContain('63.2%');
    expect(part).toContain('표본 확인 전');
    expect(part).toContain('최대치를 보장하지 않습니다');
  });

  it('자동 학습 후보의 평가에는 별도 시험과 모델 선택에 쓴 검증을 구별한다', () => {
    const book = read('quality');
    const guide = book.split('### 운영 모델 지정 창')[1]!.split('### ')[0]!;
    expect(book).not.toContain('확인 창에 시험 사진 기준의 판정 예측이 나옵니다');
    expect(book).toContain('[운영 모델 지정 창](#운영-모델-지정-창)');
    for (const term of [
      result2.decision.review,
      result2.designate.details,
      routing.title,
      operation.dialog.passAfter.replace(/:$/, ''),
      operation.dialog.splitMissed('val', 0),
      operation.dialog.splitMissed('test', 0),
      routing.breakdownTitle(8, 'val'),
      routing.breakdownTitle(3, 'test'),
      '양품이 없어 현장 재검량을 예측할 수 없다고 표시합니다.',
      '위에 `시험 양품`이라고 적혀 있어도',
      '따로 남긴 시험 사진이 없으면',
      '시험 사진 3장이 모두 불량',
      '양품의 과검출 비율',
      '모델이 다르거나',
      '모델 이름과 학습 시각을 대조하십시오',
    ])
      expect(guide).toContain(term);
  });

  it('하루 예상량과 천 장당 예측을 대조할 때 실제 펼치는 곳과 후보 장수를 찾는 곳을 나눈다', () => {
    const rules = read('auto-pass').split('## 3.')[0]!;
    expect(rules).toContain(result2.designate.details);
    expect(rules).toContain('[운영 모델 지정 창](quality.md#운영-모델-지정-창)');
    expect(rules).toContain(result2.decision.review);
    expect(rules).toContain('사진 1,000장당');
    expect(rules).toContain('같은 모델');
    expect(rules).toContain(evidence.details);
    expect(rules).toContain('최근 14일');
    expect(rules).toContain('판정별 장수는 나오지 않습니다');
  });

  it('저장 평가에서 비교한 불량의 단위와 중복 및 기준 변경 범위를 함께 안내한다', () => {
    const page = helpFor('/p/check/operate', undefined, {
      operate: false,
      hash: '#op-pass-criterion',
    });
    expect(page).toEqual({ slug: 'auto-pass', anchor: '저장-평가-기준-변경' });
    expect(CARDS.criterion.slice(0, 2)).toEqual([page.slug, page.anchor]);
    const section = read('auto-pass').split('### 저장 평가 기준 변경')[1]!.split('### ')[0]!;
    const labels = overview.passCriterion;
    for (const text of [
      labels.change,
      labels.reason,
      labels.check,
      labels.relaxWord,
      labels.reset,
      labels.noModel,
      labels.priorModel,
      labels.currentModel,
      '이전 모델에 입력한 값은 새 모델에 적용할 수 없습니다.',
      labels.reasonFull,
      labels.enhancement,
      '[복원 결과](quality.md#복원-결과)',
      '사진 복원 프로젝트에는 `운영` 단계가 없습니다.',
      '이력에서 끝자리가 달라질 수 있습니다.',
      '최소 장수 전체 보기',
      '500자 이내',
      labels.confirm,
      labels.saved,
      labels.savedHere,
      '이 화면에서 저장한 값이 현재 기준과 다릅니다.',
      labels.pausedConfirmation,
      '저장을 마쳤지만 현재 기준을 확인할 수 없습니다.',
      '변경은 기록된 상태입니다.',
      '다시 저장하지 마십시오.',
      labels.history,
      labels.historyInTab,
      labels.history + ' (새 탭)',
      overview.state.checkEvidence,
      labels.count,
      labels.validation,
      labels.test,
      labels.unknownSplit,
      operation.history.title,
      '현장 확인 조건을 모두 충족한 뒤에만 열립니다.',
      '비교한 불량 사진이 새 최솟값 이상이어야 합니다.',
      '최소 수는 프로젝트의 다음 운영 모델',
      '0장으로 간주하지',
    ])
      expect(section).toContain(text);
    for (const guide of [read('glossary'), read('quality'), section]) {
      expect(guide).toContain('같은 사진이 두 수에 모두');
      expect(guide).toContain('두 수를 더하지 마십시오.');
      expect(guide).not.toContain('`놓친 불량`에는 넣지 않습니다');
    }
    expect(read('quality')).toContain('위치를 찾지 못한 불량 사진 2장');
    for (const page of ['quality', 'administrator'])
      expect(read(page)).toContain('(auto-pass.md#' + CARDS.criterion[1] + ')');
  });

  it('용어집은 검증과 시험, 장과 위치의 단위를 대조한 뒤 놓친 불량을 비교하도록 안내한다', () => {
    const term = read('glossary').split('| 놓친 불량 |')[1]!.split('\n')[0]!;
    expect(term).not.toContain('모두 이 수를 첫째로 보입니다');
    expect(term).toContain('검증 사진');
    expect(term).toContain('시험 사진');
    expect(term).toContain('장, 곳, 개');
    expect(term).toContain('[판단 요약](quality.md#5-결과를-읽고-개선)');
  });

  it('접수할 때 정한 판정 기준과 판정 시점에 확인하는 자동 합격 조건을 구별한다', () => {
    const report = read('reports');
    expect(report).toContain('자동 합격과 표본 확인은 각 사진을 판정한 시점의 설정에 따릅니다.');
    expect(report).not.toContain('끝까지 적용');
    const quality = read('quality');
    expect(quality).toContain('이미 접수한 묶음은 접수 당시의 판정 기준으로 사진을 판정합니다.');
    expect(quality).toContain('진행 중인 검사에서 다음 사진을 판정할 때부터');
    expect(quality).not.toContain('판정 기준이 바뀌어 운영 중인 검사에 바로 적용');
  });

  it('재검 순서와 대기 수, 보고서의 저장 평가와 현장 불량 수를 섞지 않는다', () => {
    const inspector = read('inspector');
    for (const term of [
      '재검 31장 · 불합격 5장 (모두 36장)',
      'No. 9',
      '17 / 36',
      '확인 대기 31장',
      '불량 확신도는 63%',
      '첫 사람이 확정한 판정',
    ])
      expect(inspector).toContain(term);
    const report = read('reports');
    for (const term of [
      '독립 시험 사진은 96장',
      '불량 사진은 36장',
      '불량 부품은 41개',
      '목표 97개',
      '재검 35장',
      '미처리 4장',
      '확인 없이 합격한 140장',
      '전체 미검률을 계산하지',
    ])
      expect(report).toContain(term);
    const pass = read('auto-pass');
    expect(pass).not.toContain('images/calibration.png');
    expect(pass).toContain('양품 310장 중');
    expect(pass).toContain('28장 중 양품 1장이면 약 3.6%');
    for (const term of ['7 / 127개', '120개가 남았', '약 671장', '97개는 놓친 불량이 없을 때'])
      expect(pass).toContain(term);
  });

  it('현장 근거와 두 보고서에서 분모와 정정 전후 수량을 정확하게 안내한다', () => {
    const report = read('reports');
    expect(report).not.toContain('images/report-cover.png');
    expect(report).toContain('images/report-evidence.svg');
    const figure = readFileSync(join(MANUAL, 'images/report-evidence.svg'), 'utf8');
    for (const term of ['36 / 30장', '41 / 97개', '120%', '42.3%', '56개', '자동 합격 보류'])
      expect(figure).toContain(term);
    expect(report).not.toContain('모든 화면과 같은 수');
    // 놓친 불량이 없을 때 순차 검증 상한과 추가 필요 수를 예시의 분모에서 다시 확인한다.
    const factor = 20 ** (1 / 41);
    const upper = ((factor - 1) / (factor - 0.4)) * 100;
    const goal = (missed: number) =>
      Math.ceil(Math.log(20 / 0.4 ** missed) / Math.log(0.98 / 0.95)) + missed;
    for (const term of [
      '양품 60장 | 52장 | 6장 | 2장',
      '불량 36장 | 0장 | 3장 | 33장',
      `약 ${upper.toFixed(1)}%`,
      `${goal(0) - 41}개`,
      '자동 합격 141장',
      '자동 불합격 14장',
      '합격 164장',
      '재검 4장',
      '불합격 22장',
    ])
      expect(report).toContain(term);
    const guide = read('auto-pass');
    expect(guide).toContain(`목표 ${goal(0)}개까지 ${goal(0) - 7}개`);
    expect(guide).toContain(`7 / ${goal(1)}개`);
    expect(guide).toContain(`목표까지 ${goal(1) - 7}개가 남았`);
    expect(guide).toContain('7개 중 1개');
    expect(guide).toContain('92.2%');
    expect(guide).toContain('13.7%');
  });
  it('화면별 단축키와 불량 표시의 경계에서 사람이 판단할 일을 구분한다', () => {
    const quality = read('quality');
    expect(quality).not.toContain('images/shortcuts.png');
    for (const term of [
      drafts.keys.acceptAll[0],
      '고르지 않았으면 첫 초안',
      '판정에 동의',
      '다른 의견',
      '다른 모델의 부분 평가',
    ])
      expect(quality).toContain(term);
    expect(read('quick-start')).toContain('다른 모델의 부분 평가');
    const guide = read('labelling-guide');
    expect(guide).toContain('크기를 확인할 수 없으면');
    expect(guide).toContain('승인한 불량의 최소 크기는 그대로 유지합니다.');
    expect(guide).toContain('입력 픽셀 수만으로 양품을 판정하지 마십시오.');
    expect(guide).toContain('긁힘의 끝');
    expect(guide).not.toMatch(/<https?:\/\//);
  });

  it('자동 불합격 중지의 근거를 현재 표본과 구별하고 알림 수신 뒤에도 중지를 확인한다', () => {
    const guide = read('auto-pass');
    for (const item of [
      calibration.noticeTrigger(2, 2),
      calibration.noticeTriggerUnknown,
      calibration.noticeUnconfirmed,
    ])
      expect(guide).toContain('`' + item + '`');
    expect(guide).toContain('두 집계를 더하지 마십시오.');
    const admin = read('administrator');
    expect(admin).toContain('`' + summary.alerts.suspended(1) + '`');
    expect(admin).toContain('통보를 받아도 자동 불합격은 재개되지 않습니다.');
    expect(admin).toContain('`' + summary.alerts.openSettings + '`');
  });

  it('재전송 접수와 새 수신 결과를 같은 경로의 번호 및 시각으로 구분한다', () => {
    const guide = read('administrator');
    for (const messages of [overview.deliveryFailures, mail.failures])
      for (const label of [messages.retried, messages.retry, messages.settings, messages.retrying])
        expect(guide).toContain('`' + label + '`');
    for (const label of [
      summary.alerts.blockedMail(1),
      summary.alerts.retrying(1),
      summary.alerts.held(1),
      overview.deliveryFailures.blocked,
      overview.retryReceipts.held(1),
      overview.retryReceipts.others(1),
      mail.failures.blocked,
      overview.retryReceipts.attempts(0),
    ])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('두 경로 모두 문제가 있어도 해당 프로젝트는 한 번만 나옵니다.');
    expect(guide).toContain('마지막 실패 이후의 시각');
    expect(guide).toContain('중계 서버가 받았더라도 받은 편지함을 확인하십시오.');
  });

  it('검사 삭제 뒤 남는 결정 기록과 프로젝트 삭제 뒤의 전송 목록·결과 확인 절차를 구별한다', () => {
    const guide = read('quality').split('**도우미로 프로젝트를 삭제할 때**')[1]!.split('**')[0]!;
    for (const term of [
      '서버 관리자나 프로젝트 담당자',
      '`프로젝트를 만든 시각`',
      '시험·보관',
      '전송 대기와 실패',
      '프로젝트를 삭제하면 결정 기록과 전송 목록도 사라집니다.',
      '프로젝트 밖의 사본',
      '[백업](administrator.md#백업과-다른-경로서버로-복구)',
      '`거절`',
      '`승인하고 실행`',
      '`운영 현황 보기`',
      '지난 요청을 다시 열 수 없습니다.',
      '파일이 남았습니다',
      '삭제 결과를 확인하지 못했습니다',
    ])
      expect(guide).toContain(term);
  });

  it('도우미에서 미리 보기를 못 불러오거나 일부만 선택돼도 전체 승인 대상은 그대로임을 안내한다', () => {
    const guide = read('quality')
      .split('**도우미로 사진을 삭제하기 전 확인할 사항**')[1]!
      .split('**')[0]!;
    expect(guide).toContain('전체 n장 중 나머지 m장 보기');
    expect(guide).toContain('승인 대상은 줄어들지 않습니다');
    expect(guide).toContain('삭제할 사진 목록을 확인할 수 없습니다');
    expect(guide).toContain('삭제한 뒤에는 복구할 수 없습니다.');
  });

  it('모델 평가 집계와 개별 판정 파일, 보고서 화면을 다시 연 뒤의 단추를 구별한다', () => {
    const chapter = read('reports');
    const M = lifecycle.report;
    for (const option of [
      M.ready,
      M.csv,
      M.summaryCsv,
      M.html,
      M.xlsx,
      M.model + ' · ' + M.again,
      M.inspection + ' · ' + M.again,
    ]) {
      expect(chapter).toContain('`' + option + '`');
    }
    expect(chapter).toContain('현장 검사 보고서에는 집계 CSV가 없습니다.');
    expect(chapter).toContain('화면을 떠나기 전에 내려받으십시오.');
    expect(chapter).toContain(
      '화면을 다시 열면 `모델 결과 보고서` 또는 `현장 검사 보고서`를 누릅니다.',
    );
    expect(chapter).toContain('자동 합격 기준과 예외·보류 사유도 함께 나올 수 있습니다.');
    expect(chapter).toContain('0.95는 95%입니다.');
    expect(chapter).toContain('SSIM (×100)');
    expect(chapter).not.toContain('돌아와 `다시 만들기`');
  });

  it('보기 전용으로도 결정 기록과 보고서를 내려받을 수 있음을 안내한다', () => {
    for (const chapter of ['administrator', 'reports', 'quick-start', 'quality']) {
      expect(read(chapter)).toContain('결정 기록과 보고서를 내려받을 수 있습니다.');
    }
    expect(read('administrator')).toContain(permission.viewerDownload);
    expect(read('reports')).toContain(permission.viewerDownload);
    expect(read('quick-start')).not.toContain('프로젝트를 보기만 합니다.');
  });

  it('사용자를 추가하면서 역할을 고르는 절차와 기본 역할의 범위를 설명한다', () => {
    const help = read('administrator').split('### 계정')[1]!.split('### 로그인 유지 시간')[0]!;
    const first = help
      .split('#### 새 사용자 추가')[1]!
      .split('#### 로그인 아이디와 임시 비밀번호')[0]!;
    const steps = parseMarkdown(first).find((block) => block.kind === 'list');
    expect(steps?.ordered).toBe(true);
    expect(steps?.items).toHaveLength(5);
    expect(first).toContain('`사용자 추가`를 누릅니다.');
    expect(first).not.toContain('목록 새로 고침');
    expect(help).toContain('`프로젝트별 역할 선택`을 펼칩니다');
    expect(help).toContain('팀 전체에 열린 프로젝트에서는 `팀 전체 기본 역할`을 받고');
    expect(help).toContain('지정한 사람만 여는 프로젝트는 보이지 않습니다');
    expect(help).toContain('목록을 접어도');
    for (const label of [
      newUser.colEffective,
      newUser.findProject,
      newUser.expandRoles,
      newUser.shrinkRoles,
      newUser.clearSearch,
      newUser.guide,
      newUser.checked,
      newUser.changed,
      newUser.excluded,
      newUser.inherited('보기 전용'),
      newUser.individual('검사자'),
    ])
      expect(help).toContain('`' + label + '`');
    expect(help).toContain('프로젝트 번호로 구별합니다.');
    expect(help).toContain('검색 결과 밖에서 정한 역할');
    expect(help).toContain('표 맨 위');
    expect(help).toContain('추가 시 확인한 권한');
    expect(help).toContain('다음 사용자를 위해 초기값으로 돌아가고 접힙니다.');
    expect(ids('administrator').has('역할별-권한')).toBe(true);
    expect(read('administrator').split('### 역할별 권한')[1]).toContain(permission.viewerDownload);
  });

  it('모의 PLC와 카메라를 시작하는 명령과 실행을 건너뛴 경우를 구별한다', () => {
    const section = read('line-connection')
      .split('### 모의 장치로 먼저 확인하기')[1]!
      .split('### 실제 설비에 연결하기')[0]!;
    for (const script of ['install_smoke.py', 'test_rtsp.py']) {
      const source = 'integrations/tests/' + script;
      expect(section).toContain(source);
      const program = readFileSync(join(MANUAL, '../..', source), 'utf8');
      const labels =
        script === 'install_smoke.py'
          ? [
              'MODU_FAKE_GV',
              'MODU_GENTL_PRODUCER',
              'smoke passed',
              'audit clean',
              'GenICam: skipped',
            ]
          : [
              'MODU_FFMPEG',
              'MODU_MEDIAMTX',
              'test_steady_stream_serves_every_part_and_passes_none',
            ];
      for (const label of labels) {
        expect(program).toContain(label);
        expect(section).toContain(label);
      }
    }
    expect(section).toContain('실제 라인 키나 장비 주소를 넣지 않습니다.');
  });

  it('팀 백업에서 모델과 사진의 해시를 따로 확인하고 누락된 원본을 먼저 보존한다', () => {
    const guide = read('administrator');
    const instructions = guide
      .split('### 백업과 다른 경로·서버로 복구')[1]!
      .split('**단일 사용자 설치**')[0]!;
    expect(instructions).toContain('[백업 기록 읽기](#백업-기록)');
    expect(instructions).toContain('[사진 원본과 재색인](#사진-원본과-재색인)');
    expect(guide).toContain('모델 수량과 해시 일치');
    expect(guide).toContain('`최근 백업 실패 · 결과 없이 끝남`의 시작 시각');
    expect(guide).toContain('`최근 백업 실패`의 종료 시각');
    expect(guide).toContain('`사진 해시 미확인`');
    expect(guide).toContain('`복원할 모델 파일 없음`');
    expect(guide).toContain('웹훅 설정의 제외 여부를 확인할 수 없어 수신 확인을 안내합니다.');
    expect(guide).toContain('사진 목록과 파일 해시 일치');
    expect(guide).toContain('검사 전에 사진을 원본과 대조하십시오');
    expect(guide).toContain('원인을 확인하기 전에 재색인하지 마십시오.');
    expect(guide).toContain('`사진 원본 확인`이 있으면 눌러 해당 프로젝트의 이름과 번호를 대조');
    expect(guide).toContain('현재 폴더에서 사라진 학습 사진은 재색인으로 복구할 수 없습니다');
    expect(guide).toContain('확인 창에서 프로젝트 이름과 번호를 대조하고 `재색인`을 다시 누릅니다');
    for (const chapter of [guide, read('quality')]) {
      expect(chapter).toContain('`유지`, `변경`, `추가`, `목록에서 제외`');
      expect(chapter).toContain('확인한 뒤 사진 폴더나 프로젝트가 바뀌었');
      expect(chapter).toContain('`사진 원본 확인`');
    }
    expect(guide).toContain('작업을 마치면 `사진 폴더 확인`을');
    expect(guide).toContain(
      '완료 안내의 `사진과 이름표 보기`를 눌러 이름표와 표시를 다시 확인하십시오.',
    );
    expect(read('quality')).toContain('프로젝트 담당자도 이 작업은 서버 관리자에게 요청하십시오.');
    expect(read('pilot')).toContain('의도한 변경일 때만 관련 작업이 끝난 뒤');
  });

  it('오늘 검사에서 다른 검사나 되돌린 확정 건수를 더하지 않습니다', () => {
    for (const guide of [read('administrator'), read('pilot')]) {
      expect(guide).toContain('`사람이 확정`');
      expect(guide).toContain('되돌리거나 이어받은 판정');
    }
  });

  it('실시간 검사의 중복 파일은 판정에서 제외하고 장비 확인과 재촬영을 안내한다', () => {
    for (const doc of [read('administrator'), read('inspector')]) {
      expect(doc).toContain('이 프로젝트에서 건너뛴 기록 보기');
      expect(doc).toContain('3장 연속');
      expect(doc).toContain('장비를 확인한 뒤 해당 부품을 다시 촬영해 검사하십시오.');
    }
    expect(read('administrator')).toContain('카메라 멈춤 의심');
  });

  it('실시간 검사에서 파일 대기와 첫 판정 시각, 중지·보관·삭제 당시 미처리 내역을 대조한다', () => {
    const admin = read('administrator').split('### 운영 영역')[1]!.split('### 운영 추이')[0]!;
    const pilot = read('pilot').split('### 운영 · 현황')[1]!.split('### 저장 공간')[0]!;
    for (const section of [admin, pilot]) {
      for (const phrase of [
        '`오늘 마지막 판정`',
        '`대기 중인 파일`',
        '`판정하지 않은 파일`',
        '`처리하지 못한 사진`',
        '`검사 기록 보기`',
        '이후 검사 기록',
        '백업',
      ])
        expect(section).toContain(phrase);
      expect(section).not.toContain('실시간 검사와 라인 키마다 마지막 사진');
      expect(section).not.toContain('실시간 검사의 오늘 마지막 사진');
    }
    for (const phrase of [
      '`마지막 사진`',
      '`오늘 마지막 요청`',
      '`받은 사진이 없습니다.`',
      '`마지막 사진을 받은 시각을 확인할 수 없습니다.`',
      '`오늘 판정 기록 없음`',
      '첫 판정',
      '`대기 중인 파일 수 미확인`',
      '`미처리 수량 미확인`',
      '`보관함`',
      '`삭제됨`',
      '`다른 미처리 내역 n건 보기`',
      '5건',
      '`이전 쪽`',
      '`다음 쪽`',
    ])
      expect(admin).toContain(phrase);
    for (const term of [
      overview.inputs.noneToday,
      overview.inputs.queueUnknown,
      overview.todo.leftUnknown,
      overview.todo.runList,
      overview.todo.openRun,
    ])
      expect(admin).toContain('`' + term + '`');
    for (const name of ['inspector', 'pilot', 'auto-pass'])
      expect(read(name)).toContain('[미처리 내역 대조](administrator.md#미처리-내역-대조)');
    const left = admin.split('### 미처리 내역 대조')[1]!.split('### ')[0]!;
    for (const text of [
      '`처리하지 못한 사진`',
      '`판정하지 않은 파일`',
      '`검사 기록 보기`',
      '이후 검사 기록',
    ])
      expect(left).toContain(text);
    expect(read('inspector').split('### 검사 기록 열기')[1]!.split('## 2.')[0]!).toContain(
      '`판정하지 않은 파일`',
    );
    expect(read('glossary')).toContain('실시간 검사의 마지막 판정 시각');
  });

  it('운영 현황은 확인할 비운영 검사와 운영 검사부터 여는 순서를 설명합니다', () => {
    const guide = read('administrator');
    expect(guide).toContain('비운영 검사 장수를 따로 표시');
    expect(guide).toContain('운영 검사를 먼저 엽니다');
    expect(guide).toContain('비운영 검사 재검 확인 시작');
    for (const page of [guide, read('inspector')]) {
      expect(page).toContain('라벨러와 보기 전용');
      expect(page).toContain('`재검이 남은 최근 운영 검사 보기`');
      expect(page).toContain('비운영 검사에만 재검이 남으면 `재검이 남은 최근 비운영 검사 보기`');
    }
  });

  it('도우미의 사진 처리 진행률과 확정할 사진, 여러 검사와 기간의 링크를 구별한다', () => {
    const guide = read('quality').split('### 도우미')[1]!.split('###')[0]!;
    const section = guide.split('묶음 검사 승인 카드에서는')[1]!.split('이름표를 가져올 때는')[0]!;
    for (const phrase of [
      '`검사 진행 확인`',
      '검사 이름',
      '`사진 처리 완료`',
      '`확인 대기`',
      '`재검토 필요`',
      '`처리 확인`',
      '`수량 확인`',
      '`검사 보기`',
      'inspector.md#검사-기록-열기',
      '조회할 때',
      '`모델 응답 원문`',
      '사람이 판정을 확정',
      '`조회 당시`',
      '검사 기록을 우선',
      '`실시간 검사 상태 변경`',
      '`중지하는 중`',
      '`중지됨`',
      '`지난 요청`',
      '`접수한 사진 4장 중 4장 처리`',
      '`대기 중인 파일`',
      '`판정하지 않은 파일`',
      '`처리하지 못한 사진`',
      '미처리 사진 수를 더하지 마십시오.',
      '다시 검사하십시오.',
    ])
      expect(section).toContain(phrase);
    expect(guide).toContain('각 기간의 `운영 추이 보기`');
  });

  it('도우미에서 사진과 한 영역, 현장 확인이 필요한 판정을 구별합니다', () => {
    const guide = read('quality')
      .split('**판정을 확정하거나 되돌리기 전 확인할 사항**')[1]!
      .split('**')[0]!;
    for (const phrase of [
      '사진 크게 보기',
      '선택한 영역 확대',
      '사진만 보기',
      '사진 전체 보기',
      '영역 표시',
      '사진 다시 불러오기',
      '확인란을 선택',
      '현장에서 원본과 부품',
      '합격이 재검으로 바뀔 수 있으며 합격 사본도 회수 대상입니다.',
      '영역 확인을 해제해도 합격이 되살아나지 않으므로',
      '처리하지 못한 사진은 합격으로 확정할 수 없습니다.',
      '판정이나 검사 기준이 바뀌었습니다',
      '다른 사람이 검토 중입니다',
      '검사 보기',
      '결정 기록 보기',
    ])
      expect(guide).toContain(phrase);
  });

  it('도우미 설정과 요청은 팀 서버에 로그인한 뒤에만 가능하다고 먼저 안내한다', () => {
    for (const [slug, section, action] of [
      ['quality', '### 도우미', '`도우미 열기`'],
      ['quality', '### 도우미', '머리글의 말풍선 단추를 누릅니다.'],
      ['administrator', '## 9. 도우미 공급자', '`관리` → `도우미 설정`'],
      ['references', '## 서버 폴더와 출력 사본 및 도우미', '[공급자 설정]'],
    ] as const) {
      const text = read(slug)
        .split(section + '\n')[1]!
        .split('\n#')[0]!;
      const start = text.indexOf(action);
      expect(start).toBeGreaterThan(0);
      const before = text.slice(0, start);
      expect(before).toContain('팀 서버에 로그인한 뒤에만 사용할 수 있습니다.');
      if (slug !== 'references') expect(before).toContain('로그인 없는 단일 사용자 설치');
    }
    expect(read('data-organize')).toContain('팀 서버에 로그인하면 [도우미](quality.md#도우미)');
  });

  it('사내 모델의 주소를 바꾸면 저장한 키를 보낼 곳과 대안을 대조한다', () => {
    const guide = read('administrator').split('### 사내 설치 모델로 연결하기')[1]!.split('###')[0]!;
    for (const phrase of [
      '기존 주소',
      '새 주소',
      '저장된 키를 새 주소로 보내도 됩니다.',
      '새 키',
      '저장된 키 지우기',
      '키 유지',
      '사내 모델 키 지우기',
      '복구할 수 없습니다.',
      '모든 사용자가',
      '설정 저장',
      '연결 시험',
    ])
      expect(guide).toContain(phrase);
  });

  it('연결 시험의 일반 답변과 도구 호출, 모델 목록의 표시 범위를 구분한다', () => {
    const guide = read('administrator').split('### 사내 설치 모델로 연결하기')[1]!.split('###')[0]!;
    for (const phrase of [
      '도구 호출을 확인하지 못했습니다.',
      '모델 목록',
      '50개',
      '목록이 비어 있습니다.',
      '모델 목록을 확인하지 못했습니다.',
      '시험 토큰 수',
    ])
      expect(guide).toContain(phrase);
    expect(read('quality').split('### 도우미\n')[1]!.split('###')[0]!).toContain(
      '도구 호출을 확인하지 못한',
    );
  });

  it('사내 설치 모델 이름과 인증서의 한도를 확인한다', () => {
    const guide = read('administrator').split('### 사내 설치 모델로 연결하기')[1]!.split('###')[0]!;
    for (const phrase of ['첫 글자', '200자', '65,536', 'PEM', '개인 키'])
      expect(guide).toContain(phrase);
  });
  it('모델 주소를 고칩니다', () => {
    const guide = read('administrator').split('### 사내 설치 모델로 연결하기')[1]!.split('###')[0]!;
    for (const phrase of ['300자', '1~65,535', '물음표', '저장된 주소 없음', '보이지 않는 문자'])
      expect(guide).toContain(phrase);
  });
  it('회사 키와 사내 설치 모델 키의 입력 조건을 구별한다', () => {
    const guide = read('administrator').split('## 9. 도우미 공급자')[1]!;
    expect(guide.split('### 회사 API 키로 연결하기')[1]!.split('###')[0]).toContain('앞뒤 공백');
    const local = guide.split('### 사내 설치 모델로 연결하기')[1]!.split('###')[0]!;
    for (const phrase of ['앞뒤 공백', '보이지 않는 문자', '4,096자'])
      expect(local).toContain(phrase);
  });
  it('도우미 설정이 바뀌면 저장이나 시험을 반복하기 전에 다시 읽도록 안내한다', () => {
    const guide = read('administrator').split('## 9. 도우미 공급자')[1]!.split('###')[0]!;
    for (const phrase of [
      '도우미 설정이 바뀌었습니다',
      '도우미 설정을 확인할 수 없습니다',
      '저장된 설정 다시 읽기',
      '새로 입력한 키',
      '사진 파일명',
      '연결 시험',
      '저장된 키 지우기',
    ])
      expect(guide).toContain(phrase);
  });

  it('도우미 답변과 사용량 표에서 미확인 수, 추정치와 실제 0을 구별하도록 안내한다', () => {
    const guide = read('administrator').split('### 사용량 확인하기')[1]!.split('###')[0]!;
    for (const phrase of ['미확인', '0개', '추정', '이전 기록', '토큰 합계', '실제 요금'])
      expect(guide).toContain(phrase);
    // 답변 아래에는 사용량이 없다. 관리자가 보는 곳만 알려 준다.
    const answers = read('quality').split('### 도우미\n')[1]!.split('###')[0]!;
    expect(answers).toContain('답변에는 사용량을 표시하지 않습니다.');
    expect(answers).not.toContain('토큰 수');
  });
  it('도우미가 자료나 설정을 바꿀 때는 작업마다 따로 승인을 받는다', () => {
    const guide = read('quality').split('### 도우미\n')[1]!.split('###')[0]!;
    expect(guide).toContain('자료나 설정을 바꾸는 작업마다 따로 승인합니다.');
    expect(read('data-organize')).toContain('사진을 제외하거나 다시 포함할 때도 각각 승인합니다.');
  });
  it('도우미에게 요청할 때와 질문에 답할 때 같은 한도와 전송 키를 안내한다', () => {
    const guide = read('quality').split('### 도우미\n')[1]!.split('4. 승인 카드')[0]!;
    expect(guide).toContain('요청과 답변은 각각 앞뒤 공백을 빼고 4,000자');
    expect(guide).toContain('요청과 답변에 읽을 수 있는 문자를 입력하십시오.');
    const failed = read('quality')
      .split('| `도우미의 응답을 읽을 수 없습니다` |')[1]!
      .split('|')[0]!;
    expect(failed).toContain('개인 구독에서 모델의 질문이 4,000자를 넘으면');
    expect(failed).toContain('질문을 나눠 달라고 요청하십시오.');
    expect(guide).toContain('두 칸 모두 `Enter`로 보내고 `Shift+Enter`로 줄을 바꿉니다.');
  });

  it('도우미를 열 때 화면에 보이는 단추 이름과 마우스를 올렸을 때의 안내를 구분한다', () => {
    const firstStep = read('quality')
      .split('### 도우미\n')[1]!
      .split('\n1. ')[1]!
      .split('\n2. ')[0]!;
    expect(firstStep).toContain(`말풍선 옆에 \`${assistant.name}\``);
    expect(firstStep).toContain('오늘 화면과 관리, 사용 설명서에서는 말풍선만');
    expect(firstStep).toContain(`마우스를 올리면 \`${assistant.toggleOpen}\``);
  });

  it('검사 시작 요청의 접수와 입력 상태 확인을 구분한다', () => {
    const guide = read('quality')
      .split('**도우미로 검사와 사진 복사를 요청할 때**')[1]!
      .split('**도우미로 통보(웹훅)')[0]!;
    for (const label of [
      assistant.tool.start_watch,
      assistant.tool.inspect_folder,
      assistant.tool.inspect_uploaded,
      assistant.results.inspection.state.accepted,
      assistant.open['operate/inspect'],
    ])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('입력 상태');
    expect(guide).toContain('검사 기록을 우선');
  });

  it('도우미의 학습 시작 접수부터 중지 확인까지 실제 표지를 안내한다', () => {
    const guide = read('quality')
      .split('### 도우미\n')[1]!
      .split('**도우미로 검사와 사진 복사를 요청할 때**')[0]!;
    for (const label of [
      assistant.tool.start_training,
      assistant.results.inspection.state.accepted,
      assistant.jobTraining,
      assistant.jobState.stopping,
      assistant.jobState.stopped,
      assistant.open.train,
    ]) {
      expect(guide).toContain('`' + label + '`');
    }
    expect(guide).toContain('최대 회차');
    expect(guide).toContain('`마지막 진행 보고`');
    expect(guide).toContain('멈춘 회차는 `학습 곡선`에 남지 않을 수 있습니다.');
  });

  it('도우미에 별도로 요청하는 작업 중지의 승인과 확인 방법을 안내한다', () => {
    const guide = read('quality')
      .split('### 도우미\n')[1]!
      .split('**도우미로 검사와 사진 복사를 요청할 때**')[0]!
      .split('\n7. ')[1]!;
    for (const label of ['이 작업을 중지하시겠습니까?', '승인하고 실행', '거절', '중지하는 중'])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('작업 상태가 바뀌면');
    expect(guide).toContain('`작업 상태 다시 확인`');
    expect(guide).toContain('중지 요청을 다시 보내지 않습니다.');
    expect(guide).toContain('접수 시각');
    expect(guide).toContain('조회 시각');
    expect(guide).toContain('`중지됨`');
  });

  it('도우미를 멈추는 일과 검사·학습을 중지하는 일을 구분한다', () => {
    const guide = read('quality')
      .split('### 도우미\n')[1]!
      .split('**도우미로 검사와 사진 복사를 요청할 때**')[0]!;
    for (const label of [
      assistant.stop,
      assistant.stopTraining,
      line.live.stop,
      line.live.stopYes,
      inspection.cancel,
      inspection.cancelConfirm,
    ])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('이미 접수한 검사와 학습은');
    expect(guide).toContain('검사 중지 요청을 승인하기 전에');
    expect(guide).toContain('판정하지 않은 사진');
  });

  it('도우미의 연결을 다시 확인하는 일과 실제 전송을 구분한다', () => {
    const guide = read('quality').split('### 도우미')[1]!.split('###')[0]!;
    const admin = read('administrator').split('## 9. 도우미 공급자')[1]!;
    const retention = read('administrator').split('### 모델 자동 정리')[1]!.split('## ')[0]!;
    for (const item of ['`모델 자동 정리 보기`', '`0개`', '`자동으로 지우지 않음`'])
      expect(retention).toContain(item);
    for (const chapter of [guide, admin]) {
      for (const action of [
        '도우미 설정 열기',
        '연결 상태 다시 확인',
        '새 연결을 확인했습니다',
        '도우미 멈추기',
      ])
        expect(chapter).toContain(action);
    }
    expect(guide).toContain('단추가 보이지 않습니다');
    expect(admin).toContain('`관리` → `도우미 설정`');
    expect(guide).toContain('확인만으로는 전송되지 않습니다');
    expect(guide).toContain('사진 파일명을 공급자에게 보낼 수 있습니다.');
    expect(guide).toContain('이미 처리한 단계');
    expect(guide).toContain('`승인 내용 더 보기`');
    expect(guide).toContain('`승인 내용 처음 보기`');
    expect(guide).toContain('지난 요청');
  });

  it('실시간 검사와 사진 복사, 보관과 삭제에서 확인할 내용과 남는 자료를 안내한다', () => {
    const guide = read('quality').split('### 도우미')[1]!.split('###')[0]!;
    const storage = read('administrator').split('## 7. 저장 공간과 보관')[1]!.split('###')[0]!;
    for (const text of [
      '현재 운영 모델의 이름',
      '`이름 바꾸기`',
      '`완료 표시`',
      '예상 사진 간격',
      '검사 화면과 같은 시간대',
      '시작 시각과 폴더',
      '처리한 사진 수와 복사한 사진 수',
      '`수량 확인`',
      '`검사 보기`',
      '이미 만든 사본은 남습니다',
      '새 하위 폴더',
    ])
      expect(guide).toContain(text);
    for (const chapter of [guide, storage]) {
      expect(chapter).toContain('보관한 검사는 계속');
      expect(chapter).toContain('결정 기록과 판정별 사본은 남습니다');
    }
    expect(storage).toContain('운영 모델과 다른 미보관 검사에 쓰인 모델은 계속 보호합니다');
    expect(storage).toContain('해당 검사에서 다시 열 수 없습니다');
  });

  it('도우미가 설정을 바꾸거나 양품 이름표를 찾지 못했을 때 확인할 화면을 안내한다', () => {
    const guide = read('quality');
    for (const item of [
      '양품 이름표를 찾을 수 없습니다',
      '`자동 합격 기준 보기`',
      '`프로젝트 접근 보기`',
      '`사람과 역할 보기`',
      '`두 사람 확인 보기`',
      '`저장한 표본 확인 기준`',
      '문자 읽기와 사진 복원에서는 이 값으로 자동 합격을 결정하지 않습니다.',
      '`변화 감지 보기`',
      assistantLocal.settingsChange.unchanged,
      '`확인한 프로젝트나 설정이 바뀌었습니다`',
      '등록된 이름표',
    ])
      expect(guide).toContain(item);
  });

  it('도우미의 이름표 저장 거절과 가져오기 제외 및 조회 오류를 안내한다', () => {
    const guide = read('quality');
    for (const item of [
      '다른 곳에서 먼저 바뀌었습니다',
      '사진을 다시 연 뒤 저장하십시오',
      '가져온 사진 1장 · 가져오지 않은 파일 1개',
      '저장 공간',
      '접수된 작업',
    ])
      expect(guide).toContain(item);
    expect(read('administrator')).toContain('`상태 다시 읽기`');
    const accounts = read('administrator').split('### 로그인 유지 시간')[0]!;
    expect(accounts).toMatch(/계정 변경 결과를 확인할 수 없습니다\..{0,100}목록 새로 고침/);
    expect(accounts).toContain('표시 이름 아래의 로그인 아이디를 끝자리까지 확인합니다.');
    expect(accounts).toContain('두 값이 같으면 한 번만 표시합니다.');
    expect(accounts).toContain('80자가 넘으면 끝을 자르지 않고 글자 수를 표시합니다.');
    expect(accounts).toContain('`이전 값 유지`');
    expect(accounts).toContain('한 줄만 다시 복사하십시오.');
    expect(read('administrator')).toContain('계정 메뉴를 닫으면 입력한 비밀번호가 지워집니다.');
    expect(read('administrator')).toContain(
      '응답을 기다리다 메뉴를 닫아도 그 응답으로는 이동하지 않습니다.',
    );
    expect(accounts).toContain('사용자 목록만 다시 읽었습니다.');
    expect(accounts).toContain('계정 변경 결과를 확인하지 못했습니다.');
    expect(accounts).toMatch(
      /사용자 목록을 불러오지 못했습니다\.`가 함께 나오면.{1,50}`목록 새로 고침`을 다시 누릅니다/,
    );
    expect(accounts).toContain('입력과 역할 선택 지우기');
    expect(accounts).toContain('본인 행의 `비밀번호 재설정`');
    expect(accounts).toContain('이 브라우저를 포함해 모든 기기에서 로그아웃');
    expect(accounts).toMatch(
      /본인 행의 `비밀번호 재설정`.{1,60}`새 비밀번호 확인`에 같은 비밀번호/,
    );
    expect(accounts).toContain('어떤 비밀번호가 적용됐는지 목록으로 알 수 없습니다.');
    expect(accounts).toContain('`사용자`와 `상태`');
    expect(guide).toContain('서버 관리자에게 공간 확보를 요청합니다.');
    const recovery = read('administrator').split('### 운영 추이')[0]!;
    expect(recovery).toContain('직접 정리할 수 없으면 설치 관리자에게 공간 확보를 요청하십시오.');
    expect(recovery).toContain('이름표 상태 등 한 곳에만 `다시 시도`');
    expect(recovery).toContain('이미 접수된 작업이 있는지 확인하십시오.');
  });

  it('변화 감지의 권한과 세 기준값 및 저장 경로를 안내한다', () => {
    const drift = read('administrator')
      .split('### 변화 감지')[1]!
      .split('### 현장에서 배운 것')[0]!;
    for (const text of [
      '프로젝트 담당자와 서버 관리자',
      '`허용 범위`',
      '`재검률` 20%',
      '`합격 → 불합격 변경률` 2%',
      '`사진 특성 변화` 25%',
      '밝기·선명도·크기',
      '`허용 범위 저장`',
      '`알림`',
    ])
      expect(drift).toContain(text);
  });

  it('삭제한 검사도 기록에 남으며 열 수 있는 재검과 대조 범위가 다름을 안내한다', () => {
    const admin = read('administrator');
    for (const guide of [admin, read('inspector'), read('auto-pass')]) {
      expect(guide).toContain('`삭제한 검사의 확인 대기`');
      expect(guide).toContain('백업');
    }
    for (const guide of [admin, read('inspector')]) {
      expect(guide).toContain('`전체 재검 기록 보기`');
      expect(guide).toContain('삭제 전 백업');
    }
    expect(admin).toContain('다른 검사와 비운영 검사도 표시됩니다.');
    const trends = admin.split('### 운영 추이')[1]!.split('### 변화 감지')[0]!;
    expect(trends).toContain('선택한 기간만 봅니다.');
    expect(trends).toContain('현재 운영 모델이 합격으로 판단해');
    expect(trends).toContain('`검사 삭제됨`');
    expect(trends).toContain('`사진 다시 읽기`');
  });

  it('오늘 검사와 전체 기간에서 읽지 못한 기록의 범위를 구별한다', () => {
    const guide = read('administrator').split('### 운영 추이')[1]!.split('### 변화 감지')[0]!;
    for (const item of [
      '전체 기간의 결정 기록',
      '집계할 수 있는 기록만 보기',
      '현장 기록',
      '확인 불가',
      '다음 날 0시',
    ])
      expect(guide).toContain(item);
  });

  it('사전 학습 파일을 올리거나 서버에 복사할 때 승인 근거의 길이와 단추를 안내한다', () => {
    const guide = read('administrator').split('### 사전 학습 파일 등록')[1]!.split('### GPU')[0]!;
    expect(guide).toContain('모델 코드와 가중치, 학습 자료의 사용 조건을 각각 검토');
    expect(pretrained.noteHint).toContain('모델 코드와 가중치, 학습 자료의 사용 조건을 각각');
    expect(pretrained.notePlaceholder).toContain('가중치');
    expect(pretrained.notePlaceholder).not.toMatch(/Apache|승인됨/);
    expect(guide).toContain('근거는 앞뒤 공백을 빼고 1~1,000자');
    expect(guide).toContain('이전 승인 근거');
    expect(guide).toContain('운영 검사 전에는 모델의 평가 결과와 지정 상태를 확인하십시오.');
    expect(guide).toContain('운영 모델 지정이 해제될 수 있습니다');
    expect(guide).toContain('`--ack-pretrained-removal`');
    expect(guide).toContain('`해시 확인 후 승인`');
    expect(guide).toContain('같은 기준으로 `라이선스와 승인 근거`를 적고 `서버 파일 확인 후 승인`');
    for (const label of [
      pretrained.pause,
      pretrained.resume,
      pretrained.discard,
      pretrained.reread,
      pretrained.dismiss,
      overview.checkSpace,
    ])
      expect(guide).toContain('`' + label + '`');
    for (const message of [
      pretrained.uploadUnknown,
      pretrained.discardUnknown,
      pretrained.discardFailed,
      pretrained.cleanupFailed,
      pretrained.approvalUnknown,
      pretrained.receiptChanged,
      pretrained.approvalBusy,
      pretrained.approvalChanged,
    ])
      expect(guide).toContain(message);
    expect(guide).toContain('파일 상태만 조회합니다.');
    expect(guide).toContain('받은 파일을 지우지 못했습니다.');
    expect(guide).toContain('같은 이름과 크기의 파일');
    expect(guide).toContain('다시 `받은 부분 버리기`');
    expect(guide).toContain('설치 명령은 승인자 계정을 기록하지 않습니다.');
    expect(guide).toContain('시각 기록 없음');
    expect(guide).toContain('승인자 기록 없음');
    expect(guide).toContain('등록 방법 기록 없음');
    expect(guide).toContain('초와 시간대');
    expect(guide).toContain('설치 명령으로 다시 등록하면 기존 기록이 바뀝니다.');
  });

  it('장치 예약 해제의 권한과 처리 뒤 확인할 사항을 설명한다', () => {
    const guide = read('administrator').split('### GPU')[1]!.split('## 9. 도우미 공급자')[0]!;
    for (const label of [
      '확인이 필요한 장치 예약',
      '예약 해제 검토',
      '확인 근거',
      '예약 유지',
      '예약 해제',
    ])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('서버 관리자');
    expect(guide).toContain('원격');
    expect(guide).toContain('해제 결과를 기록하지 못했습니다');
    expect(guide).toContain('`학습에 사용 허용`');
    expect(guide).toContain('대기열에 표시할 작업이 없어도');
    expect(guide).toContain('`저장 공간 확인 (새 탭)`');
    expect(guide).toContain('확인 근거는 남지만 해제 동의는 취소됩니다.');
    expect(guide).toContain('`확인 근거`를 3~500자');
    expect(guide).toContain('줄바꿈과 보이지 않는 문자를 지우고 한 줄로 입력하십시오.');
    expect(guide).toContain('고른 장치와 동시 학습 수가 남습니다.');
    expect(read('references').split('## 공유 GPU 관리')[1]!.split('## ')[0]!).toContain(
      '확인이 필요한 장치 예약',
    );
  });

  it('저장 공간의 백업 기록에서 바로 복구 절과 판정 대조 범위를 찾을 수 있다', () => {
    const storage = read('administrator').split('## 7. 저장 공간과 보관')[1]!.split('## 8.')[0]!;
    const sections = storage
      .split('### ')
      .slice(1)
      .map((s) => s.split('\n')[0]);
    expect(
      sections.slice(sections.indexOf('백업 기록'), sections.indexOf('백업 기록') + 2),
    ).toEqual(['백업 기록', '백업과 다른 경로·서버로 복구']);
    const record = storage.split('### 백업 기록')[1]!.split('### ')[0]!;
    for (const phrase of [
      backups.archiveDigest,
      backups.unknownDigest,
      backups.snapshot(null),
      backups.decisionsVerified,
      backups.decisionsUnknown,
      backups.decisionScope,
      backups.latestDecision('').trim(),
      'CSV에는 시각이 분까지',
      '초까지 대조하려면 `JSON 줄로 내려받기`',
      '같은 `decisionId`의 `time`',
      backups.noDecisions,
      backups.undated(1),
      backups.compareRecords,
      backups.shipmentHold,
      'sha256sum -- 백업파일.tar.gz',
      '백업 기준 시각부터 복원 완료까지',
      '현장 기록 전체',
      '판정 번호별',
      '파일의 출처',
    ])
      expect(record).toContain(phrase);
    const restore = storage.split('### 백업과 다른 경로·서버로 복구')[1]!.split('### ')[0]!;
    expect(restore).toContain('결정 기록 파일의 해시 기록이 없습니다. 원본과 대조하십시오.');
    expect(restore).toContain('재확인 필요 · 복원한 결정 기록 파일 SHA-256 불일치');
    for (const guide of [read('pilot'), read('references')]) {
      expect(guide).toContain('administrator.md#백업-기록');
      expect(guide).toContain('백업 기준 시각');
      expect(guide).toContain(backups.archiveDigest);
    }
  });

  it('백업이 제외하는 비밀 정보와 중단된 복원 절차를 구분한다', () => {
    const guide = read('administrator')
      .split('### 백업과 다른 경로·서버로 복구')[1]!
      .split('### 검사 출력 사본 보관 기한')[0]!;
    expect(guide).not.toContain('개인 키도 들어 있습니다');
    expect(read('references').split('## 백업과 복구 및 업그레이드')[1]!.split('## ')[0]!).toContain(
      '재설정 필요',
    );
    for (const item of [
      'TLS 개인 키',
      '도우미 키',
      '새 서명 암호',
      '시험 전송',
      '재설정 필요',
      '복원이 중단',
      '같은 백업',
      '시험 통보',
      '복원 대상 밖',
      '실행 중인 복원 명령',
      '기존 폴더를 보존',
    ])
      expect(guide).toContain(item);
  });

  it('관리자가 복구할 파일과 중단된 백업을 대조할 기준을 안내한다', () => {
    const guide = read('administrator')
      .split('### 백업 기록')[1]!
      .split('### 백업과 다른 경로')[0]!;
    for (const term of [
      backups.archive,
      backups.verified,
      ...Object.values(backups.result),
      '현장 시간대로 초까지',
      '모델 폴더의 전체 파일 수',
      '시작 시각',
      '중단된 파일을 복구에 쓰지 마십시오.',
    ])
      expect(guide).toContain(term);
  });

  it('한 그림을 다른 이름으로 복사해 다른 절차를 설명하지 않는다', () => {
    const pictures = new Map<string, string>();
    for (const slug of ['', ...pages.map((p) => p.slug)]) {
      const headings = headingIds(parseMarkdown(read(slug)));
      expect(new Set(headings).size, slug).toBe(headings.length);
      for (const node of inlines(parseMarkdown(read(slug)))) {
        if (node.kind !== 'image') continue;
        expect(node.alt.trim().length, node.src).toBeGreaterThan(0);
        const digest = createHash('sha256')
          .update(readFileSync(join(MANUAL, node.src)))
          .digest('hex');
        const same = pictures.get(digest);
        if (same) expect(node.src, slug).toBe(same);
        pictures.set(digest, node.src);
      }
    }
  });
  it('제한된 소유자 권한 복원과 소유권 이전 뒤 두 사람의 역할을 설명한다', () => {
    const guide = read('administrator').split('### 프로젝트 접근')[1]!.split('## 2.')[0]!;
    expect(guide).toContain(ownership.clear);
    expect(guide).toContain(settings.access.fullList);
    expect(guide).toContain(settings.refused.refresh);
    expect(guide).toContain(settings.second.readCurrent);
    // 두 사람 확인은 꺼짐 또는 모든 합격이다(비율 입력 없음).
    expect(guide).toContain('지금 설정을 읽을 수 없으면 바꿀 수 없습니다.');
    expect(guide).toContain('새 소유자와 이전 소유자 두 사람');
    expect(guide).toContain('이전 소유자에게 지정한 개별 역할은 유지');
    expect(guide).not.toContain('소유자는 늘 담당자');
    expect(firstGuide.roles.manager.lines.join(' ')).toContain('운영 권한이 있는 프로젝트 소유자');
    expect(read('quality')).toContain('담당자 권한이 있는 프로젝트 소유자');
    expect(read('glossary')).toContain('팀 전체 기본 역할을 변경하려면 담당자 권한');
    expect(read('administrator')).not.toMatch(
      /프로젝트 소유자와 담당자는|프로젝트 담당자와 소유자는|프로젝트 담당자, 소유자 또는 서버 관리자는/,
    );
  });

  it('저장한 목표와 새로 입력하는 단위를 구분하고 저장이 중단된 경우를 설명한다', () => {
    const guide = read('auto-pass');
    expect(guide).toContain('1.234%');
    expect(guide).toContain('1,000개');
    expect(guide).toContain('12개 이하');
    expect(guide).toContain(evidence.settings.readCriteria);
    expect(guide).toContain('목표와 표본을 함께 바꾸면 한 번에 저장합니다.');
    expect(guide).toContain('어느 한쪽이라도 다른 사람이 먼저 바꾸면 둘 다 저장하지 않습니다.');
    expect(guide).toContain('표본만 바꿀 때에는 목표를 다시 저장하지 않습니다.');
    expect(guide).not.toContain('목표가 먼저 저장됩니다');
    expect(read('administrator')).toContain('여러 종류 분류에서는 저장한 목표');
    expect(read('administrator')).toContain(
      '문자 읽기와 사진 복원에서는 프로젝트 설정의 자동 합격 기준을 편집할 수 없습니다.',
    );
  });

  it('샘플 검증 사진의 수와 담당자의 확인 경로를 구분한다', () => {
    const sample = read('quick-start').split('### 샘플로 먼저 해 보기')[1]!.split('## 2.')[0]!;
    expect(sample).toContain('24장');
    expect(sample).toContain('검증 사진 6장');
    expect(sample).toContain('불량 3장');
    expect(sample).toContain('자동 합격 보류');
    expect(sample).not.toContain('images/sample-result.png');
    const inspector = read('inspector');
    expect(inspector).not.toMatch(
      /images\/(?:team-queue|queue-claimed|review-claimed|review)\.png/,
    );
    expect(inspector).toContain('images/review-needed.png');
    const guide = read('administrator');
    expect(guide).toContain('`제안된 이름표 검토`');
    expect(guide).toContain('`제안 채택`');
    const field = guide.split('### 현장에서 배운 것')[1]!.split('### 모델 패키지')[0]!;
    for (const text of [
      '`판정이 같음`은 1장',
      '`이름표를 확인한 현장 사진`은 0장',
      '10장 이상이면',
      '`빼기`',
      '사람이 합격 또는 불합격으로 확정',
    ])
      expect(field).toContain(text);
    expect(guide).toContain('재검률');
    expect(guide).toContain('아직 알 수 없음');
  });
  it('처리 실패 사진에 합격 단축키를 권하지 않고 불합격 마감과 미처리를 구별한다', () => {
    const guide = read('inspector');
    const steps = guide.split('## 2. 한 장씩 확인')[1]!.split('## 3.')[0]!;
    expect(steps).not.toMatch(/판정하지 못한 사진을 합격으로 확정할 때/);
    expect(steps).toContain('처리 실패 사진은 합격으로 확정할 수 없습니다');
    expect(guide).toContain('`처리 불가 사유`');
    expect(guide).toContain('`불합격으로 마감`');
    expect(guide).toContain('처리하지 않은 사진');
    const stopped = guide.split('### 처리하지 못한 사진')[1]!.split('### 재검토 필요')[0]!;
    expect(stopped).toContain('`확인 시작`을 눌러도 마감할 수 없습니다.');
    expect(stopped).toContain('합격으로 세지 마십시오.');
    expect(stopped).toContain('다시 검사를 요청');
    const path = read('auto-pass').split('### 보류 중의 판정 경로')[1]!.split('## 3.')[0]!;
    const row = path.split('\n').find((line) => line.startsWith('| 검사를 중지해'))!;
    expect(row).toContain('다시 검사');
    expect(row).not.toContain('불합격으로 마감');
    expect(path).toMatch(/재검에 올라온 사진.*처리 불가 사유.*불합격으로 마감/);
    for (const s of [stopped, row]) {
      expect(s).toMatch(/확인 대기(는 없을 수|가 없어도)/);
      expect(s).toContain('출하를 보류');
      expect(s).toContain('`처리하지 못한 사진`');
      expect(s).toContain('`판정하지 않은 파일`');
    }
  });

  it('확인 대기, 저장 평가와 현장 확인 기준을 같은 설명서에서 서로 다르게 안내하지 않는다', () => {
    const pilot = read('pilot');
    const guide = read('auto-pass');
    expect(pilot).not.toContain('확인 대기가 많으면 확정분 수율이 낮게');
    expect(pilot).not.toContain('검사는 학습 대기열과 관계없이 돕니다');
    expect(pilot).toContain('서비스를 재시작하는 동안');
    expect(pilot).toContain('합격 후보가 확인을 기다리면 수율은 범위로 나오고');
    expect(pilot).toContain('범위가 5%p보다 넓으면');
    expect(guide).not.toContain('사람에게 가는 것은 합격 후보와 확신이 낮은 사진뿐');
    const table = guide.split('### 보류 중의 판정 경로')[1]!.split('## 3.')[0]!;
    expect(table).toContain('자동 불합격 중지');
    expect(table).toContain('처리하지 못한 사진');
    expect(guide).toContain('기준 맞춤 보기');
    expect(read('quality')).toContain('10% 이하');
    expect(read('quality')).not.toContain('10% 미만만 찾으면');
    for (const slug of ['auto-pass', 'pilot', 'limits', 'quick-start', 'quality']) {
      const content = read(slug);
      expect(content, slug).toContain('97개');
      expect(content, slug).toMatch(/저장(된)? 평가/);
    }
    expect(read('glossary')).toContain('| 재검률 |');
    expect(read('glossary')).toContain('| 자동 불합격 중지 |');
    expect(read('labelling-guide')).not.toContain('이름표 `불확실`을 만들어 거기에 둡니다');
  });

  it('입력 재개 응답이 끊겼을 때 현재 상태와 이전 사진의 판정을 따로 확인한다', () => {
    const guide = read('administrator').split('## 4. 라인 키와 장비 연결')[0]!;
    for (const text of [
      overview.alerts.resumeLine,
      overview.alerts.resumeUnknown,
      overview.alerts.readInput,
      overview.alerts.closeResume,
      overview.checkSpace,
      '현재 상태 · 중지 해제',
      '결정 기록에서 해당 사진의 판정을 대조하십시오.',
    ])
      expect(guide).toContain(text);
  });

  it('라인 키 번호와 원문을 구분하고 설정이 바뀐 때의 조치를 안내한다', () => {
    const keys = read('administrator')
      .split('## 4. 라인 키와 장비 연결')[1]!
      .split('## 5. 결정 기록과 웹훅')[0]!;
    for (const phrase of [
      line.keys.rename,
      line.keys.saveSettings,
      line.keys.loadCurrent,
      line.keys.fullId,
      line.keys.reload,
      line.keys.revokeKeep,
      line.keys.checkIssued,
      line.keys.issuedChecked,
      '원문을 받지 못한 새 키',
      '회수한 것으로 간주하지 마십시오.',
      '전체 키 번호',
      '감시 상태',
    ])
      expect(keys).toContain(phrase);
    for (const guide of [keys, read('quality')]) {
      expect(guide).toContain(assistantLocal.lineKey.link);
      expect(guide).toContain('키 원문은 입력하지 마십시오.');
    }
  });

  it('처음 읽는 사람도 현재 통보 설정과 시험 전송 번호를 찾아 복구할 수 있다', () => {
    const guide = read('administrator');
    const hook = guide.split('### 통보(웹훅)')[1]!.split('### 통보(메일)')[0]!;
    const mailSection = guide.split('### 통보(메일)')[1]!.split('## 6.')[0]!;
    for (const phrase of [
      '현재 설정 불러오기',
      '서명 암호 닫기',
      '통보 설정 교체',
      line.webhook.confirmResume,
      line.webhook.retryGuide,
      line.webhook.attemptsTitle,
      line.webhook.attemptKind,
      line.webhook.attemptName('test'),
      line.webhook.attemptName('decision'),
      line.webhook.attemptName('reject_suspended'),
      line.webhook.attemptName(null),
      '같은 전송 번호로 시도 횟수를 1부터 다시 셉니다',
      'X-Modu-Timestamp',
      'X-Modu-Delivery-Id',
      'X-Modu-Signature-V2',
      'decisionId',
      '결정·수정과 시험 통보',
      '첫 실패부터 7일',
      '전송 대기 내역이 바뀌었',
      '시험 전송 번호',
      '다시 전송 요청',
    ])
      expect(hook).toContain(phrase);
    for (const phrase of [
      mail.reload,
      mail.statusTitle,
      mail.stateLabel,
      mail.stateOn,
      mail.stateOff,
      mail.unavailable,
      mail.changedLabel,
      mail.savedAddresses(2).replace('2', 'n'),
      '실제 전송 결과는 아래 표에서 확인합니다.',
      '입력 중이던 주소는 화면에 남지만 저장되지 않습니다.',
      mail.failures.retry,
      '시험 메일 전송 번호',
      mail.confirmChange,
      '전송 실패 목록은 남습니다',
      mail.failures.settings,
    ])
      expect(mailSection).toContain(phrase);
    const report = read('reports');
    expect(read('quality')).toContain(assistant.endings.webhookChanged.link);
    expect(read('quality')).toContain('기존 서명 암호를 유지합니다');
    expect(report).toContain('장수 아래의 `현장 검사 보고서`');
    expect(report).toContain('제목 아래');
    expect(report).not.toContain('`검사 보관`의');
    expect(read('quality')).not.toContain('`GPU`의 `검출·분할 사전 학습 파일`');
  });

  it('설명서 표가 중간에 끊겨 문장으로 나오지 않는다', () => {
    const check = (slug: string, blocks: Block[]) => {
      for (const block of blocks) {
        if (block.kind === 'paragraph')
          expect(plainText(block.children), slug).not.toMatch(/^\s*\|/);
        if (block.kind === 'quote') check(slug, block.children);
        if (block.kind === 'list') block.items.forEach((parts) => check(slug, parts));
      }
    };
    for (const { slug } of [{ slug: '' }, ...pages]) check(slug, parseMarkdown(read(slug)));
    const terms = parseMarkdown(read('glossary')).flatMap((block) =>
      block.kind === 'table' ? block.rows.map((row) => plainText(row[0]!)) : [],
    );
    expect(terms).toEqual(
      read('glossary')
        .split('\n')
        .slice(4)
        .filter((row) => row.startsWith('| '))
        .map((row) => row.split('|')[1]!.trim()),
    );
    expect(terms).toContain('기준 리더');
  });

  it('설치·평가 원문의 모든 링크가 대응하는 오프라인 절 하나를 가리킨다', () => {
    const links = new Set<string>();
    for (const { slug } of pages) {
      for (const node of inlines(parseMarkdown(read(slug)))) {
        if (node.kind === 'link' && node.href.startsWith('../')) links.add(node.href);
      }
    }
    expect(links.size).toBeGreaterThanOrEqual(24);
    const anchors = new Set<string>();
    const references = read('references');
    for (const href of links) {
      const target = resolveLink(href);
      expect(target, href).toMatchObject({ kind: 'page', slug: 'references' });
      if (target.kind !== 'page') continue;
      anchors.add(target.anchor);
      const [file, anchor] = href.split('#');
      expect(file, href).toMatch(/^\.\.\/(?:[\w-]+\/)?[\w-]+\.md$/);
      const original = readFileSync(join(MANUAL, file!), 'utf8');
      if (anchor) expect(headingIds(parseMarkdown(original)), href).toContain(anchor);
      const section = references
        .split(/^## /m)
        .find((part) => slugify(part.split('\n')[0] ?? '') === target.anchor);
      expect(section, href).toContain(file!.replace('../', 'docs/'));
      const sourceLine = section?.split('\n').find((line) => line.startsWith('원문 위치 · '));
      expect(sourceLine, href).toContain('`' + file!.replace('../', 'docs/') + '`');
      expect(slugify(sourceLine?.split(' → ')[1] ?? ''), href).toBe(anchor ?? '');
    }
    expect(anchors.size).toBe(links.size);
    expect(resolveLink('../missing.md')).toEqual({ kind: 'repository' });
    expect(resolveLink('../deploy.md#missing')).toEqual({ kind: 'repository' });
  });

  it('사진 검색과 저장한 시점을 열 수 있는 역할 및 검색과 학습 범위의 차이를 설명한다', () => {
    const organize = read('data-organize');
    expect(organize).not.toMatch(
      /보기 전용 포함|보기 전용이 아닌 역할|학습에는 조건과 관계없이 모든 사진이 쓰입니다/,
    );
    expect(organize).toContain('quick-start.md#사진과-이름표-보기');
    expect(organize).toContain('검사자와 보기 전용');
    expect(organize).toContain('라벨러·팀원·담당자·서버 관리자');
    expect(organize).toContain('학습에 사용할 사진을 바꾸지 않습니다');
  });

  it('검사 사진의 두 사람 확인과 이름표 작업을 구별하고 선택 사항인 의견과 재검 복귀를 명시한다', () => {
    const doc = read('inspector');
    expect(doc).toContain('1번째 · 남은 3장');
    expect(doc).toContain('의견은 선택 사항입니다');
    expect(read('administrator')).toContain('앞서 첫 판정을 마친 사진도 다시 확인할 대상');
    expect(doc).toContain('판정에 동의');
    expect(doc).toContain('다른 의견');
    expect(doc).toMatch(/표본 확인.{0,60}재검으로 돌아갑니다/);
    expect(doc).toContain(
      '대상 여부와 관계없이 이 사진과 그 판정을 이어받은 사진은 모두 재검으로 돌아갑니다.',
    );
    expect(doc).toContain('labelling-guide.md#4-두-사람의-일치');
    expect(doc).toMatch(/^[ ]{3,}- .*판정에 동의/m);
  });

  it('촬영 안내에서 입력과 타일 기준을 검사별로 구분하고 사진의 촬영 정보 등록을 안내한다', () => {
    const guide = read('capture-guide');
    expect(guide).toContain('빠른 분류는 256');
    expect(guide).toContain('입력 크기를 따로 정하지 않은 일반 분류는 224');
    expect(guide).toContain('256픽셀 타일');
    expect(guide).toContain('분류와 이상 영역에는 공통 4픽셀 기준이 없습니다');
    expect(guide).toContain('data-organize.md#2-태그와-촬영-정보-지정');
    expect(guide).toContain('data-organize.md#3-csv로-촬영-정보-불러오기');
    expect(guide).toContain('부품 묶음');
    expect(guide).not.toMatch(
      /아직 부품·로트·촬영 시각 칸이 없습니다|이 저장소에 없습니다|타일은 고급 설정의 선택/,
    );
  });

  it('양품만 시험한 결과에서 전부 재검하는 경우와 확인량 예측 보류를 구분한다', () => {
    const section = read('quality').split('## 5. 결과를 읽고 개선')[1]!.split('###')[0]!;
    expect(section).toContain('`' + result2.decision.review + '`');
    expect(section).toContain('사진 1,000장당');
    expect(section).toContain(result2.decision.reviewAll);
    expect(section).toContain('시험 양품 4장');
    expect(section).toContain('자동 불합격 기준도 없으면');
    expect(section).toContain('4장 모두 재검');
    expect(section).toContain('합격 후보가 3장이고 재검이 1장이어도');
    expect(section).toContain('모두 확인하도록 정한 경우를 제외하고 예측을 보류합니다.');
    expect(section).not.toContain('약 250장');
    expect(section).toContain('`지금 할 일`');
  });

  it('현장 후보에서 같은 사진과 새 제안, 분류와 위치 표시, 평가 사진 고정 이후 학습을 나눈다', () => {
    const guide = read('administrator')
      .split('### 현장에서 배운 것')[1]!
      .split('### 모델 패키지')[0]!;
    const { send, review, compare, summary } = fieldLabels;
    for (const label of [
      send.photo,
      send.first,
      send.more,
      send.flagged,
      send.source,
      send.destination(true),
      send.destination(false),
      review.summary,
      review.label,
      review.accept,
      review.reject,
      send.toHoldout,
      send.freeze,
      summary.disagree,
      compare.run,
      compare.model,
    ])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('이름이 같아도');
    expect(guide).toContain('같은 사진은 한 장');
    expect(guide).toContain('새 제안을 채택했다는 뜻이 아닙니다');
    expect(guide).toContain('`' + send.freezeTitle(2) + '`');
    expect(guide).toContain('`' + send.frozen(1) + '`');
    expect(guide).toContain('같은 사진의 판정이 다르면');
    expect(guide).toContain('정확한 사진을 구별할 수 없다면');
    const sendAction = guide.indexOf('`' + send.toCandidate + '`');
    expect(sendAction).toBeGreaterThan(guide.indexOf('정확한 사진을 구별할 수 없다면'));
    expect(guide.indexOf('`' + send.source + '`')).toBeGreaterThan(sendAction);
    expect(guide).toContain('분류 프로젝트에서만');
    expect(guide).toContain('후보로 보낸 사진');
    expect(guide).toContain('검출·분할');
    expect(guide).toContain('고정한 뒤에 학습한');
    expect(guide).toContain('500장');
    for (const target of [
      'quality.md#박스-그리기',
      'quality.md#불량-영역-칠하기',
      'data-organize.md#1-사진-찾기',
    ])
      expect(guide).toContain('(' + target + ')');
  });

  it('처리 시간 안내는 실제 판정 수와 준비 판정을 비교와 별도 측정으로 나눈다', () => {
    const guide = read('limits').split('## 4. 처리 시간')[1]!;
    const quality = read('quality').split('## 4. 학습')[1]!.split('## 5.')[0]!;
    for (const text of [guide, quality]) {
      for (const label of [
        timing.title,
        timing.photos,
        timing.photosValue(5, 1),
        timing.measure,
        timing.remeasure,
      ])
        expect(text).toContain('`' + label + '`');
    }
    for (const label of [
      timing.photosValue(30, 2),
      timing.source.measurement,
      timing.source.comparison,
    ])
      expect(guide).toContain(label);
    expect(guide).toContain('시험 사진, 검증 사진, 나머지 사진');
    expect(guide).toContain('첫 사진부터 다시');
    expect(guide).toContain('완료 시각을 보장하지 않습니다.');
    expect(guide).toContain('후보 시험으로 만든 모델');
    expect(quality).toContain('(limits.md#4-처리-시간)');
  });

  it('패키지를 만든 때와 내려받은 때, 반올림한 수치와 실제 기준을 구별한다', () => {
    const guide = read('administrator').split('### 모델 패키지')[1]!.split('###')[0]!;
    for (const label of [
      modelPackage.build,
      modelPackage.readyTitle,
      modelPackage.contentsTitle,
      modelPackage.contractTitle,
      modelPackage.contractPass,
      modelPackage.contractReject,
      modelPackage.download,
      modelPackage.rebuild,
      modelPackage.licenceTitle,
      modelPackage.contractSuspendYes,
    ])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('서버가 패키지를 만들 때');
    expect(guide).toContain('0.999도 100%');
    expect(guide).toContain('운영 모델을 우선');
    expect(guide).toContain('`' + operation.label + '`');
    expect(guide).toContain('`' + operation.showing + '`');
    expect(guide).toContain('파일 이름의 번호');
    expect(guide).toContain('번호가 다르면 현장에 적용하지 마십시오.');
    for (const key of ['metadata.json', 'modelId', 'policy', 'threshold', 'defectThreshold'])
      expect(guide).toContain('`' + key + '`');
    expect(guide.indexOf('입력 규격')).toBeLessThan(guide.indexOf('zip 내려받기'));
  });

  it('처음 안내는 관리하는 프로젝트의 자동 합격 상태와 이어하기, 상태 미표시를 구분한다', () => {
    const today = read('quick-start').split('### 비밀번호 변경')[0]!;
    const guide = read('auto-pass').split('### 오늘 화면의 자동 합격 구분')[1]!.split('###')[0]!;
    for (const text of [today, guide]) {
      expect(text).toContain('관리 권한이 있고 상태가 확인된 프로젝트');
      expect(text).toContain('`' + home.pass.title + '`');
      expect(text).toContain('`' + home.resume.title + '`에는 같은 표시를 반복하지 않습니다.');
      expect(text).toContain('표시가 없으면 합격 허용으로 판단하지 마십시오.');
      expect(text).not.toContain('`이어하기` 각 줄에는');
    }
    for (const label of [home.pass.result, home.review.open, ...Object.values(evidence.flag)]) {
      expect(guide).toContain('`' + label + '`');
    }
    expect(today).toContain('(auto-pass.md#오늘-화면의-자동-합격-구분)');
    expect(today).toContain('최대 다섯 개');
    expect(today).toContain('권한에 따라 `더보기`');
    expect(read('auto-pass')).toContain('혼자 쓰는 설치에서는 `확인 시작`');
  });

  it('사전 박스를 만들 수 있는 사진과 같은 불량에 겹친 제안의 검수 기록을 구별한다', () => {
    const guide = read('quality').split('### 사전 박스')[1]!.split('###')[0]!;
    expect(guide).toContain('확인하지 않았고 박스가 없는 사진');
    for (const label of [
      prelabel.certain,
      prelabel.proposalsOf(0, 4),
      prelabel.editAccept,
      prelabel.nextProposal,
      prelabelPanel.sideMore,
      prelabel.counters({ accepted: 1, edited: 0, rejected: 3, added: 0 }),
    ])
      expect(guide).toContain(label);
    expect(guide).toContain('`N`으로 다음 제안, `P`로 이전 제안');
    expect(guide).toContain('`Ctrl` 또는 `Alt`와 화살표로 크기');
    expect(guide).toContain('`Shift`와 화살표는');
    expect(guide).toContain('10픽셀');
    expect(guide).toContain('`Enter`로 채택');
    expect(guide).toContain('모두 채택하지 마십시오');
    expect(guide).toContain('불량이 4개');
    const confirm = '`' + prelabel.confirmPhoto + '`';
    expect(guide.split(confirm)).toHaveLength(2);
    expect(guide.indexOf(confirm)).toBeGreaterThan(guide.indexOf('이 사진에는 제안이 없습니다.'));
    expect(read('limits')).toContain('(quality.md#사전-박스)');
  });

  it('합성 미리 보기의 출처와 학습 분할, 합성 전용과 혼합의 장수 및 개수를 구분한다', () => {
    const guide = read('quality').split('### 불량 사진 합성')[1]!.split('###')[0]!;
    for (const label of [
      dataTools.tools,
      synthetic.panelTitle,
      synthetic.photo,
      synthetic.make,
      synthetic.showMask,
      synthetic.downloadImage,
      synthetic.downloadMask,
      training.tabSettings,
      training.experimentalFold(4),
      synthetic.trainTitle,
      synthetic.modeOff,
      synthetic.modeOnly,
      synthetic.modeMixed,
      synthetic.targetClass,
      training.startAdvanced,
      training.showSettings,
      synthetic.recordTitle,
      synthetic.countsTitle,
    ])
      expect(guide).toContain('`' + label + '`');
    expect(guide).toContain('학습 분할의 사진만 선택하십시오.');
    expect(guide).toContain('이전 그림');
    expect(guide).toContain('새로 고른 사진의 이름');
    expect(guide).toContain('오류가 남아 있으면 내려받지 마십시오.');
    expect(guide).toContain('실제 불량 0장');
    expect(guide).toContain('합성한 불량 20개');
    expect(guide).toContain('확인할 수 없는');
    expect(guide).toContain('실제 사진으로만');
    expect(read('limits')).toContain('(quality.md#불량-사진-합성)');
  });

  it('사전 박스를 만들 기준이 없을 때와 한 사진에 제안이 없을 때 모두 원본 확인 방법을 설명한다', () => {
    const section = read('quality').split('### 사전 박스')[1]?.split('###')[0];
    expect(section).toContain(prelabel.budgetNoProposals());
    expect(section).toContain(prelabelPanel.noProposals);
    expect(section).toContain('이 사진에는 제안이 없습니다.');
    expect(section).toMatch(/원본을 확인.{1,80}사진 확인 완료/);
  });

  it('이상 영역의 세 사진 묶음과 양품 이름표를 정하지 않은 분류를 불량 0장으로 오해하지 않게 한다', () => {
    const doc = read('quality');
    expect(doc).toMatch(
      /양품 사진 30장.{1,64}학습용 양품.{1,7}21장.{1,16}기준 설정용 양품.{1,6}5장.{1,50}시험 양품.{1,6}4장/,
    );
    expect(doc).toContain(
      '`양품에 해당하는 이름표를 지정하지 않아 합격·불합격 기준이 없습니다.`가 나오면 불량이 0장이라고 해석하지 마십시오.',
    );
  });

  it('모델 비교의 표와 좁은 화면에 맞춰 사진 구성 기호와 번호 확인 방법을 안내한다', () => {
    const section = read('quality').split('사진별 비교')[0]!;
    expect(section).toMatch(/사진 구성 기호.{1,20}모델 2~5개.{1,6}비교.{1,6}열/);
    expect(section).toMatch(/좁은 화면.{1,18}비교에 넣기/);
    expect(read('quality')).toMatch(/같은 분에 학습한 모델.{1,80}번호를 확인/);
  });

  it('설명서 안의 쪽 링크와 절 링크, 그림이 모두 열린다', () => {
    const broken: string[] = [];
    for (const slug of ['', ...pages.map((p) => p.slug)]) {
      for (const node of inlines(parseMarkdown(read(slug)))) {
        if (node.kind === 'image' && !pictureUrl(node.src)) broken.push(`${slug}: ${node.src}`);
        if (node.kind !== 'link') continue;
        const target = resolveLink(node.href);
        if (target.kind === 'page' && target.anchor && !ids(target.slug).has(target.anchor))
          broken.push(`${slug}: ${node.href}`);
        if (target.kind === 'anchor' && !ids(slug).has(target.anchor))
          broken.push(`${slug}: ${node.href}`);
        if (target.kind === 'repository') broken.push(`${slug}: ${node.href}`);
      }
    }
    expect(broken).toEqual([]);
  });

  it('아직 프로젝트가 없을 때 새로 시작하는 방법과 역할 요청을 모두 설명한다', () => {
    const text = firstGuide.roles.none.lines.join(' ');
    expect(text).toContain('검사 유형');
    expect(text).toContain('샘플로 시작');
    expect(text).toContain('역할을 요청');
    expect(read('quick-start')).toContain('아직 열 수 있는 프로젝트가 없으면');
  });

  it('역할별 안내는 세 줄이고 설명서의 쪽을 가리킨다', () => {
    for (const [role, guide] of Object.entries(firstGuide.roles)) {
      expect(guide.lines, role).toHaveLength(3);
      if ('anchor' in guide) expect(ids(guide.page).has(guide.anchor), role).toBe(true);
      expect(
        pages.some((p) => p.slug === guide.page),
        role,
      ).toBe(true);
    }
  });
});
