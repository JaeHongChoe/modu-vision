import { useSyncExternalStore } from 'react';

/**
 * 확인 화면의 사진 요청. 서버는 사진 전체를 이 계정으로 보낸 기록이 있어야 합격을 받는다. 브라우저가 가지고 있던
 * 사본(다른 계정이나 이전 서버 실행에서 받은 것)으로 답하면 그 기록이 남지 않으므로, 페이지를 열 때마다 새로 정한
 * 값을 주소에 붙여 사본이 답하지 않게 한다. 미리 받는 사진과 화면의 사진은 같은 주소를 쓴다.
 */
/** 승인 카드처럼 열릴 때마다 사진을 새로 받아야 하는 화면의 요청 값 */
export const newPhotoAsk = () => Math.random().toString(36).slice(2, 12);
let ask = newPhotoAsk();
const listeners = new Set<() => void>();

/** 서버에 사진을 보낸 기록이 없다는 거절을 받았다: 화면의 사진을 새 주소로 다시 받는다. */
export function askPhotosAgain() {
  ask = newPhotoAsk();
  for (const listener of [...listeners]) listener();
}

/** 확인할 사진의 주소. 화면이 만든 그림(data:·blob:)은 그대로 둔다. */
export function photoToCheck(url: string, value = ask): string {
  if (!url || /^(data|blob):/.test(url)) return url;
  return `${url}${url.includes('?') ? '&' : '?'}ask=${value}`;
}

/** 지금의 요청 값. 바뀌면 화면이 사진 주소를 다시 만든다. */
export const usePhotoAsk = () =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => ask,
  );
