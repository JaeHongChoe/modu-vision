import { describe, expect, it } from 'vitest';
import {
  composeJobId,
  confusionFacts,
  datasetFromServer,
  judgmentFromServer,
  labelId,
  labelNameOf,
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
    expect(labelNameOf(labelId('양품'))).toBe('양품');
  });
});

describe('프로젝트', () => {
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
    const p = projectFromServer(
      project({ resume: 'results', latestJob: { id: 'j', kind: 'training', state: 'done' } }),
      'goodbad',
    );
    expect(p.reached).toEqual(['start', 'data', 'train', 'result']);
    expect(p.jobId).toBe('p1~j');
    expect(projectFromServer(project(), 'kinds').reached).toEqual(['start', 'data']);
  });
  it('양품/불량인지 종류 분류인지는 서버가 돌려주는 variant에서 읽는다', () => {
    expect(taskKindOf('goodbad')).toBe('goodbad');
    expect(taskKindOf('kinds')).toBe('kinds');
    expect(taskKindOf(null)).toBe('kinds');
  });
  it('시작 화면 줄: 어느 화면으로 이어갈지와 문구', () => {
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
    expect(waiting.waitReason).toBe('insufficient_gpu_memory');
    expect(waiting.deviceNote).toContain('남은 메모리가 이 학습에 모자라');
    expect(
      trainingJobFromServer(job({ state: 'queued', waitReason: 'new_code' })).deviceNote,
    ).toContain('대기 중');
    expect(t.deviceNote).toContain('cpu');
    expect(t.elapsedSeconds).toBeNull();
    expect(t.minutesLeft).toBeNull();
  });
  it('차례를 기다리면 장치 준비 단계에서 이유를 말한다', () => {
    const t = trainingJobFromServer(job({ state: 'queued', stage: 'waiting', epoch: null }));
    expect(t.stage).toBe(1);
    expect(t.deviceNote).toContain('대기 중');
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
    expect(trainingJobFromServer(job({ state: 'done', epoch: 4 }))).toMatchObject({
      status: 'done',
      stage: 4,
      stageFraction: 1,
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
    expect(r.advice).toContain('모델 선택에도 사용되었습니다');
    expect(r.advice).toContain('시험 성적이 아닙니다');
    expect(r.metrics.find((m) => m.term === '모델 선택에 사용')?.value).toBe('예');
    expect(r.advice).toContain('4장뿐');
  });
  it('따로 떼어 둔 시험용 사진이면 점수를 보여 준다', () => {
    const r = resultsFromServer(
      evaluation({ split: 'test', usedForSelection: false, correct: 19, total: 20, mistakes: [] }),
      none,
    );
    expect(r.score).toBe(95);
    expect(r.headline.before).toBe('시험 사진 20장 중 19장 정답');
    expect(r.advice).toContain('시험 사진으로 확인한 결과');
    expect(r.advice).not.toContain('뿐이어서');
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
      { tone: 'bad', text: "'불량' 사진 2장 중 1장 정답. 1장은 '양품'(으)로 오판정" },
    ]);
  });
  it('혼동 행렬이 없으면 맞힌 수 한 줄과 안내만 있다', () => {
    const r = resultsFromServer(evaluation({ confusion: null }), none);
    expect(r.facts).toEqual([{ tone: 'bad', text: '검증 사진 4장 중 2장 정답' }]);
    expect(r.confusion).toBeUndefined();
    expect(r.metricsNote).toBeTruthy();
  });
  it('틀린 사진의 이유는 서버 문장 그대로, 표시·이름표 의심은 없다', () => {
    const w = resultsFromServer(evaluation(), none).wrong[0];
    expect(w?.reason).toBe('정답 불량, 모델 판정 양품 (확신도 55%). 검증 사진입니다.');
    expect(w?.marks).toEqual([]);
    expect(w?.suspectLabel).toBeUndefined();
    expect(w?.confidence).toBe(55);
    expect(w?.truth).toEqual({ label: '불량' });
    expect(w?.actions).toEqual([{ action: 'relabel', label: "이름표를 '양품'(으)로 변경" }]);
  });
  it('사진이 옮겨져 사라졌으면 처리 버튼 없이 이름만 남는다', () => {
    const w = resultsFromServer(evaluation({ mistakes: [mistake({ photo: null })] }), none)
      .wrong[0];
    expect(w?.id).toBe('name:x.png');
    expect(w?.actions).toEqual([]);
    expect(w?.photo.file).toBe('x.png');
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
    expect(at('waiting', { state: 'queued' }).stage).toBe(1);
    expect(at('training').stage).toBe(2);
    expect(at('finishing').stage).toBe(3);
    expect(at('done', { state: 'done' }).stage).toBe(4);
    expect(at('training').elapsedSeconds).toBe(12.5);
    expect(at('training').minutesLeft).toBeNull();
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
