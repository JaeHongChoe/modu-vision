import type { ReactNode } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, test, vi } from 'vitest';
import { ApiError, ApiProvider, readingKeys, type Api, type Project } from './api';
import type { ModelComparison } from './api/training';
import { pairProblems, sceneCount, sceneFromName } from './domain/enhancement';
import { emptyDraft, writeUnsent } from './domain/reading';
import { buildZip, contractOf, readPackage } from './domain/zip';
import { reading } from './messages.reading';
import { ReaderTools } from './screens/reading/ReaderTools';
import { ReadingResult } from './screens/reading/ReadingResult';
import { ReadingTrain } from './screens/reading/ReadingTrain';
import { Ready } from './screens/result/PackageScreen';
import { ComparisonView } from './screens/train/ComparisonView';

test('B1 재검이 남거나 재검하지 않은 사진이 있으면 0%나 100%라고 쓰지 않는다', () => {
  const photos = Array.from({ length: 201 }, (_, i) => ({
    id: String(i),
    name: String(i),
    defective: i === 0,
    truth: [i === 0 ? '불량' : '양품'],
    width: 64,
    height: 64,
  }));
  const models = [1, 200].map((review) => ({
    modelId: 'job_' + review,
    total: photos.length,
    photoIdsHash: 'same',
    defects: 1,
    missed: 0,
    falseRejects: 200 - review,
    review,
    wrong: null,
    sizeBytes: 1024,
    msPerPhoto: null,
    photos: photos.map((p, i) => ({
      photoId: p.id,
      modelVerdict: i > 0 && i <= review ? 'REVIEW' : 'NG',
      score: i > 0 && i <= review ? 0.4 : 0.9,
      verdict: i > 0 && i <= review ? 'REVIEW' : 'NG',
      missed: false,
    })),
  }));
  const comparison = {
    split: 'test',
    splitDigest: 'split',
    usedForSelection: false,
    usedForPassPolicy: false,
    total: photos.length,
    photoIdsHash: 'same',
    rankingAllowed: true,
    photos,
    models,
  } as ModelComparison;
  const text = renderToStaticMarkup(
    <StaticRouter location="/p/p/operate/model">
      <ComparisonView
        project={{ id: 'p', task: 'location' } as Project}
        comparison={comparison}
        items={[]}
        catalogue={undefined}
        activeModelId={null}
        onDesignate={() => {}}
        onReady={() => {}}
        onClose={() => {}}
      />
    </StaticRouter>,
  ).replace(/<[^>]+>/g, '');
  expect(text).toContain('전체의 1% 미만');
  expect(text).toContain('전체의 99% 초과');
});

test('B2 복원 학습 장면 수는 서버가 같은 장면으로 묶는 이름을 한 번만 센다', () => {
  // split_pairs는 strip().casefold()로 장면을 나눈다.
  const pairs = ['ß', 'SS', '가', '나', '다', '라'].map((scene, i) => ({
    scene,
    highPhotoId: String(i),
    lowPhotoId: null,
  }));
  const count = sceneCount(pairs);
  expect(count).toBe(5);
  expect(pairProblems('synthetic', pairs)).not.toEqual([]);
  expect(
    sceneCount(
      ['ß', 'ẞ', 'SS', 'ς', 'Σ', 'σ', 'ı', 'I', 'ﬃ', 'FFI'].map((scene) => ({
        scene,
        highPhotoId: scene,
        lowPhotoId: null,
      })),
    ),
  ).toBe(5);
});

test('B3 판독 기준 바로 아래의 점수를 초과로 읽히게 하지 않는다', () => {
  // 보정 중 규칙을 통과한 오독의 점수가 0.9804이면 그 값 자체가 경계이다.
  const text = readerSummary();
  expect(text).toContain('점수 0.9804 초과면 자동 판정');
});

const project = {
  id: 'p',
  name: '확인',
  task: 'reading',
  reached: ['start', 'data', 'train'],
} as Project;

function page(client: QueryClient, screen: ReactNode) {
  return renderToStaticMarkup(
    <StaticRouter location="/p/p/train">
      <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
        <QueryClientProvider client={client}>{screen}</QueryClientProvider>
      </ApiProvider>
    </StaticRouter>,
  );
}

test('B5 패키지 화면에서 재검할 점수를 합격 후보라고 쓰지 않는다', () => {
  const threshold = 0.60009983;
  const html = page(
    new QueryClient(),
    <Ready
      project={{ id: 'p', task: 'location' } as Project}
      pkg={{
        modelId: 'm1',
        filename: 'model.zip',
        size: 1024,
        files: [{ name: 'metadata.json', size: 300 }],
        licence: '',
        blob: new Blob(),
        contract: contractOf({ classes: ['불량'], policy: { suspendOK: true, threshold } }),
      }}
      onRebuild={() => {}}
      rebuilding={false}
      support={false}
    />,
  );
  // 40.00999%는 실제 하한 40.009983% 이상이므로 재검이다.
  expect(html).toContain('정확한 기준값은 metadata.json에 있습니다.');
  expect(html).toContain('40.0099% 이상인 곳이 없으면 합격 후보입니다. 그 사이는 재검합니다.');
});

test('B6 문자 읽기 묶음은 위치가 모두 맞아도 사진을 재검으로 보낸다', async () => {
  // ocr_family.package는 metadata.json 없이 recipe.json과 독립 판독기를 내보낸다.
  const bytes = buildZip([
    {
      name: 'recipe.json',
      data: new TextEncoder().encode(
        JSON.stringify({
          suspendOK: true,
          automatic: false,
          size: [64, 64],
          regions: [{ box: [0, 0, 64, 64], rule: { expected: 'A' }, threshold: 0.5 }],
        }),
      ),
    },
    { name: 'predict.py', data: new TextEncoder().encode('# reader') },
  ]);
  const pkg = await readPackage('job_ocr_123456', new Blob([new Uint8Array(bytes)]));
  const html = page(
    new QueryClient(),
    <Ready project={project} pkg={pkg} onRebuild={() => {}} rebuilding={false} support={false} />,
  );
  expect(pkg.contract.suspendOK).toBe(true);
  expect(html).toContain('보류 중 (합격이 될 사진은 재검으로 판정)');
  expect(html).not.toContain('metadata.json');
  expect(html).toContain('모든 위치가 맞아도 사진은 재검(REVIEW)으로 보냅니다.');
});

function readerSummary() {
  const client = new QueryClient();
  const id = 'job_ocr_123456';
  client.setQueryData(readingKeys.readers(project.id), { items: [{ id }], activeModelId: id });
  client.setQueryData(readingKeys.photos(project.id), []);
  client.setQueryData(readingKeys.reader(project.id, id), {
    modelId: id,
    detector: 'mobile',
    recognizer: 'mobile',
    size: [64, 64],
    automatic: false,
    enhanced: false,
    parent: 'job_ocr_123457',
    regions: [{ box: [0, 0, 64, 64], rule: {}, threshold: 0.9804 }],
    metrics: {
      testCrops: 10,
      after: { all: { crops: 10, exact: 9, characterAccuracy: 0.98, wholeStringAccuracy: 0.9 } },
    },
  });
  return page(client, <ReadingResult project={project} requestedId={id} />);
}

test('B7 리더 추가 학습의 최종 시험 성적을 검증 성적으로 바꾸지 않는다', () => {
  const text = readerSummary();
  expect(text).toContain('시험 영역 10개 중 9개');
});

// 재시도가 끝난 뒤 조회 오류가 남은 화면을 그린다.
async function rejected(key: readonly string[]) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, retryOnMount: false } },
  });
  await client.prefetchQuery({
    queryKey: key,
    queryFn: () => Promise.reject(new ApiError('unavailable', '자료를 읽지 못했습니다.')),
  });
  return client;
}

test('C1 사진 목록 읽기가 실패했을 때 초안이 없다고 단정하지 않는다', async () => {
  const client = await rejected(readingKeys.photos(project.id));
  client.setQueryData(readingKeys.readers(project.id), { items: [], activeModelId: null });
  // 이 창이 보내지 않은 초안이 있다
  const saved = new Map<string, string>();
  const storage = {
    getItem: (key: string) => saved.get(key) ?? null,
    setItem: (key: string, value: string) => saved.set(key, value),
    removeItem: (key: string) => saved.delete(key),
  };
  const draft = {
    ...emptyDraft(),
    referencePhotoId: 'ref',
    regions: [{ id: 'r', box: [0, 0, 50, 50] as [number, number, number, number], rule: {} }],
  };
  writeUnsent(project.id, { draft, base: null }, storage);
  vi.stubGlobal('sessionStorage', storage);
  try {
    const html = page(client, <ReadingTrain project={project} />);
    expect(html).not.toContain(reading.train.noDraft);
    expect(html).toContain(reading.data.loadFailed);
    expect(html).toContain('다시 시도');
  } finally {
    vi.unstubAllGlobals();
  }
});

test('C2 리더 상세 조회 실패를 고정 영역으로 표시하지 않는다', async () => {
  const id = 'job_ocr_123456';
  const client = await rejected(readingKeys.reader(project.id, id));
  client.setQueryData(readingKeys.readers(project.id), { items: [{ id }], activeModelId: id });
  const html = page(client, <ReaderTools project={project} />);
  expect(html).toContain('읽기 방식을 확인하지 못했습니다.');
});

test('C3 파일 이름에서 따온 129자 장면으로 복원 학습 접수를 허용하지 않는다', () => {
  const pairs = ['1', '2', '3', '4', '5', 'a'.repeat(129)].map((name, i) => ({
    scene: sceneFromName(name + '.png'),
    highPhotoId: String(i),
    lowPhotoId: null,
  }));
  const accepted = !pairProblems('synthetic', pairs).length;
  expect(accepted && pairs.some((p) => p.scene.length > 128)).toBe(false);
});

test('D15 늦은 저장 응답은 추가 입력을 새 수정 번호에 남긴다', async () => {
  const { afterTranscriptSave } = await import('./api/readingHooks');
  const sent = { texts: ['가'], revision: 3 };
  expect(afterTranscriptSave({ ...sent, texts: ['나'] }, sent, 4)).toEqual({
    texts: ['나'],
    revision: 4,
  });
  expect(afterTranscriptSave(sent, sent, 4)).toBeNull();
});
