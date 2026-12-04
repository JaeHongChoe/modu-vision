import { useCallback, useMemo, useRef, useState } from 'react';
import { useProject } from '../api';
import { ApiError } from '../api/types';
import { planUpload, type UploadPlan } from '../domain/uploadPlan';
import { useAssistantApi } from './context';

export type Purpose = 'import_photos' | 'predict';

/** 서버의 요청 크기 한도(256 MiB)보다 작게 묶는다. 묶음마다 핸들 하나이며 한 요청에 핸들은 30개까지다. */
const BATCH_BYTES = 200 * 1024 * 1024;
const BATCH_FILES = 500;
export const MAX_HANDLES = 30;

export interface Attachment {
  purpose: Purpose;
  plan: UploadPlan;
}

export type UploadProgress = { loaded: number; total: number } | null;

/** 사용자가 고른 폴더·사진을 모아 두었다가, 보낼 때 서버 핸들로 바꾼다. 도우미는 사용자의 디스크를 읽을 수 없다. */
export function useAttachment(project: string | undefined, detection: boolean) {
  const api = useAssistantApi();
  const [attachment, setAttachment] = useState<Attachment | null>(null);
  const [progress, setProgress] = useState<UploadProgress>(null);
  const abort = useRef<AbortController | null>(null);
  // 영역 분할 프로젝트는 폴더 이름이 이름표가 아니고, 사진과 짝인 LabelMe JSON을 함께 보낸다.
  const segmentation = useProject(project).data?.task === 'segmentation';

  const choose = useCallback(
    (files: File[], purpose: Purpose) => {
      const plan = planUpload(files, {
        flat: detection || segmentation || purpose === 'predict',
        sidecars: segmentation && purpose === 'import_photos',
        batchFiles: BATCH_FILES,
        batchBytes: BATCH_BYTES,
      });
      if (purpose === 'predict') plan.batches = plan.batches.slice(0, 1).map((b) => b.slice(0, 1));
      setAttachment({ purpose, plan });
    },
    [detection, segmentation],
  );

  const clear = useCallback(() => setAttachment(null), []);

  /** 모든 묶음을 올리고 핸들 목록을 돌려준다. 취소하면 'aborted' 오류. */
  const upload = useCallback(async (): Promise<string[]> => {
    if (!attachment) return [];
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
  }, [api, attachment, project]);

  const cancel = useCallback(() => abort.current?.abort(), []);

  return useMemo(
    () => ({ attachment, progress, choose, clear, upload, cancel }),
    [attachment, progress, choose, clear, upload, cancel],
  );
}
