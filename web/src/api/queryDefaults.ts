import type { DefaultOptions } from '@tanstack/react-query';
import { noteFetch } from './readOrder';

/**
 * 모든 조회와 저장의 기본값. 서버는 같은 PC나 같은 구내망에 있다. 브라우저의 오프라인 표시는 인터넷 연결만 말하므로 요청을 붙잡지
 * 않는다 (LG2): 서버가 답하면 그대로 쓰고, 닿지 않으면 요청이 실패하여 화면이 까닭과 '다시 시도'를 보인다. 붙잡은 저장은 나중에
 * 사람이 모르는 사이에 나가지만, 실패한 저장은 사람이 다시 누를 때에만 나간다.
 *
 * networkMode가 always이면 react-query는 다시 연결되었을 때의 재조회를 끄므로 함께 켜 둔다.
 *
 * behavior는 모든 조회가 언제 시작했는지 적는다 (cacheWrite.ts).
 */
export const queryDefaults: DefaultOptions = {
  queries: {
    retry: false,
    refetchOnWindowFocus: false,
    networkMode: 'always',
    refetchOnReconnect: true,
    behavior: { onFetch: ({ client }, query) => noteFetch(client, query) },
  },
  mutations: { networkMode: 'always' },
};
