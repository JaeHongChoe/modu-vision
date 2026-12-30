import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { JourneyHeader, type JourneyStep } from './JourneyHeader';

/** 막대의 칸을 [이름, 상태]로 읽는다. */
function bar(
  current: JourneyStep,
  reached: JourneyStep[],
  noTrain: boolean,
  photoCount?: number,
  trained = false,
) {
  const html = renderToStaticMarkup(
    <JourneyHeader
      current={current}
      reached={new Set(reached)}
      trainingRunning={false}
      hasProject
      noTrain={noTrain}
      photoCount={photoCount}
      trained={trained}
      onNavigate={() => undefined}
    />,
  );
  return [...html.matchAll(/<li class="([^"]*)"><button[^>]*aria-label="([^"]*)"/g)].map(
    ([, state, label]) => [label, state],
  );
}

it('검사자의 막대에는 학습 칸이 없고, 남은 칸은 끝낸 그대로다', () => {
  expect(bar('operate', ['start', 'data', 'result', 'operate'], true)).toEqual([
    ['오늘', 'done'],
    ['사진과 이름표', 'done'],
    ['결과 확인', 'done'],
    ['운영', 'cur area'],
  ]);
});

it('아직 결과가 없는 프로젝트에서 검사자의 결과 확인은 빈칸으로 남는다', () => {
  expect(bar('data', ['start', 'data'], true)).toEqual([
    ['오늘', 'done'],
    ['사진과 이름표', 'cur'],
    ['결과 확인', ''],
    ['운영', 'area'],
  ]);
});

it('검사자가 주소로 학습 화면을 열면 지금 있는 칸을 그린다', () => {
  expect(bar('train', ['start', 'data'], true)[2]).toEqual(['학습', 'cur']);
});

it('프로젝트를 읽지 못한 동안에는 지금 있는 칸 말고는 마쳤는지 모르는 칸으로 둔다', () => {
  const html = renderToStaticMarkup(
    <JourneyHeader
      current="result"
      reached={new Set<JourneyStep>(['start'])}
      trainingRunning={false}
      hasProject
      unread
      onNavigate={() => undefined}
    />,
  );
  expect([...html.matchAll(/<li class="([^"]*)">/g)].map(([, state]) => state)).toEqual([
    'done',
    'unread',
    'unread',
    'cur',
    'area unread',
  ]);
});

it('학습하는 사람의 막대는 다섯 칸 그대로다', () => {
  expect(bar('operate', ['start', 'data', 'train', 'result', 'operate'], false, 1, true)).toEqual([
    ['오늘', 'done'],
    ['사진과 이름표', 'done'],
    ['학습', 'done'],
    ['결과 확인', 'done'],
    ['운영', 'cur area'],
  ]);
});

it('운영으로 바로 들어온 빈 프로젝트는 사진 칸이 완료가 아니다', () => {
  expect(bar('operate', ['start', 'data'], false, 0)[1]).toEqual(['사진과 이름표', '']);
  expect(bar('operate', ['start', 'data'], false, 1)[1]).toEqual(['사진과 이름표', 'done']);
});

it('학습 칸은 가 보았는지가 아니라 학습을 마친 모델이 있는지로 채운다', () => {
  const steps: JourneyStep[] = ['start', 'data', 'train', 'result'];
  expect(bar('data', steps, false, 340, true)[2]).toEqual(['학습', 'done']);
  expect(bar('result', steps, false, 340, false)[2]).toEqual(['학습', '']);
});
