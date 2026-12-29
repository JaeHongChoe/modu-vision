import { createContext, useContext, type ReactNode } from 'react';
import { useCheckingAction } from './useOnePress';
import { useSiteClockReady } from './siteClock';
import type { Api, Capabilities } from './types';

const ApiContext = createContext<Api | null>(null);

/** 어떤 Api 구현을 쓸지는 앱의 뿌리(main.tsx)가 정한다. 화면은 구현을 모른다. */
export function ApiProvider({ api, children }: { api: Api; children: ReactNode }) {
  // 어느 화면도 현장 시간대를 알기 전에 시각을 그리지 않는다.
  const ready = useSiteClockReady();
  const checking = useCheckingAction();
  return <ApiContext.Provider value={api}>
    {ready ? children : null}
    {checking && <div className="toasts" role="status"><div className="toast">{checking}</div></div>}
  </ApiContext.Provider>;
}

export function useApi(): Api {
  const api = useContext(ApiContext);
  if (!api) throw new Error('ApiProvider 안에서만 사용할 수 있습니다.');
  return api;
}

export function useCapabilities(): Capabilities {
  return useApi().capabilities;
}
