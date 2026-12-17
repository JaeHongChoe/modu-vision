import { useLayoutEffect, useState } from 'react';
import { Button } from './Button';
import { saveState as M } from '../messages.editor';

/** 섬네일이나 직전 사진이 보이더라도 현재 사진을 읽을 때까지 확인을 막는다. */
export function useStagePhoto(id: string | undefined, source: string, active = true) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<'loading' | 'ready' | 'failed'>('loading');
  useLayoutEffect(() => {
    setState('loading');
  }, [id, source, active, attempt]);
  return {
    ready: state === 'ready',
    failed: state === 'failed',
    stage: {
      resetKey: `${id}-${attempt}`,
      onImageLoad: () => setState('ready'),
      onImageError: () => setState('failed'),
    },
    notice:
      state === 'failed' ? (
        <div className="editor-photo-error" role="alert">
          <p>{M.photoFailed}</p>
          <Button size="sm" onClick={() => setAttempt((n) => n + 1)}>
            {M.photoRetry}
          </Button>
        </div>
      ) : state === 'loading' ? (
        <p role="status">{M.photoLoading}</p>
      ) : null,
  };
}
