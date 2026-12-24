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
      'operate/inspect',
      'data',
      'operate/drift',
    ])
      expect(ownPageLink('demo', { screen })).toMatchObject({ to: `/p/demo/${screen}` });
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

  it('기록할 사유를 사람이 적지 않았으면 직접 적으라고 안내한다', () => {
    const html = render(
      [
        {
          type: 'error',
          status: 422,
          reason: 'assistant_reason_not_given',
          tool: 'flag_expert',
          text: '작업을 하지 않았습니다.',
        },
      ],
      'failed',
    );
    expect(html).toContain('직접 적은 사유가 필요합니다');
    expect(html).toContain('사유나 메모를 요청에 그대로 적어');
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
