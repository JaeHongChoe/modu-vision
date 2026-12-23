import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { UpgradeComparisons } from '../../api/setup';
import { createFakeSetup } from '../../api/fake/setup';
import { upgradeComparison as M } from '../../messages.adminSetup';
import { UpgradeComparisonCard } from './UpgradeComparisonCard';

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

  it('로그인 없는 단일 사용자 설치에는 표시하지 않는다', async () => {
    data = await fake(true, false).getUpgradeComparisons();
    expect(page()).toBe('');
  });
});
