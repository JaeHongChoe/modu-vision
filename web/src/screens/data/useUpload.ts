import { isUnknownOutcome } from '../../api/unknownOutcome';
import { usePageToast } from '../../components/Toast';
import { board as B, upload as M } from '../../messages';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient, type QueryKey } from '@tanstack/react-query';
import { ApiError, keys, useApi, type ImportProgress, type ImportResult } from '../../api';
import { noteSent } from '../../domain/fileContent';
import { newIdempotencyKey } from '../../domain/idempotency';
import { REREAD_LIMIT_MS, within } from '../../domain/within';
import {
  allPaired,
  changeOfDrop,
  knownPairs,
  pairFiles,
  photoCount,
  sameDrop,
  sameTarget,
  type Drop,
} from './uploadTarget';
export { sameDrop } from './uploadTarget';

type Choice = Omit<ReturnType<typeof changeOfDrop>, 'reason'> & {
  reason: string;
  remaining: number;
  checking: boolean;
  uncertain: boolean;
  incomparable: boolean;
  slow: boolean;
};

export type UploadState =
  | { phase: 'idle' }
  | { phase: 'running'; progress: ImportProgress; labelId?: string }
  | {
      phase: 'finished';
      result: ImportResult;
      labelId?: string;
      /** 취소는 끝났고, 그 전에 서버에 들어간 사진 수를 묻는 중이거나 끝내 듣지 못했다 */
      count?: 'checking' | 'unknown';
    }
  | { phase: 'error'; error: Error };

const cancelled = (
  count: 'checking' | 'unknown',
  added: number,
  labelId?: string,
): UploadState => ({
  phase: 'finished',
  result: { added, unlabeled: 0, cancelled: true },
  count,
  ...(labelId ? { labelId } : {}),
});

/** 같은 접수에 딸린 경로와 전송 파일. 재시도 전의 조회가 먼저 답해도 서로 떼지 않는다. */
type Receipt = { paths: string[]; files?: File[] };
type Inquiry = () => Promise<Receipt | null>;

/**
 * 프로젝트에 마지막으로 보낸 묶음. 저장되었는지 모르는 동안에는 안내를 닫거나 화면을 떠나도 남아, 다음에 고른 파일을 이것과
 * 비교한다. 이 창을 새로 고치면 사라진다.
 */
type Bundle = {
  projectId: string;
  original?: Drop;
  last?: { drop: Drop; key: string };
  receipts: Map<string, Receipt | Inquiry>;
  previousAdded: number;
  /** 마지막으로 시작한 올리기의 끝 */
  ended: Promise<void>;
  /** 끝난 올리기의 결과 */
  result?: ImportResult;
  /** 보낸 것 가운데 저장되었는지 모르는 것이 있다 */
  unsettled: boolean;
  /** 이 묶음을 마지막으로 보낸 올리기. 그 앞의 올리기의 늦은 끝은 적지 않는다. */
  run?: AbortController;
};
const bundles = new WeakMap<object, Map<string, Bundle>>();
function bundleOf(api: object, projectId: string): Bundle {
  const kept = bundles.get(api) ?? new Map<string, Bundle>();
  bundles.set(api, kept);
  const bundle = kept.get(projectId) ?? {
    projectId,
    receipts: new Map(),
    previousAdded: 0,
    ended: Promise.resolve(),
    unsettled: false,
  };
  kept.set(projectId, bundle);
  return bundle;
}
/**
 * 무엇을 어느 번호로 보낼지 정하는 한 곳. 보낸 것 가운데 답을 듣지 못한 것이 있으면 그 전송을 처음 그대로 같은 번호로
 * 보낸다. 서버가 같은 번호의 사진을 두 번 넣지 않는다. 새 번호는 답을 모두 알 때, 또는 중복될 수 있다는 안내를 본 사람이
 * 새로 보내기를 고른 때(chosen)에만 쓴다.
 */
function nextSend(bundle: Bundle, fresh?: Drop, chosen = false): Bundle['last'] {
  if (bundle.last && ((bundle.unsettled && !chosen) || !fresh)) return bundle.last;
  return fresh && { drop: fresh, key: newIdempotencyKey() };
}
/** 접수 내역에서 저장이 확인된 파일 */
const receiptsOf = (bundle: Bundle) =>
  [...bundle.receipts.values()].filter((r): r is Receipt => typeof r !== 'function');
const confirmedIn = (bundle: Bundle) => receiptsOf(bundle).flatMap((r) => r.paths);

/**
 * 사진 올리기 한 번(드롭 한 번)의 상태: 진행, 취소, 끝난 뒤 요약, 실패한 파일 다시 보내기.
 * 화면을 떠나면 진행 중인 업로드를 취소한다.
 */
export function useUpload(
  projectId: string,
  options: {
    /** 양품/불량 프로젝트의 지금 이름표 이름 (하위 폴더 없는 폴더를 이름표 없이 가져오는 판단). 그 밖에는 null */
    loneFolderLabels?: () => string[] | null;
    labelName?: (id: string) => string;
    folderMode?: Drop['folderMode'];
    photosOnly?: boolean;
    expectedNormalLabel?: string;
    /** 올린 사진이 보이는 목록 (없으면 사진 화면의 목록) */
    list?: QueryKey;
  } = {},
) {
  const api = useApi();
  const toast = usePageToast();
  const held = useRef<Bundle>();
  if (held.current?.projectId !== projectId) held.current = bundleOf(api, projectId);
  const bundle = held.current!;
  const [reading, setReading] = useState(false);
  const [choice, setChoice] = useState<Choice>();
  /** 접수 내역을 묻고 있는 비교. 그 사이에 다른 것을 시작했거나 닫았으면 늦은 답을 쓰지 않는다. */
  const asking = useRef<Choice>();
  const opts = useRef(options);
  opts.current = options;
  const qc = useQueryClient();
  const [state, setState] = useState<UploadState>({ phase: 'idle' });
  const abort = useRef<AbortController | null>(null);
  /** 화면이 마지막으로 보인 올리기. 취소한 올리기의 늦은 답이 그 뒤에 시작한 것을 덮지 않게 한다. */
  const shown = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      asking.current = undefined;
      if (!abort.current) return;
      abort.current.abort();
      // 화면을 떠나 취소한 묶음도 어디까지 들어갔는지 아직 모른다.
      if (held.current) held.current.unsettled = true;
    },
    [],
  );

  const run = useCallback(
    (send: Bundle['last']) => {
      if (abort.current || !send) return;
      const { drop, key } = send;
      asking.current = undefined;
      setChoice(undefined);
      const { labelId } = drop;
      const ctrl = new AbortController();
      abort.current = shown.current = ctrl;
      const before = bundle.result;
      const uncertainBefore = bundle.unsettled;
      bundle.last = { drop, key };
      bundle.run = ctrl;
      bundle.result = undefined;
      /** 이 올리기의 끝을 묶음에 적는다. 그 뒤에 다른 것을 시작했으면 적지 않는다. */
      const settle = (result: ImportResult | undefined, unsettled: boolean) => {
        if (bundle.run !== ctrl) return;
        bundle.result = result;
        bundle.unsettled = unsettled;
      };
      setState({
        phase: 'running',
        // 전체 수는 어댑터가 사진 파일만 세어 알려 준다 (숨김·사진 아닌 파일 제외)
        progress: { done: 0, total: 0 },
        ...(labelId ? { labelId } : {}),
      });
      // 이 전송에서 읽은 파일을 같은 전송의 접수 내역과 함께 넘긴다.
      const stored = new Map<number, File[]>();
      bundle.ended = api
        .importPhotos(projectId, {
          idempotencyKey: key,
          ...drop,
          onStoredFiles: (batch, files) => {
            stored.set(batch, files);
          },
          onReceipt: (batch, value) => {
            if (bundle.run !== ctrl) return;
            const id = key + '.' + batch;
            const entry = (paths: string[]): Receipt => ({ paths, files: stored.get(batch) });
            const prior = bundle.receipts.get(id);
            if (typeof value !== 'function') {
              bundle.receipts.set(id, entry(value));
              return;
            }
            if (prior && typeof prior !== 'function' && prior.paths.length) return;
            bundle.receipts.set(id, async () => {
              if (typeof prior === 'function') {
                const first = await prior().catch(() => null);
                if (first?.paths.length) return first;
              }
              const paths = await value();
              return paths && entry(paths);
            });
          },
          onSending: noteSent,
          signal: ctrl.signal,
          onProgress: (progress) => {
            if (abort.current === ctrl)
              setState((s) => (s.phase === 'running' ? { ...s, progress } : s));
          },
        })
        .then(
          (result) => {
            settle(
              result,
              Boolean(result.uncounted || (result.failed?.length && result.retryOriginal)),
            );
            if (shown.current === ctrl)
              setState({
                phase: 'finished',
                result,
                ...(result.uncounted ? { count: 'unknown' as const } : {}),
                ...(labelId ? { labelId } : {}),
              });
          },
          (error: unknown) => {
            const { aborted } = ctrl.signal;
            // 거절된 뒤에 앞의 전송을 모두 읽어 저장되지 않은 것을 알았으면, 모르는 것이 아니다.
            const heard = [...bundle.receipts.values()];
            const read =
              !isUnknownOutcome(error) &&
              heard.length > 0 &&
              heard.every((r) => typeof r !== 'function');
            const uncertain = uncertainBefore && !read;
            settle(before, uncertain || aborted);
            if (shown.current !== ctrl) return;
            if (aborted) return setState(cancelled('unknown', confirmedIn(bundle).length, labelId));
            // 이어서 보낸 것이 거절되거나 답이 없다. 앞의 것이 저장되었는지 모르는 것은 그대로이므로 그 안내로 돌아가고,
            // 거절되었으면 이어서 보낸 것이 거절되었다고 따로 말한다.
            if (uncertain) {
              const refused =
                !isUnknownOutcome(error) && error instanceof Error
                  ? { refused: error.message }
                  : {};
              const back: UploadState = before?.failed?.length
                ? { phase: 'finished', result: before, ...(labelId ? { labelId } : {}) }
                : cancelled('unknown', confirmedIn(bundle).length, labelId);
              if (back.phase === 'finished')
                setState({ ...back, result: { ...back.result, refused: undefined, ...refused } });
              return;
            }
            setState({
              phase: 'error',
              error: error instanceof Error ? error : new ApiError('unknown', String(error)),
            });
          },
        )
        .finally(() => {
          if (abort.current === ctrl) abort.current = null;
          void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
          // 일부만 접수되어도 사진이 있는 이름표와 서버의 양품 구분이 달라질 수 있다.
          void qc.invalidateQueries({ queryKey: keys.project(projectId) });
          void qc.invalidateQueries({ queryKey: ['plan', projectId] });
          void qc.invalidateQueries({ queryKey: keys.projects });
          void qc.invalidateQueries({ queryKey: ['allowances'] });
        });
    },
    [api, bundle, projectId, qc],
  );

  /** 같은 드롭을 같은 키로 다시 보낸다 (이미 들어간 묶음은 서버가 다시 넣지 않는다). */
  const retry = useCallback(() => {
    run(nextSend(bundle));
  }, [bundle, run]);
  /** 실패한 파일에는 처음 정한 경로가 붙어 있다. 새 폴더로 판단하지 않는다. */
  const retryFailed = useCallback(() => {
    if (state.phase !== 'finished' || !state.result.failed?.length || !bundle.last) return;
    if (state.result.retryOriginal) return retry();
    const send = nextSend(bundle, {
      ...bundle.last.drop,
      files: state.result.failed.map((f) => f.file),
      loneFolderLabels: undefined,
      unlabeledPaths: undefined,
    });
    if (send !== bundle.last) bundle.previousAdded += state.result.added ?? 0;
    run(send);
  }, [bundle, run, state, retry]);
  const begin = useCallback(
    (drop: Drop, chosen = false) => {
      const send = nextSend(bundle, drop, chosen);
      if (send?.drop !== drop) return run(send);
      bundle.original = drop;
      bundle.receipts.clear();
      bundle.previousAdded = 0;
      bundle.unsettled = false;
      bundle.result = undefined;
      run(send);
    },
    [bundle, run],
  );
  const resume = useCallback(() => {
    // 취소했거나 안내를 닫은 묶음은 화면에 실패한 파일이 없다. 같은 번호로 처음부터 이어서 보낸다.
    if (state.phase === 'finished' && state.result.failed?.length) retryFailed();
    else retry();
  }, [state, retry, retryFailed]);
  const compare = useCallback(
    /** continues: 같은 자리에 다시 고른 것이라 내용까지 같으면 묻지 않고 이어서 보낸다 */
    async (next: Drop, continues = false) => {
      const before = bundle.original;
      if (!before) return;
      /** 취소했거나, 안내를 닫았거나, 화면을 떠났다 돌아왔다. 답을 기다리는 올리기가 아직 있을 수 있다. */
      const left =
        (bundle.unsettled ||
          !!asking.current ||
          (state.phase === 'finished' && state.result.cancelled)) &&
        !(state.phase === 'finished' && state.result.failed?.length);
      let pairs = knownPairs(before.files ?? [], next.files ?? []);
      /** 이름과 크기, 시각은 같으나 내용은 아직 견주지 않은 사진이 있다 */
      const unlike = next.files?.some((file) => !pairs.has(file)) ?? false;
      const unread = () => [...bundle.receipts].filter(([, r]) => typeof r === 'function');
      let unreadFile = false;
      const describe = (checking: boolean, uncertain: boolean, slow = false): Choice => {
        const result = left ? bundle.result : state.phase === 'finished' ? state.result : undefined;
        const paths = confirmedIn(bundle);
        const added = bundle.previousAdded + (result?.added ?? 0);
        const confirmed = Math.max(added, paths.length);
        const failed = left
          ? undefined
          : result?.failed?.filter((f) => !/\.json$/i.test(f.name)).length;
        const total = failed ?? (bundle.last ? photoCount(bundle.last.drop) : 0);
        // 실패분만 다시 보내다 취소한 경우, 그 전에 저장된 사진은 이번 전송의 전체 수에 들어 있지 않다.
        const alreadyCounted = failed === undefined ? bundle.previousAdded : added;
        const remaining = Math.max(0, total - (confirmed - alreadyCounted));
        const receipts = receiptsOf(bundle);
        const stored = receipts.some((r) => r.files)
          ? new Set(receipts.flatMap((r) => r.files ?? []))
          : undefined;
        const incomparable = !checking && (unreadFile || (stored && stored.size < paths.length));
        return {
          ...changeOfDrop(before, next, paths, added, pairs, stored),
          incomparable: Boolean(incomparable),
          slow,
          ...(slow
            ? { reason: M.comparingStill }
            : incomparable
              ? { reason: M.cannotCompare }
              : checking && unlike
                ? { reason: M.comparing }
                : left && allPaired(before, next, pairs) && sameTarget(before, next)
                  ? { reason: M.cancelledAgain }
                  : {}),
          remaining,
          checking,
          uncertain,
        };
      };
      const checking = left || unread().length > 0 || unlike;
      const initial = describe(checking, !checking && bundle.unsettled);
      asking.current = initial;
      setChoice(initial);
      if (!initial.checking) return;
      const settledReceipts = new Map<string, Receipt>();
      const asked = within(REREAD_LIMIT_MS, async (late) => {
        if (left) await bundle.ended;
        if (late() || asking.current !== initial) return false;
        if (left && !bundle.unsettled) return true;
        const read = await Promise.all(
          unread().map(async ([id, ask]) => {
            if (typeof ask !== 'function') return ask;
            const receipt = await ask().catch(() => null);
            if (!late() && asking.current === initial && receipt && bundle.receipts.get(id) === ask)
              settledReceipts.set(id, receipt);
            return receipt;
          }),
        );
        return read.length > 0 ? !read.includes(null) : !bundle.unsettled;
      });
      // 조회와 비교를 동시에 시작한다. 새 선택이 들어오면 그 선택만 묶음의 상태를 바꿀 수 있다.
      const current = () => asking.current === initial && bundle.original === before;
      const comparing = unlike
        ? pairFiles(before.files ?? [], next.files ?? [], () => !current())
        : undefined;
      const [known, match] = await Promise.all([
        asked,
        comparing && within(REREAD_LIMIT_MS, () => comparing),
      ]);
      if (!current()) return;
      for (const [id, receipt] of settledReceipts) bundle.receipts.set(id, receipt);
      if (known) bundle.unsettled = false;
      const slow = !!comparing && !match;
      // 단추를 열어 둔 채 비교를 마친다. 그 사이 사람이 이었거나 새로 골랐으면 늦은 결과는 버린다.
      if (comparing && !match) setChoice(describe(false, !known, true));
      const result = match ?? (await comparing);
      if (!current()) return;
      if (result) pairs = result.pairs;
      unreadFile = !!result?.unread;
      // 시간이 지난 뒤에는 단추 앞에서 기다리는 사람 대신 어느 쪽도 보내지 않는다.
      if (
        !slow &&
        left &&
        known &&
        !unreadFile &&
        !confirmedIn(bundle).length &&
        !bundle.result?.added &&
        sameTarget(before, next) &&
        allPaired(before, next, pairs)
      ) {
        begin(next);
        return;
      }
      if (!slow && continues && !unreadFile && allPaired(before, next, pairs)) {
        asking.current = undefined;
        setChoice(undefined);
        toast(M.continuing);
        resume();
        return;
      }
      setChoice(describe(false, !known));
    },
    [bundle, state, begin, resume, toast],
  );
  const start = useCallback(
    (files: File[] | undefined, labelId?: string, unlabeledPaths?: ReadonlySet<string>) => {
      if (abort.current) return;
      const settings = opts.current;
      const next: Drop = {
        files,
        labelId,
        folderMode: settings.folderMode,
        labelName: labelId ? (settings.labelName?.(labelId) ?? labelId) : undefined,
        unlabeledPaths: unlabeledPaths && new Set(unlabeledPaths),
        expectedNormalLabel: settings.expectedNormalLabel,
        photosOnly: settings.photosOnly,
        loneFolderLabels: labelId ? undefined : (settings.loneFolderLabels?.() ?? undefined),
      };
      const before = bundle.original;
      // 취소한 묶음의 답을 이미 들었어도 보내지 못한 사진이 남아 있으면 같은 번호로 이을 수 있다.
      const cancelledPartly =
        state.phase === 'finished' &&
        state.result.cancelled &&
        bundle.last &&
        state.result.added < photoCount(bundle.last.drop);
      const pending =
        cancelledPartly ||
        !!asking.current ||
        bundle.unsettled ||
        (state.phase === 'finished' && state.result.failed?.length) ||
        (state.phase === 'error' && isUnknownOutcome(state.error));
      if (!before?.files || !files || !pending) return begin(next);
      const interrupted = state.phase === 'finished' && state.result.failed?.length;
      const cancelledOrLeft =
        (cancelledPartly || bundle.unsettled) && !interrupted && state.phase !== 'error';
      if (
        asking.current ||
        cancelledOrLeft ||
        !sameDrop(before.files, files) ||
        !sameTarget(before, next)
      ) {
        void compare(next);
        return;
      }
      // 이름과 크기, 시각이 같아도 다른 사진일 수 있다. 내용이 다르면 앞의 사진을 이어서 보내고 이것도 보냈다고 하지 않는다.
      if (!allPaired(before, next, knownPairs(before.files, files))) {
        void compare(next, true);
        return;
      }
      toast(M.continuing);
      resume();
    },
    [bundle, state, begin, compare, resume, toast],
  );
  const cancel = useCallback(() => {
    const ctrl = abort.current;
    if (!ctrl) return;
    // 취소는 누른 때에 끝난다. 이미 들어간 사진 수는 뒤에서 묻고, 그동안 다른 사진을 올릴 수 있다.
    abort.current = null;
    bundle.unsettled = true;
    setState((s) => (s.phase === 'running' ? cancelled('checking', 0, s.labelId) : s));
    ctrl.abort();
    const settled = bundle.ended.then(() => true);
    void within(REREAD_LIMIT_MS, () => settled).then((heard) => {
      if (heard || shown.current !== ctrl) return;
      setState((s) =>
        s.phase === 'finished' && s.count === 'checking'
          ? cancelled('unknown', confirmedIn(bundle).length, s.labelId)
          : s,
      );
      void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
    });
  }, [bundle, projectId, qc]);
  const dismiss = useCallback(() => {
    shown.current = null;
    asking.current = undefined;
    // 저장되었는지 모르는 묶음은 안내를 닫아도 기억한다. 같은 사진이 두 번 들어가지 않게 다음에 고른 것과 비교한다.
    if (!bundle.unsettled) {
      bundle.original = bundle.last = bundle.result = bundle.run = undefined;
      bundle.receipts.clear();
    }
    setChoice(undefined);
    setState({ phase: 'idle' });
  }, [bundle]);
  /** 취소 뒤의 사진 수를 듣지 못했을 때 사진 목록을 다시 읽는다 */
  const readList = useCallback(() => {
    setReading(true);
    void within(REREAD_LIMIT_MS, async () => {
      await qc.refetchQueries(
        { queryKey: opts.current.list ?? keys.dataset(projectId), type: 'active' },
        { throwOnError: true },
      );
      return true;
    })
      .catch(() => false)
      .then((read) => {
        toast(read ? B.listRead : B.listStillUnread);
        setReading(false);
      });
  }, [projectId, qc, toast]);

  return useMemo(
    () => ({
      state,
      busy: state.phase === 'running',
      reading,
      readList,
      choice,
      resume,
      replace: () => {
        if (!choice || choice.checking) return;
        // 이 단추는 중복될 수 있다는 안내와 함께 나온다.
        if (choice.next.files?.length) begin(choice.next, true);
        else dismiss();
      },
      start,
      retry,
      retryFailed,
      cancel,
      dismiss,
    }),
    [state, reading, readList, choice, resume, begin, start, retry, retryFailed, cancel, dismiss],
  );
}

export type Uploader = ReturnType<typeof useUpload>;
