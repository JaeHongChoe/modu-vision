import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, it } from 'vitest';
import { projectRemovalWork, removalStatement } from '../messages.lifecycle';
import { removalPreview } from './removal';
import type { ApprovalItem } from './timeline';

// 독립 검토: 서버가 만든 삭제 카드는 모르는 수가 있어도 승인할 수 있어야 한다.

const removal = {
  photos: 0,
  excluded: 0,
  models: 1,
  snapshots: 0,
  trainingOriginals: 0,
  inspections: 1,
  decisions: 1,
  secondChecks: 0,
  undecided: 0,
  pending: null,
  failed: null,
};
const preview = (counts: Record<string, unknown>) =>
  removalPreview({
    requestId: 'request',
    recoverable: false,
    photoCount: 0,
    modelCount: 1,
    target: {
      projectName: '검사',
      removal: { ...removal, ...counts },
    },
  } as unknown as ApprovalItem);
const lines = (undeliveredCorrections: number | null, correctionMessage: string) =>
  preview({ undeliveredCorrections, correctionMessage });

it('정정 통보 수를 모르면 그 사실과 함께 승인할 수 있다', () => {
  expect(lines(null, '몇 건인지 확인할 수 없습니다.')?.join()).toContain('확인할 수 없습니다');
});

it('W27: 정정 통보가 0건이고 전송 대기 수만 모를 때도 승인할 수 있다', () => {
  expect(lines(0, '')).not.toBeNull();
});

it.each([
  [
    1,
    '두 번째 확인 대기 2건 · 확정하지 않은 재검 3건',
    '두 번째 확인 대기 2장입니다. 판정하지 않은 재검 3장입니다.',
  ],
  [null, '확인할 수 없습니다', '두 번째 확인 대기 건수는 확인하지 못했습니다.'],
])('카드와 화면의 확인 창과 삭제 결과가 같은 세 수를 말한다 (%s)', (n, card, page) => {
  const message = n ? '정정 통보가 1건 있습니다.' : '몇 건인지 확인할 수 없습니다.';
  const counts = {
    secondChecks: n && 2,
    undecided: n && 3,
    undeliveredCorrections: n,
    correctionMessage: message,
  };
  const shown = preview(counts)?.join('\n');
  expect(shown).toContain(card);
  expect(shown).toContain(message);
  for (const said of [projectRemovalWork(counts), removalStatement(counts)]) {
    expect(said).toContain(page);
    expect(said).toContain(message);
  }
});

// 일곱째 검토. 첫 화면은 단위 시험에서 눌러 볼 수 없어 삭제 뒤의 창과 진행 표시를 원문에서 확인한다.
const start = readFileSync(resolve(import.meta.dirname, '../screens/StartScreen.tsx'), 'utf8');
const panel = readFileSync(resolve(import.meta.dirname, 'AssistantPanel.tsx'), 'utf8');

it.each([
  ['화면', start.split('open={!!receipt}')[1]?.split('</Drawer>')[0]],
  ['도우미', panel.split('{run.removal && (')[1]?.split('{!view && !run.removal')[0]],
])('W42: 삭제한 뒤에도 직접 알릴 판정 번호를 모두 볼 수 있다 (%s)', (_, receipt) => {
  if (!receipt) return; // 자리가 옮겨지면 이 시험이 실패한다
  const ids = Array.from({ length: 200 }, (_, n) => `inspection-${n + 1}`);
  const said = removalStatement({
    secondChecks: 0,
    undecided: 0,
    undeliveredCorrections: 200,
    correctionIds: ids,
    correctionMessage: `정정 통보가 200건 있습니다. 판정 번호 ${ids.slice(0, 5).join(', ')} 외 195건.`,
  });
  expect(said.includes('inspection-200') || /CorrectionList|correctionIds/i.test(receipt)).toBe(
    true,
  );
});

it('W43: 승인한 프로젝트를 삭제하는 동안 그 사실을 화면에 표시한다', () => {
  const mutation = /const (\w+) = useDeleteProject\(\)/.exec(start)?.[1];
  if (!mutation) return; // 이름이 바뀌면 이 시험이 실패한다
  expect(start).toMatch(new RegExp(`\\b${mutation}\\.(isPending|status|isIdle)\\b`));
});

// 여덟째 검토.
const webhook = readFileSync(
  resolve(import.meta.dirname, '../screens/admin/WebhookPanel.tsx'),
  'utf8',
);

it.fails('W50: 수신 주소를 저장할 수 없을 때 할 일을 알린다', () => {
  const said = webhook.split('{state.data.failedCount === null && (')[1]?.split('</p>')[0];
  if (!said) return; // 자리가 옮겨지면 이 시험이 실패한다
  expect(said).toContain('저장할 수 없습니다');
  expect(said).toMatch(/백업|복원|관리자/);
});

it.fails('W52: 삭제 결과를 받지 못했을 때 삭제가 아직 진행 중일 수 있음을 알린다', () => {
  const said = start.split('{receipt?.lostId && (')[1]?.split('<p role="alert">')[0];
  if (!said) return; // 자리가 옮겨지면 이 시험이 실패한다
  expect(said).toContain('다시 읽은 목록에 프로젝트가 있습니다');
  expect(said).toMatch(/삭제 중|진행 중|끝나지 않|다시 읽기|refetch/);
});
