import { isUnknownOutcome } from '../../api/unknownOutcome';
import { usePageToast } from '../../components/Toast';
import { upload as M } from '../../messages';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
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

type Choice = ReturnType<typeof changeOfDrop> & {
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

const cancelled = (count: 'checking' | 'unknown', labelId?: string): UploadState => ({
  phase: 'finished',
  result: { added: 0, unlabeled: 0, cancelled: true },
  count,
  ...(labelId ? { labelId } : {}),
});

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
  } = {},
) {
  const api = useApi();
  const toast = usePageToast();
  const original = useRef<Drop>();
  const last = useRef<{ drop: Drop; key: string }>();
  const receipts = useRef(new Map<string, ImportReceipt>());
  const [choice, setChoice] = useState<Choice>();
  const previousAdded = useRef(0);
  const opts = useRef(options);
  opts.current = options;
  const qc = useQueryClient();
  const [state, setState] = useState<UploadState>({ phase: 'idle' });
  const abort = useRef<AbortController | null>(null);
  /** 화면이 마지막으로 보인 올리기. 취소한 올리기의 늦은 답이 그 뒤에 시작한 것을 덮지 않게 한다. */
  const shown = useRef<AbortController | null>(null);
  /** 마지막으로 시작한 올리기의 끝 */
  const ended = useRef<Promise<void>>(Promise.resolve());
  useEffect(() => () => abort.current?.abort(), []);

  const run = useCallback(
    (drop: Drop, key: string) => {
      if (abort.current) return;
      setChoice(undefined);
      const { labelId } = drop;
      const ctrl = new AbortController();
      abort.current = shown.current = ctrl;
      last.current = { drop, key };
      setState({
        phase: 'running',
        // 전체 수는 어댑터가 사진 파일만 세어 알려 준다 (숨김·사진 아닌 파일 제외)
        progress: { done: 0, total: 0 },
        ...(labelId ? { labelId } : {}),
      });
      ended.current = api
        .importPhotos(projectId, {
          idempotencyKey: key,
          ...drop,
          onReceipt: (batch, value) => {
            const id = key + '.' + batch;
            const prior = receipts.current.get(id);
            if (typeof value === 'function' && prior) {
              if (typeof prior === 'function')
                receipts.current.set(id, async () => {
                  const first = await prior();
                  if (first?.length) return first;
                  const later = await value();
                  return later?.length || first ? later : null;
                });
            } else receipts.current.set(id, value);
          },
          signal: ctrl.signal,
          onProgress: (progress) => {
            if (abort.current === ctrl)
              setState((s) => (s.phase === 'running' ? { ...s, progress } : s));
          },
        })
        .then(
          (result) => {
            if (shown.current === ctrl)
              setState({ phase: 'finished', result, ...(labelId ? { labelId } : {}) });
          },
          (error: unknown) => {
            if (shown.current !== ctrl) return;
            if (ctrl.signal.aborted) return setState(cancelled('unknown', labelId));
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
    [api, projectId, qc],
  );

  /** 같은 드롭을 같은 키로 다시 보낸다 (이미 들어간 묶음은 서버가 다시 넣지 않는다). */
  const retry = useCallback(() => {
    if (last.current) run(last.current.drop, last.current.key);
  }, [run]);
  /** 실패한 파일에는 처음 정한 경로가 붙어 있다. 새 폴더로 판단하지 않는다. */
  const retryFailed = useCallback(() => {
    if (state.phase !== 'finished' || !state.result.failed?.length || !last.current) return;
    if (state.result.retryOriginal) return retry();
    previousAdded.current += state.result.added ?? 0;
    run(
      {
        ...last.current.drop,
        files: state.result.failed.map((f) => f.file),
        loneFolderLabels: undefined,
        unlabeledPaths: undefined,
      },
      newIdempotencyKey(),
    );
  }, [run, state, retry]);
  const begin = useCallback(
    (drop: Drop) => {
      original.current = drop;
      receipts.current.clear();
      previousAdded.current = 0;
      run(drop, newIdempotencyKey());
    },
    [run],
  );
  const resume = useCallback(() => {
    if (state.phase === 'finished') retryFailed();
    else retry();
  }, [state, retry, retryFailed]);
  const compare = useCallback(
    async (next: Drop) => {
      const before = original.current;
      if (!before) return;
      const result = state.phase === 'finished' ? state.result : undefined;
      const pending = [...receipts.current].filter(([, r]) => typeof r === 'function');
      const describe = (checking: boolean, uncertain: boolean): Choice => {
        const paths = [...receipts.current.values()].flatMap((r) => (Array.isArray(r) ? r : []));
        const added = previousAdded.current + (result?.added ?? 0);
        const confirmed = Math.max(added, paths.length);
        const count = result?.failed?.filter((f) => !/\.json$/i.test(f.name)).length;
        const total = count ?? last.current?.drop.files?.length ?? 0;
        const remaining = Math.max(0, total - (confirmed - added));
        return { ...changeOfDrop(before, next, paths, added), remaining, checking, uncertain };
      };
      const initial = describe(pending.length > 0, false);
      setChoice(initial);
      if (!pending.length) return;
      const results = await Promise.all(
        pending.map(async ([id, read]) => {
          if (typeof read !== 'function') return read;
          const paths = await within(REREAD_LIMIT_MS, read).catch(() => null);
          if (paths && receipts.current.get(id) === read) receipts.current.set(id, paths);
          return paths ?? null;
        }),
      );
      const updated = describe(false, results.includes(null));
      setChoice((c) => (c === initial ? updated : c));
    },
    [state],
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
      const before = original.current;
      const pending =
        (state.phase === 'finished' && state.result.failed?.length) ||
        (state.phase === 'error' && isUnknownOutcome(state.error));
      if (!before?.files || !files || !pending) return begin(next);
      if (!sameDrop(before.files, files) || !sameTarget(before, next)) {
        void compare(next);
        return;
      }
      toast(M.continuing);
      resume();
    },
    [state, begin, compare, resume, toast],
  );
  const cancel = useCallback(() => {
    const ctrl = abort.current;
    if (!ctrl) return;
    // 취소는 누른 때에 끝난다. 이미 들어간 사진 수는 뒤에서 묻고, 그동안 다른 사진을 올릴 수 있다.
    abort.current = null;
    setState((s) => (s.phase === 'running' ? cancelled('checking', s.labelId) : s));
    ctrl.abort();
    const settled = ended.current.then(() => true);
    void within(REREAD_LIMIT_MS, () => settled).then((heard) => {
      if (heard || shown.current !== ctrl) return;
      setState((s) =>
        s.phase === 'finished' && s.count === 'checking' ? cancelled('unknown', s.labelId) : s,
      );
      void qc.invalidateQueries({ queryKey: keys.dataset(projectId) });
    });
  }, [projectId, qc]);
  const dismiss = useCallback(() => {
    original.current = last.current = undefined;
    shown.current = null;
    receipts.current.clear();
    setChoice(undefined);
    setState({ phase: 'idle' });
  }, []);

  return useMemo(
    () => ({
      state,
      busy: state.phase === 'running',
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
    [state, choice, resume, begin, start, retry, retryFailed, cancel, dismiss],
  );
}

export type Uploader = ReturnType<typeof useUpload>;
