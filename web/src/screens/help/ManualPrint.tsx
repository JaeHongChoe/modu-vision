import { useEffect, useRef, useState } from 'react';
import { Button, LinkButton } from '../../components/Button';
import { help as M } from '../../messages.help';

type State = 'idle' | 'preparing' | 'missing' | 'timeout';

/** 보지 않은 그림도 인쇄에 포함한다. 요청한 쪽이나 절에서 벗어나면 늦게 도착한 그림이 인쇄 창을 열지 못한다. */
export function ManualPrint({ retry }: { retry: () => void }) {
  const [state, setState] = useState<State>('idle');
  const start = useRef<HTMLButtonElement>(null);
  const restore = useRef(false);
  const reset = () => {
    restore.current = true;
    setState('idle');
  };
  // 새 그림의 src 설정이 모두 끝난 뒤에 decode한다. 앞선 레이아웃 단계에서는 주소가 다시 적용되며 읽기가 취소된다.
  useEffect(() => {
    if (restore.current) {
      restore.current = false;
      start.current?.focus({ preventScroll: true });
    }
    if (state !== 'preparing') return;
    const article = start.current?.closest('article');
    if (!article) return;
    let active = true;
    const timeout = window.setTimeout(() => {
      active = false;
      setState('timeout');
    }, 15000);
    const images = Array.from(article.querySelectorAll('img'));
    void Promise.allSettled(
      images.map((image) => {
        image.loading = 'eager';
        return image.decode();
      }),
    ).then((results) => {
      if (!active || !article.isConnected || !start.current?.isConnected) return;
      window.clearTimeout(timeout);
      if (
        results.some((r) => r.status === 'rejected') ||
        images.some((i) => !i.isConnected || !i.naturalWidth) ||
        article.querySelector('[data-missing-image]')
      ) {
        setState('missing');
        return;
      }
      reset();
      window.print();
    });
    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [state]);
  const locate = () => {
    const first = start.current
      ?.closest('article')
      ?.querySelector<HTMLElement>('[data-missing-image]');
    setState('idle');
    (first?.querySelector('button') ?? first ?? start.current)?.focus({ preventScroll: true });
    first?.scrollIntoView({ block: 'center' });
  };
  return (
    <>
      <Button
        ref={start}
        size="sm"
        disabled={state === 'preparing'}
        onClick={() => setState('preparing')}
      >
        {M.print}
      </Button>
      {state === 'preparing' && (
        <div className="help-print-note">
          <span role="status">{M.printPreparing}</span>
          <LinkButton onClick={reset}>{M.cancelPrint}</LinkButton>
        </div>
      )}
      {(state === 'missing' || state === 'timeout') && (
        <div className="help-print-note">
          <span role="alert">{state === 'missing' ? M.printMissing : M.printTimeout}</span>
          {state === 'missing' && (
            <>
              <Button
                size="sm"
                onClick={() => {
                  retry();
                  setState('preparing');
                }}
              >
                {M.retryPrint}
              </Button>
              <Button size="sm" onClick={locate}>
                {M.findPicture}
              </Button>
              <LinkButton
                onClick={() => {
                  reset();
                  window.print();
                }}
              >
                {M.partialPrint}
              </LinkButton>
            </>
          )}
          <LinkButton onClick={reset}>{M.close}</LinkButton>
        </div>
      )}
    </>
  );
}
