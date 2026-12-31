import { isUnknownOutcome } from '../../api/unknownOutcome';
import { usePageToast } from '../../components/Toast';
import { board as B, upload as M } from '../../messages';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient, type QueryKey } from '@tanstack/react-query';
import {
  ApiError,
  keys,
  useApi,
  type ImportProgress,
  type ImportResult,
  type ImportReceipt,
} from '../../api';
import { newIdempotencyKey } from '../../domain/idempotency';
import { REREAD_LIMIT_MS, within } from '../../domain/within';
import { changeOfDrop, sameDrop, sameTarget, type Drop } from './uploadTarget';
export { sameDrop } from './uploadTarget';

type Choice = Omit<ReturnType<typeof changeOfDrop>, 'reason'> & {
  reason: string;
  remaining: number;
  checking: boolean;
  uncertain: boolean;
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

/**
 * 프로젝트에 마지막으로 보낸 묶음. 저장되었는지 모르는 동안에는 안내를 닫거나 화면을 떠나도 남아, 다음에 고른 파일을 이것과
 * 비교한다. 이 창을 새로 고치면 사라진다.
 */
type Bundle = {
  projectId: string;
  original?: Drop;
  last?: { drop: Drop; key: string };
  receipts: Map<string, ImportReceipt>;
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
/** 접수 내역에서 저장이 확인된 파일 */
const confirmedIn = (bundle: Bundle) =>
  [...bundle.receipts.values()].flatMap((r) => (Array.isArray(r) ? r : []));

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
    (drop: Drop, key: string) => {
      if (abort.current) return;
      asking.current = undefined;
      setChoice(undefined);
      const { labelId } = drop;
      const ctrl = new AbortController();
      abort.current = shown.current = ctrl;
      const before = bundle.result;
      const uncertain = bundle.unsettled;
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
      bundle.ended = api
        .importPhotos(projectId, {
          idempotencyKey: key,
          ...drop,
          onReceipt: (batch, value) => {
            const id = key + '.' + batch;
            const prior = bundle.receipts.get(id);
            if (typeof value === 'function' && prior) {
              if (typeof prior === 'function')
                bundle.receipts.set(id, async () => {
                  const first = await prior();
                  if (first?.length) return first;
                  const later = await value();
                  return later?.length || first ? later : null;
                });
            } else bundle.receipts.set(id, value);
          },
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
            settle(before, uncertain || aborted);
            if (shown.current !== ctrl) return;
            if (aborted) return setState(cancelled('unknown', confirmedIn(bundle).length, labelId));
            // 이어서 보내려다 답을 받지 못했다. 앞의 것이 저장되었는지 모르는 것은 그대로이므로 그 안내로 돌아간다.
            if (uncertain && isUnknownOutcome(error))
              return setState(
                before?.failed?.length
                  ? { phase: 'finished', result: before, ...(labelId ? { labelId } : {}) }
                  : cancelled('unknown', confirmedIn(bundle).length, labelId),
              );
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
    if (bundle.last) run(bundle.last.drop, bundle.last.key);
  }, [bundle, run]);
  /** 실패한 파일에는 처음 정한 경로가 붙어 있다. 새 폴더로 판단하지 않는다. */
  const retryFailed = useCallback(() => {
    if (state.phase !== 'finished' || !state.result.failed?.length || !bundle.last) return;
    if (state.result.retryOriginal) return retry();
    bundle.previousAdded += state.result.added ?? 0;
    run(
      {
        ...bundle.last.drop,
        files: state.result.failed.map((f) => f.file),
        loneFolderLabels: undefined,
        unlabeledPaths: undefined,
      },
      newIdempotencyKey(),
    );
  }, [bundle, run, state, retry]);
  const begin = useCallback(
    (drop: Drop) => {
      bundle.original = drop;
      bundle.receipts.clear();
      bundle.previousAdded = 0;
      bundle.unsettled = false;
      bundle.result = undefined;
      run(drop, newIdempotencyKey());
    },
    [bundle, run],
  );
  const resume = useCallback(() => {
    // 취소했거나 안내를 닫은 묶음은 화면에 실패한 파일이 없다. 같은 번호로 처음부터 이어서 보낸다.
    if (state.phase === 'finished' && state.result.failed?.length) retryFailed();
    else retry();
  }, [state, retry, retryFailed]);
  const compare = useCallback(
    async (next: Drop) => {
      const before = bundle.original;
      if (!before) return;
      /** 취소했거나, 안내를 닫았거나, 화면을 떠났다 돌아왔다. 답을 기다리는 올리기가 아직 있을 수 있다. */
      const left = bundle.unsettled && !(state.phase === 'finished' && state.result.failed?.length);
      const again =
        left && sameDrop(before.files ?? [], next.files ?? []) && sameTarget(before, next);
      const unread = () => [...bundle.receipts].filter(([, r]) => typeof r === 'function');
      const describe = (checking: boolean, uncertain: boolean): Choice => {
        const result = left ? bundle.result : state.phase === 'finished' ? state.result : undefined;
        const paths = confirmedIn(bundle);
        const added = bundle.previousAdded + (result?.added ?? 0);
        const confirmed = Math.max(added, paths.length);
        const failed = left
          ? undefined
          : result?.failed?.filter((f) => !/\.json$/i.test(f.name)).length;
        const total = failed ?? bundle.last?.drop.files?.length ?? 0;
        const remaining = Math.max(0, total - (left ? confirmed : confirmed - added));
        return {
          ...changeOfDrop(before, next, paths, added),
          ...(again ? { reason: M.cancelledAgain } : {}),
          remaining,
          checking,
          uncertain,
        };
      };
      const initial = describe(left || unread().length > 0, false);
      asking.current = initial;
      setChoice(initial);
      if (!initial.checking) return;
      const known = await within(REREAD_LIMIT_MS, async () => {
        if (left) await bundle.ended;
        if (left && !bundle.unsettled) return true;
        const read = await Promise.all(
          unread().map(async ([id, ask]) => {
            if (typeof ask !== 'function') return ask;
            const paths = await ask().catch(() => null);
            if (paths && bundle.receipts.get(id) === ask) bundle.receipts.set(id, paths);
            return paths;
          }),
        );
        const heard = left ? read.length > 0 && !read.includes(null) : !read.includes(null);
        if (left && heard) bundle.unsettled = false;
        return heard;
      });
      if (asking.current !== initial) return;
      // 하나도 들어가지 않은 것을 알았다. 묻지 않고 새로 고른 것을 보낸다.
      if (left && known && !confirmedIn(bundle).length && !bundle.result?.added) {
        begin(next);
        return;
      }
      setChoice(describe(false, !known));
    },
    [bundle, state, begin],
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
      const pending =
        bundle.unsettled ||
        (state.phase === 'finished' && state.result.failed?.length) ||
        (state.phase === 'error' && isUnknownOutcome(state.error));
      if (!before?.files || !files || !pending) return begin(next);
      const interrupted = state.phase === 'finished' && state.result.failed?.length;
      const cancelledOrLeft = bundle.unsettled && !interrupted && state.phase !== 'error';
      if (cancelledOrLeft || !sameDrop(before.files, files) || !sameTarget(before, next)) {
        void compare(next);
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
        if (choice.next.files?.length) begin(choice.next);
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
