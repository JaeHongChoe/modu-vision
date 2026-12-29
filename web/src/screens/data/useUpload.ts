import { isUnknownOutcome } from '../../api/unknownOutcome';
import { usePageToast } from '../../components/Toast';
import { upload as M } from '../../messages';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, keys, useApi, type ImportProgress, type ImportResult } from '../../api';
import { newIdempotencyKey } from '../../domain/idempotency';

export function sameDrop(a: File[], b: File[]) {
  if (a.length !== b.length) return false;
  const keys = (files: File[]) =>
    files.map((f) => JSON.stringify([f.name, f.size, f.lastModified])).sort();
  const old = keys(a);
  return keys(b).every((v, i) => v === old[i]);
}

export type UploadState =
  | { phase: 'idle' }
  | { phase: 'running'; progress: ImportProgress; labelId?: string; cancelling: boolean }
  | { phase: 'finished'; result: ImportResult; labelId?: string }
  | { phase: 'error'; error: Error };

/**
 * 사진 올리기 한 번(드롭 한 번)의 상태: 진행, 취소, 끝난 뒤 요약, 실패한 파일 다시 보내기.
 * 화면을 떠나면 진행 중인 업로드를 취소한다.
 */
export function useUpload(
  projectId: string,
  options: {
    /** 양품/불량 프로젝트의 지금 이름표 이름 (하위 폴더 없는 폴더를 이름표 없이 가져오는 판단). 그 밖에는 null */
    loneFolderLabels?: () => string[] | null;
    photosOnly?: boolean;
    expectedNormalLabel?: string;
  } = {},
) {
  const api = useApi();
  const toast = usePageToast();
  const original = useRef<File[]>();
  const originalOptions = useRef(options);
  const opts = useRef(options);
  opts.current = options;
  const qc = useQueryClient();
  const [state, setState] = useState<UploadState>({ phase: 'idle' });
  const abort = useRef<AbortController | null>(null);
  const lastFiles = useRef<File[] | undefined>(undefined);
  const lastKey = useRef('');
  const lastLabel = useRef<string | undefined>(undefined);
  const lastUnlabeled = useRef<ReadonlySet<string> | undefined>(undefined);

  useEffect(() => () => abort.current?.abort(), []);

  const run = useCallback(
    (
      files: File[] | undefined,
      labelId: string | undefined,
      key: string,
      first = true,
      unlabeledPaths?: ReadonlySet<string>,
    ) => {
      if (abort.current) return;
      // 처음 드롭만 판단한다. 다시 보내는 파일에는 처음 정한 경로가 붙어 있다.
      const settings = originalOptions.current;
      const lone = first && !labelId ? settings.loneFolderLabels?.() : null;
      const ctrl = new AbortController();
      abort.current = ctrl;
      lastFiles.current = files;
      lastKey.current = key;
      lastLabel.current = labelId;
      lastUnlabeled.current = unlabeledPaths;
      setState({
        phase: 'running',
        // 전체 수는 어댑터가 사진 파일만 세어 알려 준다 (숨김·사진 아닌 파일 제외)
        progress: { done: 0, total: 0 },
        cancelling: false,
        ...(labelId ? { labelId } : {}),
      });
      api
        .importPhotos(projectId, {
          idempotencyKey: key,
          expectedNormalLabel: settings.expectedNormalLabel,
          ...(settings.photosOnly ? { photosOnly: true } : {}),
          ...(files ? { files } : {}),
          ...(labelId ? { labelId } : {}),
          ...(lone ? { loneFolderLabels: lone } : {}),
          ...(unlabeledPaths ? { unlabeledPaths } : {}),
          signal: ctrl.signal,
          onProgress: (progress) =>
            setState((s) => (s.phase === 'running' ? { ...s, progress } : s)),
        })
        .then(
          (result) => setState({ phase: 'finished', result, ...(labelId ? { labelId } : {}) }),
          (error: unknown) =>
            setState({
              phase: 'error',
              error: error instanceof Error ? error : new ApiError('unknown', String(error)),
            }),
        )
        .finally(() => {
          abort.current = null;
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
  const retry = useCallback(
    () => run(lastFiles.current, lastLabel.current, lastKey.current, true, lastUnlabeled.current),
    [run],
  );
  /** 보내지 못한 파일만 새 키로 다시 보낸다. */
  const retryFailed = useCallback(() => {
    if (state.phase !== 'finished' || !state.result.failed?.length) return;
    if (state.result.retryOriginal) {
      retry();
      return;
    }
    run(
      state.result.failed.map((f) => f.file),
      state.labelId,
      newIdempotencyKey(),
      false,
    );
  }, [run, state, retry]);
  const resumeDrop = useCallback(
    (files: File[]) => {
      if (!original.current) return false;
      const pending = state.phase === 'finished' && state.result.failed?.length;
      if (!pending && !(state.phase === 'error' && isUnknownOutcome(state.error))) return false;
      if (!sameDrop(original.current, files)) {
        toast(M.finishFirst);
        return true;
      }
      toast(M.continuing);
      if (pending) retryFailed();
      else retry();
      return true;
    },
    [state, retry, retryFailed, toast],
  );
  const start = useCallback(
    (files: File[] | undefined, labelId?: string, unlabeledPaths?: ReadonlySet<string>) => {
      if (abort.current || (files && resumeDrop(files))) return;
      original.current = files;
      originalOptions.current = opts.current;
      run(files, labelId, newIdempotencyKey(), true, unlabeledPaths);
    },
    [run, resumeDrop],
  );
  const cancel = useCallback(() => {
    if (!abort.current) return;
    setState((s) => (s.phase === 'running' ? { ...s, cancelling: true } : s));
    abort.current.abort();
  }, []);
  const dismiss = useCallback(() => {
    original.current = lastFiles.current = undefined;
    lastUnlabeled.current = undefined;
    setState({ phase: 'idle' });
  }, []);

  return useMemo(
    () => ({
      state,
      busy: state.phase === 'running',
      resumeDrop,
      start,
      retry,
      retryFailed,
      cancel,
      dismiss,
    }),
    [state, resumeDrop, start, retry, retryFailed, cancel, dismiss],
  );
}

export type Uploader = ReturnType<typeof useUpload>;
