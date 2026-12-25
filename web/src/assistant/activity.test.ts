import { readFileSync, readdirSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const SRC = fileURLToPath(new URL('..', import.meta.url));

/**
 * 브라우저 창 전체에서 키를 듣는 모든 곳과, 도우미 안에서 누른 키가 거기에 닿는지. 키를 듣는 화면을 더하면 이 시험이
 * 실패한다: 줄을 더하고 `web/e2e/assistant-keys.spec.ts`나 `web/e2e-assistant/keys.spec.ts`에 그 화면의 키를 더한다.
 *
 * - `stopped`: 도우미가 자기 키를 넘기지 않아 닿지 않는다 (activity.ts의 `keepKeys`).
 * - `asks`: 먼저 받으려고 capture로 듣는다. 도우미의 키인지 `inPanel`로 직접 묻는다.
 * - `hears`: 화면의 일이 아니라서 도우미의 키도 듣는다.
 */
const LISTENERS: [file: string, event: string, phase: 'bubble' | 'capture', panel: string][] = [
  ['assistant/activity.ts', 'keydown', 'capture', 'asks'],
  // 도우미의 키를 멈추는 그 처리.
  ['assistant/activity.ts', 'keydown', 'bubble', 'asks'],
  // 도우미에서 일하는 사람도 로그인한 채로 둔다.
  ['screens/AccountSecurity.tsx', 'keydown', 'capture', 'hears'],
  // F1.
  ['screens/help/HelpButton.tsx', 'keydown', 'capture', 'hears'],
  ['components/ShortcutSheet.tsx', 'keydown', 'capture', 'asks'],
  ['screens/inspection/SettlePanel.tsx', 'keydown', 'capture', 'asks'],
  // 뗀 키는 어디에서 떼도 뗀 것이다. 확정하거나 옮기지 않는다.
  ['screens/inspection/useConfirmGate.ts', 'keyup', 'capture', 'hears'],
  ['components/ZoomStage.tsx', 'keyup', 'bubble', 'hears'],
  ['components/ZoomStage.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/inspection/ReviewMode.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/inspection/LineReview.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/access/SecondInspectionCheck.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/access/SecondLabel.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/prelabel/useProposalReview.ts', 'keydown', 'bubble', 'stopped'],
  ['screens/reading/ReadingData.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/data/ClassificationBoard.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/data/DetectionEditor.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/data/LabelDrafts.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/data/MaskCanvas.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/data/RegionSetup.tsx', 'keydown', 'bubble', 'stopped'],
  ['screens/data/SegmentationEditor.tsx', 'keydown', 'bubble', 'stopped'],
];

const sources = readdirSync(SRC, { recursive: true, withFileTypes: true })
  .filter((f) => f.isFile() && /\.tsx?$/.test(f.name) && !/\.test\.tsx?$/.test(f.name))
  .map((f) => join(f.parentPath, f.name))
  .map((path) => ({
    file: relative(SRC, path).replaceAll('\\', '/'),
    text: readFileSync(path, 'utf8'),
  }));

/** `addEventListener(` 뒤의 인자들. 처리가 함수로 적혀 있어도 마지막 인자까지 읽는다. */
function args(text: string, from: number): string {
  let depth = 1;
  let at = from;
  for (; depth > 0 && at < text.length; at++) depth += { '(': 1, ')': -1 }[text[at]!] ?? 0;
  return text.slice(from, at - 1);
}

describe('도우미에서 누른 키', () => {
  it('키를 듣는 모든 곳이 표에 있다', () => {
    const found = sources.flatMap(({ file, text }) =>
      [...text.matchAll(/addEventListener\(\s*(['"`])(key\w+)\1/g)].map((m) => {
        const rest = args(text, m.index + 'addEventListener('.length);
        const capture = /,\s*(true|\{[^}]*capture:\s*true[^}]*\})\s*,?\s*$/.test(rest);
        return `${file} ${m[2]} ${capture ? 'capture' : 'bubble'}`;
      }),
    );
    expect(found.sort()).toEqual(
      LISTENERS.map(([file, event, phase]) => `${file} ${event} ${phase}`).sort(),
    );
  });

  it('키를 다른 길로 다루는 곳: 스크롤을 따라가는 일을 멈추거나, 막대의 키를 그 사진으로 되돌려준다', () => {
    const listed = sources.filter(
      ({ text }) =>
        /\.onkey(down|up|press)\s*=/.test(text) ||
        [...text.matchAll(/['"`]key(down|up|press)['"`]/g)].some(
          (m) => !/EventListener\(\s*$/.test(text.slice(0, m.index)),
        ),
    );
    expect(listed.map(({ file }) => file).sort()).toEqual([
      // 밝기·대비 막대가 쓰지 않는 키를 자기 사진에서 다시 낸다. 사진이 도우미 밖에 있으므로 위의 표가 그대로 답한다.
      'components/ZoomStage.tsx',
      'screens/admin/useSettingsAnchor.ts',
      'screens/help/HelpScreen.tsx',
    ]);
  });

  it('먼저 듣는 화면은 도우미의 키인지 묻고, 멈출 수 있는 것만 멈춘다', () => {
    for (const [file, event, phase, panel] of LISTENERS) {
      const { text } = sources.find((s) => s.file === file)!;
      if (panel === 'asks') expect(text, file).toMatch(/inPanel\(e\)/);
      if (panel === 'stopped') expect([event, phase], file).toEqual(['keydown', 'bubble']);
    }
  });
});
