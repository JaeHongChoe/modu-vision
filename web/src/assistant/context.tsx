import { createContext, useContext, type ReactNode } from 'react';
import type { AssistantApi } from './types';

const AssistantContext = createContext<AssistantApi | null>(null);

/** 도우미 서버 연결을 정하는 곳은 main.tsx 한 군데다. null이면 이 배포에는 도우미가 없다. */
export function AssistantProvider({
  api,
  children,
}: {
  api: AssistantApi | null;
  children: ReactNode;
}) {
  return <AssistantContext.Provider value={api}>{children}</AssistantContext.Provider>;
}

export const useMaybeAssistant = (): AssistantApi | null => useContext(AssistantContext);

export function useAssistantApi(): AssistantApi {
  const api = useContext(AssistantContext);
  if (!api) throw new Error('AssistantProvider 안에서만 사용할 수 있습니다.');
  return api;
}
