import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import type { ReactElement } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { ApiError, usePhotoWrite, type ImportResult } from './api';
import { ApiProvider } from './api/context';
import { createFakeApi } from './api/fake';
import { createHttpApi } from './api/http';
import { creationRequests } from './api/useOnePress';
import { KIND_GONE } from './domain/boxKinds';
import {
  MaskRefusedLater,
  MaskStoredBefore,
  type MaskAttempt,
  type SavedMask,
} from './api/maskOutcome';
import { board, common, detection as M, onePress, segmentation, upload } from './messages';
import { saveState as S } from './messages.editor';
import { PhotoOutcomeNotice } from './screens/data/PhotoOutcomeNotice';
import { boxBeforeTrain, maskProblem, SaveLine } from './screens/data/SaveLine';
import { UploadPanel } from './screens/data/UploadPanel';
import type { SaveStatus } from './screens/data/useBoxEdits';
import type { Uploader, UploadState } from './screens/data/useUpload';

/**
 * 저장을 말하는 자리마다, 서버가 저장했다고 답한 때와 거절한 때와 답이 없는 때에 하는 말과 권하는 단추.
 * 답이 없는 칸은 저장하지 못했다고도, 저장되었다고도 하지 않는다.
 */
type Cell = { says: string; offers: string[] };
type Row = Record<'stored' | 'refused' | 'noAnswer', Cell | (() => Promise<Cell>)>;

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
function read(element: ReactElement, qc = client()): Cell {
  const html = renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <ApiProvider api={createFakeApi()}>{element}</ApiProvider>
    </QueryClientProvider>,
  );
  const plain = (s: string) =>
    s
      .replace(/<[^>]*>/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  const offers = [...html.matchAll(/<button[^>]*>(.*?)<\/button>/g)].map((m) => plain(m[1]!));
  return { says: plain(html.replace(/<button[^>]*>.*?<\/button>/g, '')), offers };
}

const REFUSED = '이 사진은 다른 요청이 열려 있어 바꿀 수 없습니다.';
const saved: SaveStatus = { kind: 'saved', at: new Date(0), revision: 1 };
const error = { kind: 'error' as const, photoId: 'a', file: 'a.png' };
const refused: SaveStatus = { ...error, code: 'label_request_open', message: REFUSED };
const noAnswer: SaveStatus = {
  ...error,
  code: 'unreachable',
  message: S.unknown,
  unconfirmed: true,
};
const line = (status: SaveStatus) =>
  read(
    <SaveLine
      status={status}
      currentId="a"
      pending={false}
      kindAction={null}
      onRetry={() => undefined}
    />,
  );
const beforeTrain = (status: SaveStatus, onlyEmpty: boolean): Cell => ({
  says: boxBeforeTrain(status, { pending: true, onlyEmpty }) ?? '',
  offers: [],
});
const mask = (e: Error | null, step = false): Cell => {
  const problem = e && maskProblem(e, step);
  return {
    says: problem?.text ?? '',
    offers:
      problem?.act === 'resend'
        ? [segmentation.retrySave]
        : problem?.act === 'reload'
          ? [segmentation.retryLoad]
          : [],
  };
};
const maskBeforeTrain = (e: Error | null, step = false): Cell => ({
  says: (e && maskProblem(e, step).beforeTrain) ?? '',
  offers: [],
});
const maskUnknown = new ApiError('mask_unknown', segmentation.unknown);
const stepUnknown = new ApiError('mask_unknown', segmentation.unknownStep);
const maskRefused = new ApiError('label_request_open', REFUSED);

const panel = (state: UploadState) =>
  read(<UploadPanel allowance={false} uploader={{ state, reading: false } as Uploader} />);
const finished = (result: Partial<ImportResult>, count?: 'unknown') =>
  panel({
    phase: 'finished',
    result: { added: 0, unlabeled: 0, ...result },
    ...(count ? { count } : {}),
  });
const failed = [{ file: new File([''], 'a.png'), name: 'a.png', reason: '연결 끊김' }];

/** 사진 작업의 끝과 그 뒤에 화면에 남는 안내 */
async function photoAct(action: 'move' | 'remove' | 'exclude' | 'restore' | 'purge', end?: Error) {
  const qc = client();
  let says = '';
  let write!: ReturnType<typeof usePhotoWrite>;
  const Ask = () => {
    write = usePhotoWrite('p', action);
    return null;
  };
  read(<Ask />, qc);
  await write(() => (end ? Promise.reject(end) : Promise.resolve())).catch(
    (e: Error) => (says = e.message),
  );
  const notice = read(<PhotoOutcomeNotice projectId="p" />, qc);
  return { says: notice.says || says, offers: notice.offers };
}
const lost = () => new ApiError('unreachable', '연결 끊김');

async function start(end?: Error) {
  vi.useFakeTimers();
  try {
    let says = '';
    void creationRequests()('검사가', '/start', {}, () =>
      end ? Promise.reject(end) : Promise.resolve(),
    ).catch((e: Error) => (says = e.message));
    await vi.advanceTimersByTimeAsync(10_000);
    return { says, offers: [] };
  } finally {
    vi.useRealTimers();
  }
}

/** 작업의 중지. 화면은 오류의 문장을 그대로 보이고, 중지 단추는 그대로 남는다. */
const stop = (answer: () => Promise<Response>) => async () => {
  let says = '';
  await createHttpApi({ fetch: answer as typeof fetch })
    .cancelTrainingJob('p~j')
    .catch((e: Error) => (says = e.message));
  return { says, offers: [] };
};
const json = (body: object, status: number) =>
  Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  );

const READ_LIST = [board.readList];
const acts = Object.fromEntries(
  (['move', 'remove', 'exclude', 'restore', 'purge'] as const).map((action) => [
    `사진 작업: ${action}`,
    {
      row: {
        stored: () => photoAct(action),
        refused: () => photoAct(action, new ApiError('photo_not_found', REFUSED)),
        noAnswer: () => photoAct(action, lost()),
      },
      want: {
        stored: ['', []],
        refused: [REFUSED, []],
        noAnswer: [board.outcomeUnknown[action], READ_LIST],
      },
    },
  ]),
);

const TABLE: Record<
  string,
  { row: Row; want: Record<keyof Row, readonly [string, readonly string[]]> }
> = {
  '박스 저장 줄': {
    row: { stored: line(saved), refused: line(refused), noAnswer: line(noAnswer) },
    want: {
      stored: [line(saved).says, []],
      refused: [`a.png: ${REFUSED}`, [S.retry]],
      noAnswer: [`a.png: ${S.unknown}`, [S.retry]],
    },
  },
  '학습 앞의 줄: 박스': {
    row: {
      stored: beforeTrain(saved, false),
      refused: beforeTrain(refused, false),
      noAnswer: beforeTrain(noAnswer, false),
    },
    want: {
      stored: ['', []],
      refused: [S.retryBeforeTrain, []],
      noAnswer: [S.unknownBeforeTrain, []],
    },
  },
  '학습 앞의 줄: 불량 없음': {
    row: {
      stored: beforeTrain(saved, true),
      refused: beforeTrain(refused, true),
      noAnswer: beforeTrain(noAnswer, true),
    },
    want: {
      stored: ['', []],
      refused: [S.retryEmptyBeforeTrain, []],
      noAnswer: [S.unknownBeforeTrain, []],
    },
  },
  '마스크 저장 줄': {
    row: { stored: mask(null), refused: mask(maskRefused), noAnswer: mask(maskUnknown) },
    want: {
      stored: ['', []],
      refused: [`${segmentation.saveFailed} ${REFUSED}`, []],
      noAnswer: [segmentation.unknown, [segmentation.retrySave]],
    },
  },
  '마스크 되돌리기와 다시 실행': {
    row: {
      stored: mask(null, true),
      refused: mask(maskRefused, true),
      noAnswer: mask(stepUnknown, true),
    },
    want: {
      stored: ['', []],
      refused: [`${segmentation.saveFailed} ${REFUSED}`, []],
      noAnswer: [segmentation.unknownStep, [segmentation.retryLoad]],
    },
  },
  '학습 앞의 줄: 마스크': {
    row: {
      stored: maskBeforeTrain(null),
      refused: maskBeforeTrain(maskRefused),
      noAnswer: maskBeforeTrain(maskUnknown),
    },
    want: { stored: ['', []], refused: ['', []], noAnswer: [segmentation.unknownNext, []] },
  },
  '학습 앞의 줄: 마스크 되돌리기': {
    row: {
      stored: maskBeforeTrain(null, true),
      refused: maskBeforeTrain(maskRefused, true),
      noAnswer: maskBeforeTrain(stepUnknown, true),
    },
    want: { stored: ['', []], refused: ['', []], noAnswer: [segmentation.unknownStepNext, []] },
  },
  '올리기 칸': {
    row: {
      stored: finished({ added: 1 }),
      refused: finished({ failed }),
      noAnswer: finished({ failed, interrupted: true, retryOriginal: true }),
    },
    want: {
      stored: ['', []],
      refused: [
        `${upload.partialSummary(0, 1)} ${upload.failedList} a.png — 연결 끊김`,
        [upload.retryFailed(1), upload.dismiss],
      ],
      noAnswer: [
        `${upload.interruptedUnknown} ${upload.unchecked(1)} ${upload.noReceivedFiles} ${upload.checkFiles} a.png — 연결 끊김`,
        [upload.checkAndRetry, upload.dismiss],
      ],
    },
  },
  '올리기 취소': {
    row: {
      stored: finished({ added: 1, cancelled: true }),
      refused: finished({ cancelled: true }),
      noAnswer: finished({ cancelled: true }, 'unknown'),
    },
    want: {
      stored: [`${upload.cancelledTitle} ${upload.cancelledBody(1)}`, [upload.dismiss]],
      refused: [`${upload.cancelledTitle} ${upload.cancelledBody(0)}`, [upload.dismiss]],
      noAnswer: [
        `${upload.cancelledTitle} ${upload.cancelUnknown}`,
        [board.readList, upload.dismiss],
      ],
    },
  },
  ...acts,
  시작: {
    row: {
      stored: () => start(),
      refused: () => start(new ApiError('training_running', REFUSED)),
      noAnswer: () => start(lost()),
    },
    want: {
      stored: ['', []],
      refused: [REFUSED, []],
      noAnswer: [onePress.unknown('검사가'), []],
    },
  },
  '작업 중지': {
    row: {
      stored: stop(() => json({ id: 'j', state: 'stopping', progress: 0 }, 200)),
      refused: stop(() => json({ code: 'not_allowed_here', message: REFUSED }, 409)),
      noAnswer: stop(() => Promise.reject(new TypeError('network'))),
    },
    want: {
      stored: ['', []],
      refused: [REFUSED, []],
      noAnswer: [common.serverUnreachable, []],
    },
  },
};

const denies =
  /못한 (박스|사진|변경)(이|은) (있|사라)|(저장|이동|삭제|제외|시작|업로드)하지 못했습니다|완료하지 못했습니다|없습니다\.$|0장|실패/;
const affirms = /저장됨|저장했습니다|(저장|이동|삭제|제외)되었습니다|남아 있습니다/;

for (const [place, { row, want }] of Object.entries(TABLE))
  it.each(['stored', 'refused', 'noAnswer'] as const)(`${place}: %s`, async (outcome) => {
    const cell = row[outcome];
    const { says, offers } = typeof cell === 'function' ? await cell() : cell;
    expect([says, offers]).toEqual(want[outcome]);
    if (outcome !== 'noAnswer') return;
    // 중지는 저장한 것을 말하지 않는다. 답이 없으면 서버에 연결하지 못했다고만 한다.
    if (place !== '작업 중지') expect(says).toMatch(/확인하지 못했습니다/);
    // '저장이 확인된 파일이 없습니다'는 확인하지 못했다는 말이다.
    const rest = says.replace(upload.noReceivedFiles, '');
    expect(rest).not.toMatch(denies);
    expect(rest).not.toMatch(affirms);
  });

/** 앞의 저장은 답을 잃었고 다시 읽지 못했으며, 나중에 보낸 저장만 거절되었다. */
describe('나중에 보낸 것만 거절되면 앞의 것은 모른다고 하고, 다시 읽는 단추를 보인다', () => {
  const later: SaveStatus = {
    ...error,
    code: 'label_request_open',
    message: S.refusedUnknown(REFUSED),
    unconfirmed: true,
    refusal: REFUSED,
  };
  const maskLater = new MaskRefusedLater(maskRefused);
  const uploadLater = { failed, interrupted: true, retryOriginal: true, refused: REFUSED };
  it.each([
    ['박스 저장 줄', line(later), [M.retryLoad]],
    ['학습 앞의 줄: 박스', beforeTrain(later, false), []],
    ['학습 앞의 줄: 불량 없음', beforeTrain(later, true), []],
    ['마스크 저장 줄', mask(maskLater), [segmentation.retryLoad]],
    ['학습 앞의 줄: 마스크', maskBeforeTrain(maskLater), []],
    ['올리기 칸', finished(uploadLater), [board.readList, upload.checkAndRetry, upload.dismiss]],
  ] as const)('%s', (place, { says, offers }, want) => {
    expect(offers).toEqual(want);
    expect(says).toMatch(/확인하지 못했습니다/);
    expect(says).not.toMatch(affirms);
    expect(says.replace(upload.noReceivedFiles, '')).not.toMatch(denies);
    if (!place.startsWith('학습')) expect(says).toContain(REFUSED);
  });
  it('앞의 마스크가 저장된 것을 알면 저장되었다고 하고, 나중 것만 저장하지 못했다고 한다', () => {
    const { text, act } = maskProblem(
      new MaskStoredBefore({} as MaskAttempt, {} as SavedMask, maskRefused),
      false,
    );
    expect([text, act]).toEqual([segmentation.storedThenRefused(REFUSED), null]);
  });
});

it('일부가 저장된 것을 알면 그 수는 안다고 말하고 나머지만 모른다고 한다', () => {
  expect(finished({ added: 3, cancelled: true }, 'unknown').says).toBe(
    `${upload.cancelledTitle} ${upload.cancelPartly(3)}`,
  );
});

it('종류가 없어 보내지 않은 박스는 답이 없는 저장이 아니다', () => {
  const gone: SaveStatus = { ...error, code: KIND_GONE, message: '종류 없음' };
  expect(boxBeforeTrain(gone, { pending: true, onlyEmpty: false })).not.toBe(S.unknownBeforeTrain);
});

it('변경이 저장된 뒤 목록만 읽지 못했으면 저장되었다고 말한다', async () => {
  const { says, offers } = await photoAct(
    'move',
    new ApiError('photo_list_unread', board.listUnread),
  );
  expect([says, offers]).toEqual([board.listUnread, READ_LIST]);
});

it.each(['slow', 'incomparable'] as const)(
  'SV29 접수 내역이 비어 있으면 새 선택의 %s 상태에서 중복을 경고하지 않는다',
  (state) => {
    const choice = {
      old: '양품으로',
      destination: '불량으로',
      reason: state === 'slow' ? upload.comparingStill : upload.cannotCompare,
      [state]: true,
      checking: false,
      remaining: 2,
      photos: 2,
      saved: [],
      uncertain: false,
    };
    const panel = read(
      <UploadPanel allowance={false} uploader={{ choice } as unknown as Uploader} />,
    );
    expect(panel.says).not.toContain('중복될 수 있습니다');
    expect(panel.offers[0]).toContain('이어서 보내기');
  },
);
