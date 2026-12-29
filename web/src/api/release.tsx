import { createContext, useContext, type ReactNode } from 'react';
import { useSampleInfo } from './hooks';

/** 이번 버전이 라인 연동과 자동 합격을 제공하는가 (GET /capabilities의 line, automaticPass). */
export interface Release {
  line: boolean;
  automaticPass: boolean;
}

const CLOSED: Release = { line: false, automaticPass: false };
const ReleaseContext = createContext<Release>(CLOSED);

/** 서버의 두 칸을 읽는다. 정확히 true가 아니면 제공하지 않는 것이다. */
export const releaseOf = (caps: {
  line?: { offered?: unknown } | null;
  automaticPass?: { offered?: unknown } | null;
}): Release => ({
  line: caps.line?.offered === true,
  automaticPass: caps.automaticPass?.offered === true,
});

/** 시험에서 두 값을 정해 그린다. 제품에서는 아래 ReleaseProvider 하나만 쓴다. */
export const ReleaseValue = ReleaseContext.Provider;

/** 두 값을 서버에 묻는 곳은 여기 하나다. 답을 받기 전이거나 읽지 못하면 제공하지 않는 것으로 본다. */
export function ReleaseProvider({ children }: { children: ReactNode }) {
  const { data } = useSampleInfo();
  return (
    <ReleaseContext.Provider value={data?.release ?? CLOSED}>{children}</ReleaseContext.Provider>
  );
}

/** 화면은 이 값으로만 판단한다. 다른 자료에서 짐작하지 않는다. */
export const useRelease = () => useContext(ReleaseContext);
