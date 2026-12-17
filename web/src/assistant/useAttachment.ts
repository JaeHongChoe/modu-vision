import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { keys } from '../api';
import { ApiError, type TaskKind } from '../api/types';
import type { UploadPlan } from '../domain/uploadPlan';
import { attachmentIssue, planAttachment, type Purpose } from './attachmentPlan';
import { useAssistantApi } from './context';

export function attachmentDenied(error: unknown) {
  return (
    error instanceof ApiError &&
    ['http-403', 'forbidden', 'project_creation_not_allowed'].includes(error.code)
  );
}

export interface Attachment {
  project: string | undefined;
  files: File[];
  purpose: Purpose;
  plan: UploadPlan;
}

export type UploadProgress = { loaded: number; total: number } | null;

/** 사용자가 고른 폴더·사진을 모아 두었다가, 보낼 때 서버 핸들로 바꾼다. 도우미는 사용자의 디스크를 읽을 수 없다. */
export function useAttachment(project: string | undefined, task: TaskKind | undefined) {
  const api = useAssistantApi();
  const qc = useQueryClient();
  const [denied, setDenied] = useState(false);
  const [attachment, setAttachment] = useState<Attachment | null>(null);
  const [progress, setProgress] = useState<UploadProgress>(null);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), [project]);

  const checkDenied = useCallback(
    (error: unknown) => {
      if (!attachmentDenied(error)) return false;
      setDenied(true);
      if (project) void qc.invalidateQueries({ queryKey: keys.project(project) });
      void qc.invalidateQueries({ queryKey: keys.projects });
      return true;
    },
    [project, qc],
  );

  const choose = useCallback(
    (files: File[], purpose: Purpose) => {
      const plan = planAttachment(files, purpose, task);
      setDenied(false);
      setAttachment({ project, files, purpose, plan });
    },
    [project, task],
  );

  const clear = useCallback(() => {
    setDenied(false);
    setAttachment(null);
  }, []);

  /** 모든 묶음을 올리고 핸들 목록을 돌려준다. 취소하면 'aborted' 오류. */
  const upload = useCallback(async (): Promise<string[]> => {
    if (!attachment) return [];
    if (attachment.project !== project || denied) throw new ApiError('aborted', '');
    const issue = attachmentIssue(attachment.plan, attachment.purpose);
    if (issue) throw new ApiError('invalid_attachment', issue);
    const ctrl = new AbortController();
    abort.current = ctrl;
    const total = attachment.plan.batches.reduce(
      (n, b) => n + b.reduce((m, f) => m + f.size, 0),
      0,
    );
    let sent = 0;
    const handles: string[] = [];
    try {
      setProgress({ loaded: 0, total });
      for (const batch of attachment.plan.batches) {
        const size = batch.reduce((n, f) => n + f.size, 0);
        const handle = await api.upload({
          purpose: attachment.purpose,
          project,
          files: batch.map((f) => ({ file: f.file, path: f.path })),
          onProgress: (loaded, all) =>
            setProgress({ loaded: sent + (all > 0 ? (loaded / all) * size : 0), total }),
          signal: ctrl.signal,
        });
        if (ctrl.signal.aborted) throw new ApiError('aborted', '');
        handles.push(handle);
        sent += size;
        setProgress({ loaded: sent, total });
      }
      return handles;
    } catch (e) {
      if (ctrl.signal.aborted) throw new ApiError('aborted', '');
      throw e;
    } finally {
      abort.current = null;
      setProgress(null);
    }
  }, [api, attachment, project, denied]);

  const cancel = useCallback(() => abort.current?.abort(), []);

  return useMemo(
    () => ({ attachment, progress, choose, clear, upload, cancel, denied, checkDenied }),
    [attachment, progress, choose, clear, upload, cancel, denied, checkDenied],
  );
}
