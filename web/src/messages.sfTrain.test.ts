import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { trainingJobFromServer } from './api/http/mapping';
import type { ServerJob } from './api/http/serverTypes';
import { trainingsAhead } from './api/trainingWait';
import type { ModelTiming } from './api/trainingInsight';
import { sfTrain } from './messages.sfTrain';
import { TimingFacts } from './screens/train/ModelTimingView';

const job = (patch: Partial<ServerJob>): ServerJob => ({
  id: 'job_1',
  projectId: 'p1',
  kind: 'training',
  state: 'queued',
  stage: 'waiting',
  ...patch,
});
const waiting = (patch: Partial<ServerJob>) =>
  sfTrain.waiting(trainingJobFromServer(job(patch)).ahead!);

describe('장치를 기다리는 학습', () => {
  it('이 서버에서 앞선 학습의 수를 말하고, 잰 시간이 있을 때만 시간을 더한다', () => {
    expect(waiting({ trainingsAhead: 2, trainingsAheadSeconds: null })).toBe(
      '이 학습은 이 서버의 앞선 학습 2건 다음 순서로 대기 중입니다. 차례가 되면 시작합니다.',
    );
    expect(waiting({ trainingsAhead: 2, trainingsAheadSeconds: 840 })).toContain(
      '앞선 학습이 끝나기까지 약 14분 걸릴 것으로 예상합니다',
    );
  });
  it('앞선 학습이 없거나 서버가 세지 못했으면 수를 지어내지 않는다', () => {
    expect(waiting({ trainingsAhead: 0 })).toContain('앞선 학습은 없으며');
    for (const text of [
      waiting({}),
      waiting({ trainingsAhead: null }),
      sfTrain.waiting(trainingsAhead(undefined)),
    ])
      expect(text).toBe('이 학습은 대기 중입니다. 장치가 배정되면 시작합니다.');
  });
  it('시작한 학습에는 앞선 학습이 없다', () => {
    expect(
      trainingJobFromServer(job({ state: 'running', stage: 'training' })).ahead,
    ).toBeUndefined();
  });
});

describe('실행 중인 학습의 장치', () => {
  const note = (patch: Partial<ServerJob>) => trainingJobFromServer(job(patch)).deviceNote;
  it('서버가 말한 장치를 보이고, 아직 모르면 확인 중이라고 한다', () => {
    expect(note({ state: 'running', stage: 'training', device: 'cuda:1' })).toBe(
      '서버 지정 장치: GPU (작업 내 번호 1)',
    );
    expect(note({ state: 'running', stage: 'preparing', device: null })).toBe(
      '이 학습이 사용하는 장치를 확인하고 있습니다.',
    );
  });
});

describe('측정한 처리 시간', () => {
  const t: ModelTiming = {
    modelId: 'job_1',
    measuredAt: '2026-12-24T00:00:00Z',
    source: 'measurement',
    photos: 30,
    warmup: 2,
    medianMs: 41.46,
    p95Ms: 50,
    minMs: 38,
    maxMs: 55,
    meanMs: 42,
    device: { kind: 'cpu', name: null, provider: 'CPUExecutionProvider', threads: 8 },
    photoSize: { width: 1280, height: 960 },
    photoSizesVary: false,
    smallestPhoto: { width: 1280, height: 960 },
    largestPhoto: { width: 1280, height: 960 },
    inputSize: [640, 640],
    scope: 'server_verdict',
  };
  it('모델 목록의 값은 이 서버에서 잰 값임과 잰 조건을 말한다', () => {
    expect(sfTrain.measured(t.medianMs, '20MB')).toBe(
      '이 서버에서 측정한 판정 시간 41.5 ms/장 · 크기 20MB',
    );
    expect(sfTrain.measured(t.medianMs, null)).not.toContain('크기');
    expect(sfTrain.measuredBasis(t)).toBe(
      'CPU 8스레드 · 사진 1,280×960 · 입력 640×640픽셀 · 30장의 중앙값',
    );
  });
  it('숫자 바로 옆에서 잰 범위에 없는 일을 말하고 배수는 말하지 않는다', () => {
    const html = renderToStaticMarkup(createElement(TimingFacts, { timing: t }));
    const median = /<dt>중앙값<\/dt><dd>(.*?)<\/dd>/.exec(html)?.[1];
    expect(median).toContain('41.5 ms');
    expect(median).toContain(sfTrain.leftOut);
    expect(sfTrain.leftOut).not.toMatch(/[0-9]|배/);
  });
});
