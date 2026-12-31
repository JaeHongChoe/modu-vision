import { createContext, useContext, useMemo, type ReactNode } from 'react';
import { useSiteClockReady } from './siteClock';
import type { Api, Capabilities } from './types';
import { sharingWithdrawals, withWithdrawals } from './withdrawalWarnings';

const ApiContext = createContext<Api | null>(null);

/** 어떤 Api 구현을 쓸지는 앱의 뿌리(main.tsx)가 정한다. 화면은 구현을 모른다. */
export function ApiProvider({ api, children }: { api: Api; children: ReactNode }) {
  // 어느 화면도 현장 시간대를 알기 전에 시각을 그리지 않는다.
  const ready = useSiteClockReady();
  // 안쪽의 Api는 바깥 것의 일부만 바꾼 것이다(AskedPhotoGuard). 경고와 읽는 차례는 바깥과 하나로 둔다.
  const outer = useContext(ApiContext);
  const watched = useMemo(
    () => (outer ? sharingWithdrawals(api, outer) : withWithdrawals(api)),
    [api, outer],
  );
  return <ApiContext.Provider value={watched}>{ready ? children : null}</ApiContext.Provider>;
}

export function useApi(): Api {
  const api = useContext(ApiContext);
  if (!api) throw new Error('ApiProvider 안에서만 사용할 수 있습니다.');
  return api;
}

export function useCapabilities(): Capabilities {
  return useApi().capabilities;
}
