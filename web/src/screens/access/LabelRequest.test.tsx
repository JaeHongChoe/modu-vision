import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';
import { ApiProvider, keys, type Api, type Project } from '../../api';
import { errorReferences } from '../../api/errors';
import { createFakeApi } from '../../api/fake';
import type { LabelChanges, LabelRequestView } from '../../api/labelRequests';
import { LabelChangeCell, RecordedMissLines } from '../result/ModelRecord';
import { correctionHold } from './ExpertSlot';
import {
  changeText,
  PhotoLabelRequest,
  readRequests,
  RequestNote,
  requestsKey,
} from './LabelRequest';

const request: LabelRequestView = {
  id: 'r1',
  photoId: 'p1',
  photoName: 'p1.png',
  photoAvailable: true,
  revision: 3,
  original: { label: '긁힘', reviewed: true, classes: {} },
  proposal: { kind: 'label', label: '양품' },
  reason: '조명 반사',
  missed: true,
  requestedBy: '나',
  requestedAt: '2026-12-22T01:00:00Z',
  state: 'open',
  mine: true,
  canWithdraw: true,
};

function render(node: ReactNode, options: { actions?: string[]; items?: LabelRequestView[] } = {}) {
  const client = new QueryClient();
  client.setQueryData(keys.project('p'), {
    id: 'p',
    task: 'goodbad',
    access: { role: 'labeller', actions: options.actions ?? ['read', 'label', 'review'] },
  } as unknown as Project);
  client.setQueryData([...requestsKey('p'), 'all'], {
    items: options.items ?? [],
    unreadable: [],
    total: 0,
  });
  return renderToStaticMarkup(
    <ApiProvider api={createFakeApi() as Api}>
      <QueryClientProvider client={client}>{node}</QueryClientProvider>
    </ApiProvider>,
  );
}

describe('이름표 확인 요청의 상태', () => {
  it('기다리는 요청은 원래 이름표를 쓴다고 밝히고 확정된 것처럼 보이지 않는다', () => {
    const html = render(<RequestNote projectId="p" request={request} />);
    expect(html).toContain('확인 대기');
    expect(html).toContain('다른 사람이 확정할 때까지 원래 이름표를 씁니다.');
    expect(html).toContain('긁힘 → 양품');
    expect(html).toContain('조명 반사');
    expect(html).not.toContain('변경 확정');
  });

  it('취소할 수 없는 사람에게는 취소 단추를 두지 않는다', () => {
    const html = render(
      <RequestNote projectId="p" request={{ ...request, mine: false, canWithdraw: false }} />,
    );
    expect(html).not.toContain('<button');
  });

  it('기다리는 요청이 있으면 같은 사진에 다시 요청하는 단추를 두지 않는다', () => {
    const slot = <PhotoLabelRequest projectId="p" photoId="p1" />;
    expect(render(slot)).toContain('>이름표 확인 요청</button>');
    expect(render(slot, { items: [request] })).not.toContain('>이름표 확인 요청</button>');
    const kept = render(slot, { items: [{ ...request, state: 'kept', canWithdraw: false }] });
    expect(kept).toContain('원래 이름표 유지');
    expect(kept).toContain('>이름표 확인 요청</button>');
  });

  it('검토 권한이 없거나 맞힌 사진이면 요청 단추를 두지 않는다', () => {
    expect(render(<PhotoLabelRequest projectId="p" photoId="p1" />, { actions: ['read'] })).toBe(
      '',
    );
    expect(render(<PhotoLabelRequest projectId="p" photoId="p1" mistake={false} />)).toBe('');
  });

  it('박스 사진의 제안은 종류별 개수와 바꿀 내용을 함께 적는다', () => {
    const original = { reviewed: true, classes: { 찍힘: 2 } };
    expect(changeText('location', { original, proposal: { kind: 'no_defect' } })).toBe(
      '불량 표시: 찍힘 2개 → 불량 표시 모두 지우기',
    );
    // 마스크의 수는 픽셀이므로 개수로 적지 않는다
    expect(changeText('segmentation', { original, proposal: { kind: 'revise' } })).toBe(
      '불량 표시: 찍힘 → 불량 표시 고치기',
    );
  });
});

describe('다시 평가한 기록의 이름표 변경', () => {
  const changes: LabelChanges = {
    since: 'evaluation',
    compared: 40,
    changed: 2,
    toGood: 1,
    toDefect: 0,
    renamed: 0,
    people: [
      { changedBy: '가', confirmedBy: '나', count: 1 },
      { changedBy: '다', confirmedBy: null, count: 1 },
    ],
    openRequests: 1,
  };

  it('바꾼 수를 비교한 수와 함께 적고 확정한 사람과 직접 저장한 사람을 나눈다', () => {
    const html = render(<LabelChangeCell changes={changes} />);
    expect(html).toContain('2 / 40장');
    expect(html).toContain('불량에서 양품으로 1장');
    expect(html).toContain('가 요청 · 나 확정 1장');
    expect(html).toContain('다 직접 저장 1장');
    expect(html).toContain('확인 대기 1장은 원래 이름표로 평가');
  });

  it('기록하지 않은 이전 결과를 0장으로 적지 않는다', () => {
    const html = render(<LabelChangeCell changes={null} />);
    expect(html).toContain('기록 없음');
    expect(html).not.toContain('0');
  });
});

it('확인이 필요한 사진의 번호만 거절 응답에서 읽는다', () => {
  expect(errorReferences('label_confirmation_required', { photoIds: ['a', 3, 'b'] })).toEqual([
    'a',
    'b',
  ]);
  expect(errorReferences('label_confirmation_required', {})).toEqual([]);
});

it('가짜 어댑터의 요청은 확정되지 않고 확인 대기로 남으며 같은 사진을 다시 요청하지 못한다', async () => {
  const api = createFakeApi().labelRequests!;
  const id = 'recent-screw';
  const results = await createFakeApi().getResults(id);
  const photo = results.wrong[0]!.photo.id;
  const input = {
    photos: [{ photoId: photo, revision: 1 }],
    proposal: { kind: 'label' as const, label: '양품' },
    reason: '조명 반사',
  };
  await expect(api.ask(id, { ...input, reason: ' ' })).rejects.toMatchObject({
    code: 'correction_reason_required',
  });
  const made = await api.ask(id, input);
  expect(made.items[0]).toMatchObject({ state: 'open', missed: true, reason: '조명 반사' });
  await expect(api.ask(id, input)).rejects.toMatchObject({ code: 'label_request_open' });
  expect((await api.list(id, 'all', 10)).totals).toMatchObject({ open: 1, confirmed: 0 });
  await api.withdraw(id, made.items[0]!.id, '');
  expect((await api.photo(id, photo)).request).toMatchObject({ state: 'withdrawn' });
});

describe('이름표 변경을 결정할 수 있는 때', () => {
  const editor = { shown: true, unsaved: false, revision: 3 };
  it('사진이 보이고 표시를 모두 저장했을 때만 결정한다', () => {
    expect(correctionHold(null, null)).toBe('photo');
    expect(correctionHold(null, { ...editor, shown: false })).toBe('photo');
    expect(correctionHold(null, { ...editor, shown: false, unsaved: true })).toBe('photo');
    expect(correctionHold(null, { ...editor, unsaved: true })).toBe('unsaved');
    expect(correctionHold(null, editor)).toBeNull();
  });
  it('사진을 크게 연 창에서는 그 사진이 보이는지만 따른다', () => {
    expect(correctionHold({ ready: false }, editor)).toBe('photo');
    expect(correctionHold({ ready: true }, null)).toBeNull();
  });
});

describe('놓친 불량 기록', () => {
  it('뺀 사진이 아니라 불량으로 센 사진과 그 까닭을 말한다', () => {
    const html = render(
      <RecordedMissLines
        misses={{
          total: 5,
          unreadable: 1,
          photos: [
            { id: 'a', name: 'a.png', reason: 'good', unreadable: false },
            { id: 'b', name: 'b.png', reason: 'removed', unreadable: true },
            { id: 'c', name: 'c.png', reason: 'removed', unreadable: false },
          ],
        }}
      />,
    );
    expect(html).toContain('평가에서 놓친 불량으로 기록되어 불량으로 채점: 3장');
    expect(html).toContain('지금 이름표는 양품 1장 · 제외하거나 삭제한 사진 2장');
    expect(html).toContain('원본이나 기록을 읽을 수 없어 놓친 불량으로 계산: 1장');
  });

  it('결과를 읽지 못한 모델이 있으면 놓친 불량이 더 있을 수 있음을 말한다', () => {
    const html = render(
      <RecordedMissLines misses={{ total: 0, unreadable: 0, photos: [], unreadModels: 2 }} />,
    );
    expect(html).toContain(
      '모델 2개의 평가 결과 일부를 읽을 수 없어, 놓친 불량이 더 있을 수 있습니다.',
    );
  });

  it('대조하지 않은 이전 결과는 0장과 구분하고, 달라진 사진이 없으면 줄을 두지 않는다', () => {
    expect(render(<RecordedMissLines misses={null} />)).toContain('대조하지 않은 결과');
    expect(render(<RecordedMissLines misses={{ total: 2, unreadable: 0, photos: [] }} />)).toBe('');
  });
});

describe('확인 요청 목록 읽기', () => {
  const page = (n: number) =>
    Array.from({ length: n }, (_, i) => ({ ...request, id: String(i), photoId: 'p' + i }));

  it('501건을 이어 읽고, 읽는 사이 밀려 겹친 요청은 한 번만 둔다', async () => {
    const all = page(501);
    const asked: [number, number][] = [];
    const api = {
      list: async (_: string, __: string, limit: number, offset = 0) => {
        asked.push([limit, offset]);
        // 두 번째 쪽을 읽기 전에 새 요청이 앞에 들어와 한 건씩 밀렸다
        const rows = offset ? all.slice(offset - 1, offset - 1 + limit) : all.slice(0, limit);
        return { items: rows, unreadable: [], total: 501, totals: {} };
      },
    } as unknown as Parameters<typeof readRequests>[0];
    const read = await readRequests(api, 'p', Infinity);
    expect(asked).toEqual([
      [500, 0],
      [500, 500],
    ]);
    expect(new Set(read.items.map((r) => r.id)).size).toBe(read.items.length);
    expect(read.items.length).toBe(501);
  });

  it('읽을 수 없는 요청도 읽은 줄로 세어 나머지를 빠뜨리지 않는다', async () => {
    const all = page(502);
    const api = {
      list: async (_: string, __: string, limit: number, offset = 0) => {
        const rows = all.slice(offset, offset + limit);
        const lost = rows.filter((r) => r.id === '3' || r.id === '501');
        return {
          items: rows.filter((r) => !lost.includes(r)),
          unreadable: lost.map((r) => ({ id: r.id, photoId: r.photoId, photoName: r.photoName })),
          total: 502,
          totals: {},
        };
      },
    } as unknown as Parameters<typeof readRequests>[0];
    const read = await readRequests(api, 'p', Infinity);
    expect(read.items.length).toBe(500);
    expect(read.unreadable.map((r) => r.id)).toEqual(['3', '501']);
  });
});
