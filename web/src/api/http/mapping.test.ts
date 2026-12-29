import { describe, expect, it } from 'vitest';
import {
  composeJobId,
  confusionFacts,
  datasetFromServer,
  judgmentFromServer,
  labelId,
  labelNameOf,
  photoFromServer,
  projectFromServer,
  projectStatus,
  resultsFromServer,
  splitJobId,
  summaryFromServer,
  taskKindOf,
  trainingJobFromServer,
  stopConfirmed,
  withoutRestorationJob,
} from './mapping';
import { photoRenditions } from '../../domain/photoRenditions';
import type { ValidationFacts } from '../generated';
import type { Results } from '../types';
import type {
  ServerCounts,
  ServerEvaluation,
  ServerJob,
  ServerMistake,
  ServerPhoto,
  ServerProject,
} from './serverTypes';

const project = (over: Partial<ServerProject> = {}): ServerProject => ({
  id: 'p1',
  name: '나사',
  task: 'classification',
  createdAt: '2026-12-01T03:00:00Z',
  variant: null,
  resume: 'photos',
  photoCount: 0,
  labels: [],
  latestJob: null,
  latestModelId: null,
  coverUrl: null,
  ...over,
});

const photo = (id: string, label: string | null, over: Partial<ServerPhoto> = {}): ServerPhoto => ({
  id,
  name: `${id}.png`,
  thumbnailUrl: `/api/v2/projects/p1/photos/${id}/thumbnail`,
  label,
  split: label ? 'train' : null,
  ...over,
});

const job = (over: Partial<ServerJob> = {}): ServerJob => ({
  id: 'job_1',
  projectId: 'p1',
  kind: 'training',
  state: 'running',
  stage: 'training',
  epoch: 1,
  epochs: 4,
  device: 'cpu',
  ...over,
});

describe('ids', () => {
  it('작업 id에 프로젝트 id를 담았다가 되돌린다', () => {
    const id = composeJobId('p1', 'job_17_ab');
    expect(splitJobId(id)).toEqual({ projectId: 'p1', jobId: 'job_17_ab' });
    expect(splitJobId('nope')).toBeNull();
  });
  it('이름표 id는 칸 이름과 겹치지 않는다', () => {
    expect(labelId('unlabeled')).not.toBe('unlabeled');
    expect(labelNameOf(labelId('표면  흠'))).toBe('표면  흠');
    expect(labelNameOf(labelId('양품'))).toBe('양품');
  });
});

describe('프로젝트', () => {
  it.each(['queued', 'running', 'stopping'] as const)(
    '후보 작업 사이에도 오늘은 자동 학습 진행을 안내한다 (%s)',
    (state) => {
      const p = project({
        photoCount: 24,
        lastTraining: {
          id: 'search-1',
          kind: 'automatic',
          state,
          createdAt: null,
          finishedAt: null,
          durationSeconds: null,
          createdBy: null,
        },
      });
      expect(summaryFromServer(p, 'goodbad', null)).toMatchObject({
        resumeAt: 'train',
        statusText: expect.stringContaining('모델 학습 중'),
        badge: { text: '학습 중' },
      });
    },
  );

  it('설치의 작업 기록과 맞지 않는 검사 수를 오늘과 운영에서 함께 읽는다', () => {
    const saved = project({ unlinkedInspections: 3 });
    expect(projectFromServer(saved, 'goodbad').unlinkedInspections).toBe(3);
    expect(summaryFromServer(saved, 'goodbad', null).unlinkedInspections).toBe(3);
    expect(summaryFromServer(project(), 'goodbad', null).unlinkedInspections).toBeUndefined();
  });
  it('갱신 때 양품 이름표를 정하지 못한 양품/불량 프로젝트를 구별한다', () => {
    const saved = project({ normalLabel: null, normalLabelRequired: true, photoCount: 12 });
    expect(projectFromServer(saved, 'goodbad').normalLabelRequired).toBe(true);
    expect(summaryFromServer(saved, 'goodbad', null).normalLabelRequired).toBe(true);
    expect(summaryFromServer(saved, 'goodbad', null).task).toBe('goodbad');
    expect(summaryFromServer(saved, 'goodbad', null).statusText).toBe('양품 이름표를 지정하십시오');
    expect(projectFromServer(project(), 'goodbad').normalLabelRequired).toBeUndefined();
  });
  it('이름표나 프로젝트 생성 방식 대신 검사에 쓸 모델의 분류 방식을 보존한다', () => {
    expect(
      projectFromServer(project({ classificationMode: 'inspection', normalLabel: null }), 'kinds')
        .classificationMode,
    ).toBe('inspection');
    expect(
      projectFromServer(project({ classificationMode: 'sorting', normalLabel: '원판' }), 'goodbad')
        .classificationMode,
    ).toBe('sorting');
    expect(projectFromServer(project(), 'goodbad').classificationMode).toBeUndefined();
  });
  it('서버 진행(resume)과 마지막 작업에서 상태·화면·가 본 단계를 만든다', () => {
    expect(projectStatus(project())).toBe('draft');
    expect(
      projectStatus(project({ latestJob: { id: 'j', kind: 'training', state: 'queued' } })),
    ).toBe('training');
    expect(
      projectStatus(project({ latestJob: { id: 'j', kind: 'training', state: 'stopping' } })),
    ).toBe('training');
    expect(
      projectStatus(project({ latestJob: { id: 'j', kind: 'training', state: 'stopped' } })),
    ).toBe('cancelled');
    expect(projectStatus(project({ latestModelId: 'j' }))).toBe('trained');
    const removed = project({
      resume: 'train',
      latestJob: { id: 'old', kind: 'training', state: 'done' },
    });
    expect(projectStatus(removed)).toBe('draft');
    const historical = projectFromServer({ ...removed, modelCount: 1 }, 'goodbad');
    expect(historical.reached).toContain('result');
    expect(historical.latestModelId).toBeNull();
    expect(historical.status).toBe('draft');
    expect(projectStatus({ ...removed, activeModelId: 'operating' })).toBe('trained');
    expect(summaryFromServer(removed, 'goodbad', null)).toMatchObject({
      resumeAt: 'train',
      latestModelId: null,
    });
    const p = projectFromServer(
      project({ resume: 'results', latestJob: { id: 'j', kind: 'training', state: 'done' } }),
      'goodbad',
    );
    expect(p.reached).toEqual(['start', 'data', 'train', 'result']);
    expect(p.photoCount).toBe(0);
    expect(projectFromServer(project({ photoCount: 7 }), 'kinds').photoCount).toBe(7);
    expect(p.jobId).toBe('p1~j');
    expect(projectFromServer(project(), 'kinds').reached).toEqual(['start', 'data']);
  });
  it('오늘의 분류 이름은 저장된 모델의 판정 방식을 따른다', () => {
    const sorting = project({ classificationMode: 'sorting', variant: 'goodbad' });
    expect(summaryFromServer(sorting, 'goodbad', null).task).toBe('kinds');
    const inspection = project({ classificationMode: 'inspection', variant: 'kinds' });
    expect(summaryFromServer(inspection, 'kinds', null).task).toBe('goodbad');
    expect(summaryFromServer(project(), 'goodbad', null).task).toBe('goodbad');
    const summary = (data: Partial<ServerProject>) =>
      summaryFromServer(
        project({ variant: 'goodbad', normalLabel: null, ...data }),
        'goodbad',
        null,
      ).task;
    expect(summary({})).toBe('goodbad');
    expect(summary({ photoCount: 3, labels: ['원형', '사각'] })).toBe('kinds');
    expect(summary({ photoCount: 3, labels: [] })).toBe('goodbad');
    expect(summary({ photoCount: 3, labels: ['원형'] })).toBe('goodbad');
    expect(summary({ normalLabelCleared: true })).toBe('kinds');
    expect(summary({ normalLabelRequired: null, photoCount: 2, labels: [] })).toBe('goodbad');
    expect(summary({ photoCount: 3, labels: ['원형'], normalLabelCleared: true })).toBe('kinds');
    expect(summary({ photoCount: 3, labels: [], classificationMode: 'sorting' })).toBe('kinds');
    expect(summary({ photoCount: 3, normalLabel: '양품' })).toBe('goodbad');
    const legacy = project({
      variant: null,
      normalLabel: null,
      legacyNormalLabels: ['양품', '정상'],
      photoCount: 12,
    });
    expect(projectFromServer(legacy, 'kinds').legacyNormalLabels).toEqual(['양품', '정상']);
    expect(summaryFromServer(legacy, 'kinds', null).task).toBe('goodbad');
    expect(
      summaryFromServer({ ...legacy, classificationMode: 'sorting' }, 'kinds', null).task,
    ).toBe('kinds');
    expect(summary({ photoCount: 1, legacyNormalLabels: [] })).toBe('kinds');
    expect(summary({ photoCount: 3, classificationMode: 'inspection' })).toBe('goodbad');
  });
  it('양품/불량인지 종류 분류인지는 서버가 돌려주는 variant에서 읽는다', () => {
    expect(taskKindOf('goodbad')).toBe('goodbad');
    expect(taskKindOf('kinds')).toBe('kinds');
    expect(taskKindOf(null)).toBe('kinds');
  });
  it('시작 화면 줄: 어느 화면으로 이어갈지와 문구', () => {
    const ids = { activeModelId: 'one', latestModelId: 'two' };
    expect(summaryFromServer(project(ids), 'goodbad', null)).toMatchObject(ids);
    const s = summaryFromServer(project({ resume: 'train', photoCount: 12 }), 'goodbad', null);
    expect(s.resumeAt).toBe('train');
    expect(s.cover).toBeNull();
    expect(summaryFromServer(project({ resume: 'results' }), 'goodbad', null).resumeAt).toBe(
      'result',
    );
    const photos = summaryFromServer(project({ photoCount: 12 }), 'goodbad', null);
    expect(photos.resumeAt).toBe('data');
    expect(photos.statusText).toContain('사진 12장');
  });
  it('서버가 기록한 샘플 표지를 목록 줄에 옮긴다', () => {
    expect(summaryFromServer(project({ sample: true }), 'goodbad', null).sample).toBe(true);
    expect(summaryFromServer(project({}), 'goodbad', null).sample).toBeUndefined();
  });
});

describe('사진과 이름표', () => {
  const counts: ServerCounts = {
    total: 4,
    train: 3,
    val: 1,
    test: 0,
    unlabeled: 1,
    labels: { 양품: 2, 불량: 1 },
  };
  const photos = [
    photo('a', '양품'),
    photo('b', '불량'),
    photo('c', '양품', { duplicateOf: 'a' }),
    photo('d', null),
  ];
  it('모든 쪽의 사진과 counts로 칸을 만든다 (이름표 순서는 counts를 따른다)', () => {
    const ds = datasetFromServer(photos, counts, (p) => p.thumbnailUrl);
    expect(ds.labels.map((l) => l.name)).toEqual(['양품', '불량']);
    expect(ds.labels[0]?.photoIds).toEqual(['a', 'c']);
    expect(ds.unlabeled).toEqual(['d']);
    expect(ds.photos.c?.duplicateOf).toBe('a');
    expect(ds.photos.a?.url).toBe('/api/v2/projects/p1/photos/a/thumbnail');
    expect(ds.labels[0]?.tone).toBeUndefined();
  });
  it('사진이 한 장도 없는 이름표는 counts에만 있어도 칸이 된다', () => {
    const ds = datasetFromServer([], { ...counts, labels: { 양품: 0 } }, () => '');
    expect(ds.labels).toHaveLength(1);
  });

  it('분류 사진을 확대하면 서버에서 받은 원본 크기를 쓰고 열람자는 미리 보기만 받는다', () => {
    const base = '/api/v2/projects/p1/photos/a';
    const p = photo('a', '불량', {
      width: 6144,
      height: 3072,
      previewUrl: base + '/preview',
      originalUrl: base + '/original',
    });
    const full = photoFromServer(p, p.thumbnailUrl);
    expect(full.original).toEqual({ width: 6144, height: 3072, url: p.originalUrl });
    expect(photoRenditions(full)).toMatchObject({
      baseLongSide: 2048,
      detail: base + '/full.jpg',
    });
    const limited = photoFromServer({ ...p, originalUrl: null }, p.thumbnailUrl);
    expect(limited.original).toEqual({ width: 6144, height: 3072, url: p.previewUrl });
    expect(photoRenditions(limited)).toEqual({ base: p.previewUrl });
    expect(photoFromServer({ ...p, height: null }, p.thumbnailUrl).original).toBeUndefined();
    expect(photoFromServer({ ...p, width: 0 }, p.thumbnailUrl).original).toBeUndefined();
  });
});

describe('만들기 작업', () => {
  it('실행 중: 진행 횟수와 서버가 고른 장치를 보여 준다', () => {
    const t = trainingJobFromServer(job(), { train: 12, validation: 4 });
    expect(t).toMatchObject({
      status: 'running',
      stage: 2,
      round: 2,
      totalRounds: 4,
      trainCount: 12,
      validationCount: 4,
      id: 'p1~job_1',
    });
    expect(t.stageFraction).toBeCloseTo(0.25);
    expect(trainingJobFromServer(job({ epoch: null, epochs: null })).totalRounds).toBe(0);
    // 대기 이유는 서버의 code를 문장으로 바꿔 말하고, 모르는 code는 일반 대기 문장이다
    const waiting = trainingJobFromServer(
      job({ state: 'queued', waitReason: 'insufficient_gpu_memory' }),
    );
    const reserved = trainingJobFromServer(
      job({ state: 'queued', waitReason: 'uncertain_reservation' }),
    );
    expect(reserved.deviceNote).toContain('이전 학습의 종료를 확인하지 못해');
    expect(reserved.deviceNote).toContain('관리자에게');
    expect(reserved.deviceNote).toBe(
      '이전 학습의 종료를 확인하지 못해 장치 예약을 유지하니 관리자에게 장치 사용 여부를 문의하십시오. 서버 관리자는 관리 → GPU에서 예약을 확인하십시오.',
    );
    expect(trainingJobFromServer(job({ device: 'cuda:0' })).deviceNote).toBe(
      '서버 지정 장치: GPU (작업 내 번호 0)',
    );
    expect(waiting.waitReason).toBe('insufficient_gpu_memory');
    const blocked = trainingJobFromServer(
      job({ state: 'queued', waitReason: 'uncertain_reservation' }),
    );
    expect(blocked.deviceNote).toContain('이전 학습의 종료를 확인하지 못해');
    expect(blocked.deviceNote).toContain('관리자');
    expect(blocked.deviceNote).toContain('관리 → GPU');
    expect(blocked.deviceNote).toContain('관리자에게 장치 사용 여부를 문의하십시오.');
    expect(blocked.deviceNote).toContain('서버 관리자는 관리 → GPU에서 예약을 확인하십시오.');
    expect(blocked.deviceNote).not.toContain('바로 시작');
    expect(waiting.deviceNote).toContain('남은 메모리가 이 학습에 모자라');
    expect(
      trainingJobFromServer(job({ state: 'queued', waitReason: 'new_code' })).deviceNote,
    ).toContain('장치가 배정되면');
    expect(t.deviceNote).toContain('cpu');
    expect(t.elapsedSeconds).toBeNull();
    expect(t.timeLeft).toBeNull();
  });
  it('차례를 기다리면 첫 칸에 머물며 이유를 말한다 (그 뒤 자료 준비에서 되돌아가지 않는다)', () => {
    const t = trainingJobFromServer(job({ state: 'queued', stage: 'waiting', epoch: null }));
    expect(t.stage).toBe(0);
    expect(t.queued).toBe(true);
    expect(t.deviceNote).toContain('대기 중');
    const order = [
      job({ state: 'queued', stage: 'waiting', epoch: null }),
      job({ state: 'running', stage: 'preparing', epoch: null }),
      job({ state: 'running', stage: 'starting', epoch: null }),
      job({ state: 'running', stage: 'training' }),
      job({ state: 'running', stage: 'finishing' }),
      job({ state: 'done', stage: 'done' }),
    ].map((j) => trainingJobFromServer(j).stage);
    expect(order).toEqual([0, 0, 1, 2, 3, 4]);
  });
  it('멈추기: 서버가 멈춤을 확인하기 전에는 stopping, 확인된 뒤에만 cancelled', () => {
    expect(trainingJobFromServer(job({ state: 'stopping' })).status).toBe('stopping');
    expect(trainingJobFromServer(job({ state: 'stopped' })).status).toBe('cancelled');
    // 중지 영수증이 있으면 작업자 종료와 장치 반납이 모두 확인되어야 멈춘 것이다
    const receipt = (exitConfirmed: boolean, reservationReleased: boolean) =>
      job({ state: 'stopped', cancel: { requested: true, exitConfirmed, reservationReleased } });
    expect(trainingJobFromServer(receipt(true, false)).status).toBe('stopping');
    expect(trainingJobFromServer(receipt(false, true)).status).toBe('stopping');
    expect(trainingJobFromServer(receipt(true, true)).status).toBe('cancelled');
    expect(stopConfirmed(receipt(true, true))).toBe(true);
    expect(stopConfirmed(job({ state: 'stopping' }))).toBe(false);
  });
  it('준비 중에 멈추면 준비 칸에 머물며 중지하는 중이라고 말한다', () => {
    const t = trainingJobFromServer(job({ state: 'stopping', stage: 'preparing', epoch: null }));
    expect(t.status).toBe('stopping');
    expect(t.stage).toBe(0);
    expect(t.preparation).toBeUndefined();
  });
  it('끝남과 실패', () => {
    expect(
      trainingJobFromServer(job({ state: 'running', stage: 'finishing', epoch: 44, epochs: 50 })),
    ).toMatchObject({ stage: 3, round: 44, totalRounds: 50 });
    expect(trainingJobFromServer(job({ state: 'done', epoch: 4 }))).toMatchObject({
      status: 'done',
      stage: 4,
      stageFraction: 1,
      round: 4,
    });
    const f = trainingJobFromServer(job({ state: 'failed', error: '메모리가 모자라요' }));
    expect(f).toMatchObject({ status: 'failed', error: '메모리가 모자라요' });
  });
});

describe('결과 문장', () => {
  const mistake = (over: Partial<ServerMistake> = {}): ServerMistake => ({
    photo: photo('x', '불량'),
    name: 'x.png',
    truth: '불량',
    prediction: '양품',
    confidence: 0.553,
    summary: '정답 불량, 모델 판정 양품 (확신도 55%). 검증 사진입니다.',
    ...over,
  });
  const evaluation = (over: Partial<ServerEvaluation> = {}): ServerEvaluation => ({
    modelId: 'job_1',
    split: 'val',
    usedForSelection: true,
    correct: 2,
    total: 4,
    mistakes: [mistake()],
    confusion: {
      labels: ['양품', '불량'],
      cells: [
        [2, 0],
        [1, 1],
      ],
    },
    ...over,
  });
  const none = (p: ServerPhoto) => p.thumbnailUrl;

  it('확인용 사진이 모델을 고르는 데도 쓰였으면 점수를 만들지 않고 그렇게 말한다', () => {
    const r = resultsFromServer(evaluation(), none);
    expect(r.score).toBeNull();
    expect(r.tally).toEqual({ correct: 2, total: 4 });
    expect(r.headline).toEqual({
      before: '검증 사진 4장 중 2장 정답',
      highlight: '',
      after: '',
    });
    expect(JSON.stringify([r.score, r.headline, r.facts, r.metrics])).not.toContain('%');
    expect(r.advice).toContain('모델 선택에도 사용되었습니다');
    expect(r.advice).toContain('시험 성적이 아닙니다');
    expect(r.metrics.find((m) => m.term === '모델 선택에 사용')?.value).toBe('예');
    expect(r.advice).toContain('4장뿐');
  });
  it('따로 떼어 둔 시험용 사진이 스무 장부터면 정답 비율을 보조 수치로 둔다', () => {
    const r = resultsFromServer(
      evaluation({ split: 'test', usedForSelection: false, correct: 19, total: 20, mistakes: [] }),
      none,
    );
    expect(r.score).toBe('95%');
    expect(r.headline.before).toBe('시험 사진 20장 중 19장 정답');
    expect(r.advice).toContain('시험 사진으로 확인한 결과');
    expect(r.advice).not.toContain('뿐이어서');
  });
  /** 결과에서 비율을 적을 수 있는 모든 칸 */
  const figures = (r: Results) => JSON.stringify([r.score, r.headline, r.facts, r.metrics]);
  const facts = (over: Partial<ValidationFacts> = {}): ValidationFacts => ({
    split: 'test',
    total: 100,
    defects: 5,
    missed: 5,
    overcalls: 0,
    misclassifiedDefects: 5,
    ...over,
  });
  const tested: Partial<ServerEvaluation> = {
    split: 'test',
    usedForSelection: false,
    mistakes: [],
    confusion: null,
  };

  it('시험 사진 다섯 장을 모두 맞혀도 100%라고 하지 않고 장수만 적는다', () => {
    const r = resultsFromServer(
      evaluation({ ...tested, correct: 5, total: 5 }),
      none,
      {},
      false,
      facts({ total: 5, defects: 1, missed: 0, misclassifiedDefects: 0 }),
    );
    expect(r.headline.before).toBe('시험 불량 1장 중 0장 놓침 · 양품 4장 중 0장 과검출');
    expect(r.score).toBeNull();
    expect(figures(r)).not.toContain('%');
    expect(r.advice).toContain('5장뿐');
  });
  it('불량을 모두 놓친 모델은 정확도 95%가 아니라 놓친 불량을 제목과 큰 숫자로 둔다', () => {
    const r = resultsFromServer(
      evaluation({ ...tested, correct: 95, total: 100 }),
      none,
      {},
      false,
      facts(),
    );
    expect(r.headline.before).toBe('시험 불량 5장 중 5장 놓침 · 양품 95장 중 0장 과검출');
    expect(r.outcome).toMatchObject({ defects: 5, missed: 5, goods: 95, overcalls: 0 });
    expect(r.score).toBe('95%');
    expect(r.metrics.map((m) => m.term).slice(0, 2)).toEqual(['놓친 불량', '과검출']);
  });
  it('모델을 고르는 데 쓴 사진이면 자세한 숫자를 포함해 어느 칸에도 비율이 없다', () => {
    const r = resultsFromServer(
      evaluation({
        split: 'val',
        usedForSelection: true,
        correct: 95,
        total: 100,
        confusion: null,
      }),
      none,
      {},
      false,
      facts({ split: 'val' }),
    );
    expect(figures(r)).not.toContain('%');
    expect(r.metrics.map((m) => m.term)).toEqual([
      '놓친 불량',
      '과검출',
      '정답 수',
      '모델 선택에 사용',
    ]);
    expect(r.headline.before).toContain('검증 불량 5장 중 5장 놓침');
  });
  it('불량이 없거나 다른 묶음에서 센 수이면 놓친 불량을 0장이라고 하지 않는다', () => {
    const read = (f: ValidationFacts | null) =>
      resultsFromServer(evaluation({ ...tested, correct: 30, total: 30 }), none, {}, false, f);
    const goodOnly = read(facts({ total: 30, defects: 0, missed: 0, misclassifiedDefects: 0 }));
    expect(goodOnly.headline.before).toContain('놓친 불량을 확인하지 못했습니다');
    expect(goodOnly.metrics[0]?.value).toBe('미측정');
    for (const other of [null, facts({ split: 'val', missed: 0 })]) {
      expect(read(other).outcome).toBeUndefined();
      expect(read(other).headline.before).toBe('시험 사진 30장 중 30장 정답');
    }
  });
  it('재검으로 보낸 오분류 불량도 제목에 남고, 틀린 사진이 있으면 100%로 올리지 않는다', () => {
    const r = resultsFromServer(
      evaluation({ ...tested, correct: 299, total: 300 }),
      none,
      {},
      false,
      facts({ total: 300, missed: 0, misclassifiedDefects: 1 }),
    );
    expect(r.headline.before).toBe(
      '시험 불량 5장 중 0장 놓침 · 불량을 양품으로 오분류 1장 · 양품 295장 중 0장 과검출',
    );
    expect(r.score).toBe('99% 초과');
  });
  it('이름표별 문장은 혼동 행렬의 숫자에서만 나온다', () => {
    const f = confusionFacts({
      labels: ['양품', '불량'],
      cells: [
        [2, 0],
        [1, 1],
      ],
    });
    expect(f).toEqual([
      { tone: 'ok', text: "'양품' 사진 2장 모두 정답" },
      { tone: 'bad', text: "'불량' 사진 2장 중 1장 정답. 1장은 '양품'으로 오판정" },
    ]);
  });
  it('혼동 행렬이 없으면 맞힌 수 한 줄과 안내만 있다', () => {
    const r = resultsFromServer(evaluation({ confusion: null }), none);
    expect(r.facts).toEqual([{ tone: 'bad', text: '검증 사진 4장 중 2장 정답' }]);
    expect(r.confusion).toBeUndefined();
    expect(r.metricsNote).toBeTruthy();
  });
  it('틀린 사진의 이유와 목록은 같은 확신도, 표시·이름표 의심은 없다', () => {
    const w = resultsFromServer(evaluation(), none).wrong[0];
    expect(w?.reason).toBe('정답 불량, 모델 판정 양품 (확신도 55.3%). 검증 사진입니다.');
    expect(w?.marks).toEqual([]);
    expect(w?.suspectLabel).toBeUndefined();
    expect(w?.confidence).toBe(55.3);
    expect(w?.truth).toEqual({ label: '불량' });
    expect(w?.actions).toEqual([{ action: 'relabel', label: "이름표를 '양품'으로 변경" }]);
  });
  it('저장한 오판정 사진은 현재 권한으로 같은 기록의 원본 또는 미리 보기만 연다', () => {
    const root = '/api/v2/projects/p1/models/m1/evidence/photos/a';
    const source = photo('a', '불량', {
      thumbnailUrl: root + '/thumbnail',
      originalUrl: root + '/original',
      width: 6144,
      height: 3072,
    });
    const saved = evaluation({ mistakes: [mistake({ photo: source })] });
    const opened = (canExport: boolean) =>
      resultsFromServer(saved, (p) => p.thumbnailUrl, {}, canExport).wrong[0]!.photo;
    expect(photoRenditions(opened(false))).toEqual({ base: root + '/preview' });
    expect(photoRenditions(opened(true))).toEqual({
      base: root + '/preview',
      baseLongSide: 2048,
      detail: root + '/original',
    });
  });
  it('사진이 옮겨져 사라졌으면 처리 버튼 없이 이름만 남는다', () => {
    const w = resultsFromServer(evaluation({ mistakes: [mistake({ photo: null })] }), none)
      .wrong[0];
    expect(w?.id).toBe('name:x.png');
    expect(w?.actions).toEqual([]);
    expect(w?.photo.file).toBe('x.png');
  });
  it('보관된 정답·사진과 별도로 지금 보이는 이름표의 판을 저장하고 삭제·이름 변경과 수정 완료를 구별한다', () => {
    const target = { revision: 4, label: '보류', predictionAvailable: true };
    const read = (current: typeof target | null) =>
      resultsFromServer(evaluation({ currentLabels: { x: current } }), none, { x: '오래된 안내' })
        .wrong[0]!;
    const row = read(target);
    expect(row.truth.label).toBe('불량');
    expect(row.currentLabelNote).toBe('현재 이름표 ‘보류’');
    expect(row.correction).toEqual({ revision: 4, label: '양품' });
    expect(row.resolution).toBeUndefined();
    expect(read(null).actions).toEqual([]);
    expect(read(null).currentLabelNote).toContain('삭제');
    expect(read({ ...target, predictionAvailable: false }).actions).toEqual([]);
    expect(read({ ...target, predictionAvailable: false }).currentLabelNote).toContain(
      '현재 목록에 없습니다',
    );
    expect(read({ ...target, label: '양품' }).resolution).toContain('다음 학습에 반영');
  });
  it('처리한 사진은 문구를 단다', () => {
    const r = resultsFromServer(evaluation(), none, { x: "'양품'(으)로 옮겼어요" });
    expect(r.wrong[0]?.resolution).toBe("'양품'(으)로 옮겼어요");
  });
  it('평가할 사진이 없으면 그렇게 말한다', () => {
    const r = resultsFromServer(
      evaluation({ total: 0, correct: 0, mistakes: [], confusion: null }),
      none,
    );
    expect(r.score).toBeNull();
    expect(r.headline.before).toBe('평가할 사진이 없습니다');
  });
});

describe('판정', () => {
  const photo0 = { id: 'judged', file: 'a.png', url: 'blob:x' };
  it('서버가 합격/불합격을 주면 그대로 옮긴다', () => {
    const j = judgmentFromServer(
      { modelId: 'm', name: 'a.png', prediction: '불량', confidence: 0.55, verdict: 'NG' },
      photo0,
      0.4,
    );
    expect(j).toMatchObject({
      tone: 'bad',
      verdict: '불합격',
      confidence: 55,
      seconds: 0.4,
      marks: [],
    });
    expect(j.reason).toContain('확신도 55%');
    expect(
      judgmentFromServer(
        { modelId: 'm', name: 'a', prediction: '정상', confidence: 0.9, verdict: 'OK' },
        photo0,
        null,
      ),
    ).toMatchObject({ tone: 'ok', verdict: '합격' });
  });
  it('판정(verdict)이 null이면 예측한 이름표만 보이고 합격·불합격은 말하지 않는다', () => {
    const j = judgmentFromServer(
      { modelId: 'm', name: 'a.png', prediction: '불량', confidence: 0.7, verdict: null },
      photo0,
      null,
    );
    expect(j).toMatchObject({ tone: 'kind', verdict: '불량', confidence: 70, seconds: null });
    expect(j.reason).toBe("모델 판정: '불량'. 확신도 70%.");
    expect(j.reason).not.toMatch(/합격|불합격/);
  });
  it('확신도가 없으면 확신도를 말하지 않는다', () => {
    const j = judgmentFromServer(
      { modelId: 'm', name: 'a', prediction: '너트', confidence: null, verdict: null },
      photo0,
      null,
    );
    expect(j.confidence).toBeNull();
    expect(j.reason).not.toContain('확신도');
  });
});

describe('판정: 재검(REVIEW)', () => {
  it('판정용 확신도를 보존하고 기준 미달과 자동 합격 보류를 구분한다', () => {
    const judge = (confidence: number, heldModelGood: boolean) =>
      judgmentFromServer(
        {
          modelId: 'm',
          name: 'a.png',
          prediction: '양품',
          confidence,
          heldModelGood,
          verdict: 'REVIEW',
        },
        { id: 'judged', file: 'a.png', url: 'blob:x' },
        null,
      );
    const low = judge(0.9986, false);
    expect(low.confidence).toBe(99.86);
    expect(low.reason).toContain('99.86%');
    expect(low.reason).toContain('기준 미만');
    const held = judge(1, true);
    expect(held.reason).toContain('자동 합격이 보류');
    expect(held.reason).not.toContain('기준 미만');
  });
  it('확신도가 기준 미만이면 불합격이 아니라 재검으로 보인다', () => {
    const j = judgmentFromServer(
      { modelId: 'm', name: 'a.png', prediction: '불량', confidence: 0.55, verdict: 'REVIEW' },
      { id: 'judged', file: 'a.png', url: 'blob:x' },
      0.4,
    );
    expect(j).toMatchObject({ tone: 'recheck', verdict: '재검', confidence: 55 });
    expect(j.reason).toContain('확신도 55%');
    expect(j.reason).toContain('재검');
    expect(j.reason).not.toContain('불합격');
  });
});

describe('작업 단계와 지난 시간', () => {
  it('서버의 stage로 네 단계를 정하고 지난 시간을 그대로 쓴다', () => {
    const at = (stage: string, over: Partial<ServerJob> = {}) =>
      trainingJobFromServer(job({ stage, elapsedSeconds: 12.5, ...over }));
    expect(at('waiting', { state: 'queued' }).stage).toBe(0);
    expect(at('training').stage).toBe(2);
    expect(at('finishing').stage).toBe(3);
    expect(at('done', { state: 'done' }).stage).toBe(4);
    expect(at('training').elapsedSeconds).toBe(12.5);
    expect(at('training').timeLeft).toBeNull();
  });

  it('남은 시간은 서버가 잰 값과 근거를 그대로 쓰고, 근거가 없으면 숫자를 만들지 않는다', () => {
    const pace = trainingJobFromServer(
      job({
        elapsedSeconds: 60,
        timeEstimate: { elapsedSeconds: 60, remainingSeconds: 240, basis: 'pace' },
      }),
    );
    expect(pace.timeLeft).toEqual({ seconds: 240, basis: 'pace' });
    const unknown = trainingJobFromServer(
      job({ timeEstimate: { elapsedSeconds: 3, remainingSeconds: null, basis: 'estimating' } }),
    );
    expect(unknown.timeLeft).toEqual({ seconds: null, basis: 'estimating' });
  });

  it('접수 뒤 학습 자료 준비는 첫 칸의 진행이고, 기존 원본 보관은 남은 시간을 함께 준다', () => {
    const at = (stage: string, progress: ServerJob['progress'] = null) =>
      trainingJobFromServer(job({ stage, progress }));
    const moving = at('transferring', { checked: 1200, total: 4800, estimatedSeconds: 90 });
    expect(moving.stage).toBe(0);
    expect(moving.preparation).toEqual({
      kind: 'transferring',
      checked: 1200,
      total: 4800,
      seconds: 90,
    });
    expect(moving.stageFraction).toBe(0.25);
    const checking = at('verifying', { checked: 128, total: 512 });
    expect(checking.preparation).toMatchObject({ kind: 'verifying', checked: 128, total: 512 });
    expect(checking.preparation?.seconds).toBeNull();
    const building = at('preparing');
    expect(building.stage).toBe(0);
    expect(building.preparation).toEqual({
      kind: 'preparing',
      checked: null,
      total: null,
      seconds: null,
    });
    expect(at('training').preparation).toBeUndefined();
  });

  it('원본 확인에 실패한 학습은 code와 사진을 넘긴다', () => {
    const failed = trainingJobFromServer(
      job({
        state: 'failed',
        stage: 'failed',
        error: '보존 원본이 없거나 해시가 다릅니다.',
        code: 'photo_integrity',
        photoIds: ['a', 'b'],
      }),
    );
    expect(failed.status).toBe('failed');
    expect(failed.failure).toEqual({ code: 'photo_integrity', photoIds: ['a', 'b'] });
    expect(failed.preparation).toBeUndefined();
  });
});

describe('학습 뒤 사진이 바뀐 결과', () => {
  it('stale이면 숫자가 만들 때의 사진 기준임을 먼저 말한다', () => {
    const r = resultsFromServer(
      {
        modelId: 'm',
        split: 'val',
        usedForSelection: false,
        correct: 3,
        total: 4,
        mistakes: [],
        confusion: null,
        stale: true,
      },
      (p) => p.thumbnailUrl,
    );
    expect(r.advice.startsWith('학습 뒤 사진이나 이름표가 바뀌었습니다.')).toBe(true);
    expect(r.advice).toContain('학습할 때 고정한 자료 기준');
    expect(r.advice).toContain('다음 학습부터 반영됩니다');
  });
});

describe('긴 학습의 진행', () => {
  it('두 번째 시작이 남은 동안 완료를 표시하지 않고 같은 작업으로 이어 간다', () => {
    const first = trainingJobFromServer(
      job({ stage: 'training', engineStage: 'scratch_first', epoch: 5, epochs: 5 }),
    );
    const next = trainingJobFromServer(
      job({ stage: 'training', engineStage: 'scratch_second', epoch: 5, epochs: 10 }),
    );
    expect(first.stageFraction).toBe(0.5);
    expect(next).toMatchObject({ stageFraction: 0.5, secondStart: true, round: 6 });
  });
  it('회차 안의 step/steps가 오면 막대가 회차 사이에서도 움직인다', () => {
    const at = (over: Partial<ServerJob>) =>
      trainingJobFromServer(job({ stage: 'training', epochs: 5, ...over })).stageFraction;
    expect(at({ epoch: 0, step: 0, steps: 10 })).toBe(0);
    expect(at({ epoch: 1, step: 5, steps: 10 })).toBeCloseTo(0.3);
    expect(at({ epoch: 1 })).toBeCloseTo(0.2); // step이 없으면 끝난 회차만
    expect(at({ epoch: 5, step: 3, steps: 10 })).toBe(1);
  });
});

describe('사진 쌍 복원 작업은 검사 프로젝트의 학습 상태가 아니다', () => {
  const restoring = project({
    latestJob: { id: 'job_enhance_' + 'a'.repeat(32), kind: 'training', state: 'running' },
  });
  it('검사 프로젝트에서는 복원 작업을 뺀다', () => {
    expect(withoutRestorationJob(restoring, 'goodbad').latestJob).toBeNull();
    expect(projectFromServer(restoring, 'goodbad').status).toBe('draft');
    expect(projectFromServer(restoring, 'goodbad').jobId).toBeUndefined();
  });
  it('사진 복원 프로젝트와 일반 학습 작업은 그대로 둔다', () => {
    expect(projectFromServer(restoring, 'enhancement').status).toBe('training');
    const normal = project({ latestJob: { id: 'job_1', kind: 'training', state: 'running' } });
    expect(projectFromServer(normal, 'goodbad').status).toBe('training');
  });
});
