import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { JudgmentNotice } from './JudgmentPhoto';
import type { ComponentProps } from 'react';

const caps = vi.hoisted(() => ({ inspection: true }));
vi.mock('../../api/context', () => ({ useCapabilities: () => caps }));

type Args = ComponentProps<typeof JudgmentNotice>;
const active = { id: 'p', activeModelId: 'm' };
const notice = (overrides: Partial<Args> = {}) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <JudgmentNotice judged={{ tone: 'recheck', trial: false }} project={active} {...overrides} />
    </MemoryRouter>,
  );

it('운영 모델의 재검도 이 화면에서는 검사 기록과 재검 대기 목록에 남지 않는다', () => {
  const html = notice();
  expect(html).toContain('이 판정은 검사 기록과 재검 대기 목록에 남지 않습니다.');
  expect(html).toContain('href="/p/p/operate/inspect"');
});
it('합격과 불합격 또는 종류를 보여 줄 때 기록 안내에 재검이라는 말을 섞지 않는다', () => {
  for (const tone of ['ok', 'bad', 'kind'] as const) {
    const html = notice({ judged: { tone } });
    expect(html).toContain('이 판정은 검사 기록에 남지 않습니다.');
    expect(html).not.toContain('재검');
  }
});
it('시험 판정·검사 금지·권한 부족이면 폴더 검사로 유도하지 않는다', () => {
  for (const html of [
    notice({ judged: { tone: 'recheck', trial: true } }),
    notice({ project: { id: 'p' } }),
    notice({ blocked: true }),
    notice({ project: { ...active, blockedModelIds: ['m'] } }),
    notice({ project: { ...active, access: { role: 'inspector', actions: ['read', 'inspect'] } } }),
  ]) {
    expect(html).toContain('재검 대기 목록에 남지 않습니다.');
    expect(html).not.toContain('href=');
  }
});
it('폴더 검사를 지원하지 않는 서버에선 링크를 만들지 않는다', () => {
  caps.inspection = false;
  try {
    expect(notice()).not.toContain('href=');
  } finally {
    caps.inspection = true;
  }
});
