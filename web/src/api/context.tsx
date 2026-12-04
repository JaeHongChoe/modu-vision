import { createContext, useContext, type ReactNode } from 'react';
import type { Api, Capabilities } from './types';

const ApiContext = createContext<Api | null>(null);

/** 어떤 Api 구현을 쓸지는 앱의 뿌리(main.tsx)가 정한다. 화면은 구현을 모른다. */
export function ApiProvider({ api, children }: { api: Api; children: ReactNode }) {
  return <ApiContext.Provider value={api}>{children}</ApiContext.Provider>;
}

export function useApi(): Api {
  const api = useContext(ApiContext);
  if (!api) throw new Error('ApiProvider 안에서만 사용할 수 있습니다.');
  return api;
}

export function useCapabilities(): Capabilities {
  return useApi().capabilities;
}
