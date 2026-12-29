import { createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ownPageLink } from './ownPage';
import { RunTimeline } from './RunTimeline';
import { emptyTimeline, foldEvents } from './timeline';
import type { RunState, ServerEvent } from './types';

const render = (events: ServerEvent[], state: RunState) =>
  renderToStaticMarkup(
    h(
      StaticRouter,
      { location: '/p/demo/data' },
      h(RunTimeline, {
        timeline: foldEvents(emptyTimeline(), events),
        state,
        project: 'demo',
        projectName: '정기 점검',
        choices: {},
        isAdmin: false,
        unavailable: false,
        onAnswer: async () => null,
        onDecide: async () => null,
        onAttach: async () => true,
        onStopTraining: async () => null,
        trainingJob: null,
        settingsHref: '/admin/assistant',
      }),
    ),
  );

describe('사람이 화면에서 직접 하는 일 (R148)', () => {
  const run = 'a'.repeat(32);

  it('사진과 라인 기록은 그 한 건으로, 나머지는 해당 화면으로 잇는다', () => {
    expect(ownPageLink('demo', { screen: 'photo', run, photo: 3 })).toEqual({
      to: `/p/demo/operate/inspect/${run}`,
      label: '검토 화면에서 사진 열기',
      state: { review: true, photoId: '3' },
    });
    expect(ownPageLink('demo', { screen: 'line', decision: run })?.to).toBe(
      `/p/demo/operate/inspect/line/${run}`,
    );
    for (const screen of [
      'operate/model',
      'result',
      'settings',
      'settings#second-check',
      'settings#pass-targets',
      'settings#project-members',
      'operate/inspect',
      'data',
      'operate/drift',
    ])
      expect(ownPageLink('demo', { screen })).toMatchObject({ to: `/p/demo/${screen}` });
  });

  it('전문가에게 물은 질문은 오늘의 그 질문으로 잇는다 (AD-15)', () => {
    const photo = 'expert/p_' + 'a'.repeat(32);
    for (const question of [photo, `${photo}/${'b'.repeat(32)}`])
      expect(ownPageLink('demo', { screen: 'today', question })).toEqual({
        to: '/',
        label: '오늘에서 질문 열기',
        state: { question: { project: 'demo', item: question } },
      });
    for (const question of [undefined, 'inspection/x-1', photo + '/../x'])
      expect(ownPageLink('demo', { screen: 'today', question })).toEqual({
        to: '/',
        label: '오늘 열기',
      });
    const text =
      '사진 ‘a.png’에 대한 질문의 답은 사람이 화면에서 적어야 하므로, 도우미에서는 질문을 끝내지 않습니다.';
    const html = render(
      [
        {
          type: 'error',
          status: 409,
          reason: 'assistant_own_page',
          tool: 'review_action',
          place: { screen: 'today', question: photo },
          text,
        },
      ],
      'failed',
    );
    expect(html).toContain(text);
    expect(html).toContain('오늘에서 질문 열기');
    expect(html).not.toContain('승인하고 실행');
  });

  it('알 수 없는 자리는 잇지 않는다', () => {
    for (const place of [
      null,
      undefined,
      'result',
      { screen: 'admin' },
      { screen: 'https://example' },
      { screen: 'photo', run: '../..', photo: 1 },
      { screen: 'photo', run, photo: '1' },
      { screen: 'photo', run, photo: 0 },
      { screen: 'line', decision: 'x' },
    ])
      expect(ownPageLink('demo', place)).toBeNull();
    expect(ownPageLink(null, { screen: 'result' })).toBeNull();
  });

  it('승인 단추 대신 서버가 보낸 문장과 화면 링크를 보인다', () => {
    const text =
      '사진 ‘점검용.png’의 합격은 도우미에서 기록하지 않습니다. 검토 화면에서 사진을 확인한 뒤 직접 확정하십시오.';
    const html = render(
      [
        {
          type: 'error',
          status: 409,
          reason: 'assistant_own_page',
          tool: 'review_inspection',
          place: { screen: 'photo', run, photo: 1 },
          text,
        },
      ],
      'failed',
    );
    expect(html).toContain('화면에서 직접 처리하십시오');
    expect(html).toContain(text);
    expect(html).toContain(`href="/p/demo/operate/inspect/${run}"`);
    expect(html).not.toContain('승인하고 실행');
  });

  it('놓친 불량은 사진을 고른 사진과 이름표 화면으로 잇는다 (AD-15)', () => {
    const ids = ['p_' + 'a'.repeat(32), 'p_' + 'b'.repeat(32)];
    expect(ownPageLink('demo', { screen: 'data', photos: ids })).toEqual({
      to: `/p/demo/data?show=${ids[0]}%2C${ids[1]}`,
      label: '사진과 이름표에서 사진 2장 선택',
    });
    expect(ownPageLink('demo', { screen: 'data', open: ids[0] })).toEqual({
      to: '/p/demo/data',
      label: '사진과 이름표에서 사진 열기',
      state: { photoId: ids[0] },
    });
    for (const photos of [[], [...ids, '../..'], 'p_1'])
      expect(ownPageLink('demo', { screen: 'data', photos })?.to).toBe('/p/demo/data');
    const text = '선택한 사진 2장에 모델이 놓친 불량이 포함되어 있습니다.';
    const html = render(
      [
        {
          type: 'error',
          status: 409,
          reason: 'assistant_missed_defect',
          tool: 'bulk_move',
          place: { screen: 'data', photos: ids },
          text,
        },
      ],
      'failed',
    );
    expect(html).toContain('모델이 놓친 불량입니다');
    expect(html).toContain(text);
    expect(html).toContain('사진 2장 선택');
  });
});

it('사진이 없는 승인 카드도 화면에 나온 직후에는 승인을 받지 않는다', () => {
  const html = render(
    [
      {
        type: 'approval',
        requestId: 'q',
        tool: 'create_label',
        text: '이름표를 만드시겠습니까?',
        target: {
          project_id: 'demo',
          name: '긁힘',
          writeChange: { lines: ['이름표 ‘긁힘’을 추가합니다.'] },
        },
      },
    ],
    'approval',
  );
  // 받을 수 있게 되기 전까지는 잠겨 있다. 0.4초의 흐름은 web/e2e/crosscheck-review-guard.spec.ts가 확인한다.
  expect(html).toMatch(/<button[^>]*aria-disabled="true"[^>]*>승인하고 실행/);
  expect(html).not.toMatch(/<button[^>]* disabled[^>]*>승인하고 실행/);
  expect(html).not.toMatch(/<button[^>]*disabled[^>]*>거절/);
});
