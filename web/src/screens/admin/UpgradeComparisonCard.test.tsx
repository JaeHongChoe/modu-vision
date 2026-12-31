import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { UpgradeComparisons } from '../../api/setup';
import { createFakeSetup, FAKE_UPGRADE_NOTICES } from '../../api/fake/setup';
import { upgradeComparison as M } from '../../messages.adminSetup';
import {
  Approval,
  ApprovalScope,
  ReportChanged,
  UpgradeComparisonCard,
} from './UpgradeComparisonCard';

let data: UpgradeComparisons;
vi.mock('../../api/setupHooks', () => ({
  useUpgradeComparisons: () => ({ isSuccess: true, isPending: false, isError: false, data }),
  useUpgradeChange: () => ({ isPending: false, isError: false, mutate: vi.fn() }),
}));

const page = () =>
  renderToStaticMarkup(
    <MemoryRouter>
      <UpgradeComparisonCard />
    </MemoryRouter>,
  );
const fake = (upgradeBlocked: boolean, team = true) =>
  createFakeSetup({
    speedUp: 1000,
    noPretrained: false,
    diskFull: false,
    team,
    upgradeBlocked,
    operating: () => [{ projectId: 'p1', projectName: '외관 검사', modelId: 'job_1' }],
  });

describe('업그레이드 전후 판정 대조', () => {
  beforeEach(async () => {
    data = await fake(true).getUpgradeComparisons();
  });

  it('이전 보고서를 승인할 때만 최신 보고서도 확인하도록 안내한다', () => {
    expect(page()).not.toContain(M.newerReport);
    data.reports.push({ ...data.reports[0]!, id: 'earlier' });
    const html = page();
    expect(html.split(M.newerReport)).toHaveLength(2);
    expect(html.indexOf(M.newerReport)).toBeGreaterThan(html.indexOf(M.approve));
    expect(html.lastIndexOf(M.approve)).toBeGreaterThan(html.indexOf(M.newerReport));
  });

  it('막힌 전환은 바뀐 사진과 승인 단추를 보인다', () => {
    const html = page();
    expect(html).toContain(M.result.blocked);
    expect(html).toContain(`${M.finding.new_pass} · 외관 검사 · sample-0412.png · 불합격 → 합격`);
    expect(html).toContain(M.outcome.returned);
    expect(html).toContain(M.approve);
  });

  it('승인한 보고서는 승인한 사람과 다음 할 일을 보이고 다시 승인할 수 없다', async () => {
    const api = fake(true);
    data = await api.approveUpgradeComparison('r', '사진을 직접 확인했습니다.', 'secret');
    const html = page();
    expect(html).toContain('사진을 직접 확인했습니다.');
    expect(html).toContain(M.approved);
    expect(html).not.toContain(M.approve);
  });

  it('통과한 전환에는 승인 단추가 없고 되돌리는 명령과 보관 기한을 보인다', async () => {
    data = await fake(false).getUpgradeComparisons();
    const html = page();
    expect(html).toContain(M.result.passed);
    expect(html).not.toContain(M.approve);
    expect(html).toContain('--return');
    expect(html).toContain(M.keptOpen);
  });

  it.each([
    [14, '그중 합격 후보 14장'],
    [0, '그중 합격 후보 0장'],
    [null, '그중 합격 후보 기록 없음'],
    [undefined, '그중 합격 후보 기록 없음'],
  ])('판정이 같은 사진 가운데 합격 후보 %s: %s', (held, said) => {
    const model = data.reports[0]!.models[0]!;
    if (held === undefined) delete model.heldCandidates;
    else model.heldCandidates = held;
    expect(page()).toContain(`판정이 같은 사진 117장 · ${said}`);
  });

  it.each([undefined, []])('바뀌는 점이 없는 보고서(%s)에는 제목도 없다', (notices) => {
    data.reports[0]!.notices = notices;
    expect(page()).not.toContain(M.noticesTitle);
  });

  it.each([1, 3])('바뀌는 점 %i줄을 서버가 쓴 그대로 순서대로 승인 단추 앞에 보인다', (count) => {
    const notices = FAKE_UPGRADE_NOTICES.slice(0, count);
    data.reports[0]!.notices = [...notices];
    const html = page();
    const list = html.match(/<ul class="upgrade-notices">(.*?)<\/ul>/s)![1]!;
    expect([...list.matchAll(/<li>(.*?)<\/li>/gs)].map((item) => item[1])).toEqual(notices);
    expect(html.indexOf('upgrade-notices')).toBeLessThan(html.indexOf(M.approve));
  });

  it('되돌리는 명령도 바뀌는 점 뒤에 있다', async () => {
    data = await fake(false).getUpgradeComparisons();
    data.reports[0]!.notices = [...FAKE_UPGRADE_NOTICES];
    const html = page();
    expect(html).toContain(FAKE_UPGRADE_NOTICES[2]);
    expect(html.indexOf('upgrade-notices')).toBeLessThan(html.indexOf('--return'));
  });

  it('기준 자료를 읽을 수 없으면 다음 업그레이드가 막힌다고 알린다', () => {
    expect(page()).toContain(M.defaultSet);
    data.references = [
      { ...data.references[0]!, runId: 'a'.repeat(32), photos: 3, readable: false },
    ];
    expect(page()).toContain(M.referenceUnreadable);
  });

  it('읽지 못한 보고서가 있으면 기록이 없다고 하지 않는다', () => {
    data.reports = [];
    data.unreadable = 1;
    expect(page()).toContain(M.unreadable(1));
    expect(page()).not.toContain(M.empty);
  });

  it('읽지 못한 프로젝트를 폴더 이름으로 알리고 나머지는 그대로 보인다', () => {
    expect(page()).not.toContain('읽지 못한 프로젝트');
    data.unreadableProjects = ['line-b-1a2b3c4d'];
    expect(page()).toContain(M.unreadableProjects(['line-b-1a2b3c4d']));
    expect(page()).toContain('외관 검사');
  });

  it('읽을 수 없어 대조하지 못한 기록의 수와 번호를 표와 승인 화면에 적는다', () => {
    const report = data.reports[0]!;
    const scope = () => renderToStaticMarkup(<ApprovalScope report={report} />);
    expect(page()).not.toContain('읽을 수 없어 제외한 기록');
    expect(scope()).not.toContain(M.unreadApproval);
    report.unreadRecords = [
      {
        projectId: 'p1',
        projectName: '외관 검사',
        total: 4,
        records: ['r-1', 'r-2', 'r-3', 'r-4'],
      },
    ];
    expect(page()).toContain(M.unread(4));
    expect(page()).toContain('r-1, r-2, r-3 외 1건');
    expect(page()).not.toMatch(/<td>(?:(?!<\/td>).)*r-1/s);
    expect(scope()).toContain(M.unreadApproval);
    expect(scope()).toContain('r-1, r-2, r-3, r-4');
    // 대조하기 전에 막힌 보고서에는 표가 없다.
    report.models = [];
    expect(page()).toContain('r-1, r-2, r-3, r-4');
  });

  it('대조하지 못한 결과의 승인은 대조 없이 전환한다고 알리고 원인을 적는다', () => {
    const report = data.reports[0]!;
    const scope = () => renderToStaticMarkup(<ApprovalScope report={report} />);
    expect(scope()).toContain(M.approveBody);
    expect(scope()).not.toContain(M.withoutComparison);
    const cause = '프로젝트 폴더 line-b-1a2b3c4d의 설정을 읽지 못했습니다(JSONDecodeError).';
    report.withoutComparison = true;
    report.models = [];
    report.findings = [{ kind: 'capture_failed', projectName: '전체 프로젝트', cause }];
    expect(page()).toContain(`${M.finding.capture_failed} · 전체 프로젝트 · ${M.cause(cause)}`);
    expect(scope()).toContain(M.withoutComparison);
    expect(scope()).not.toContain('승인하지 않은 변화가 나오면 다시 막습니다');
  });

  it.each([
    ['read', []],
    ['reading', [M.rereading]],
    ['failed', [M.notReread]],
    ['otherSending', [M.otherSending]],
  ] as const)('보고서가 %s이면 승인을 보낼 수 있는지와 그 까닭을 적는다', (reading, said) => {
    const html = renderToStaticMarkup(
      <Approval
        report={data.reports[0]!}
        reading={reading}
        open
        setOpen={() => {}}
        onSend={() => {}}
        onAnswer={() => {}}
      />,
    );
    for (const line of [M.rereading, M.notReread, M.otherSending])
      expect(html.includes(line)).toBe((said as readonly string[]).includes(line));
    expect(html).toContain(M.reason);
  });

  it.each([
    [null, null],
    ['notRecorded', '방금 보낸 승인은 기록되지 않았습니다.'],
    ['recorded', '방금 보낸 승인은 앞의 보고서에 기록되었습니다.'],
    ['unknown', '방금 보낸 승인이 기록되었는지 확인할 수 없습니다.'],
  ] as const)('보고서가 바뀌면 보낸 승인(%s)이 어떻게 되었는지 말한다', (sent, line) => {
    const html = renderToStaticMarkup(<ReportChanged sent={sent} />);
    expect(html).toContain('role="alert"');
    expect(html).toContain(['대조 보고서가 바뀌었습니다.', line].filter(Boolean).join(' '));
    expect(html.includes('방금 보낸 승인')).toBe(sent !== null);
  });

  it('업그레이드의 판정 장치를 다르게 쓴 안내도 다른 안내와 같이 서버가 쓴 그대로 보인다', () => {
    const device = '확인 필요 · 서비스의 판정 장치 cuda:0에서 대조하지 못해 cpu에서 대조했습니다.';
    data.reports[0]!.notices = [FAKE_UPGRADE_NOTICES[0]!, device];
    expect(page()).toContain(`<li>${device}</li>`);
  });

  it('로그인 없는 단일 사용자 설치에는 표시하지 않는다', async () => {
    data = await fake(true, false).getUpgradeComparisons();
    expect(page()).toBe('');
  });
});
