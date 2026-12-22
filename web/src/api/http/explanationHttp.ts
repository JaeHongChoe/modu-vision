import { common } from '../../messages';
import { explanation as X } from '../../messages.explanation';
import { ApiError, type Explanation } from '../types';
import type { Http } from './client';

/** 다른 사람이 지도를 만드는 동안 다시 청하는 횟수와 간격 (합쳐 약 6초) */
const TRIES = 12;
const PAUSE = 500;

/** 요청 하나의 한도. 서버의 계산 한도는 길어야 30초이므로, 이보다 늦으면 답이 오지 않는 것으로 본다. */
const LIMIT = 40_000;

/** 화면이 떠났거나(signal) 한도를 넘으면 기다리기를 끝낸다. 요청이 취소에 답하지 않아도 줄은 이어진다. */
function limited<T>(
  signal: AbortSignal | undefined,
  limit: number,
  work: (signal: AbortSignal) => Promise<T>,
): Promise<T> {
  const request = new AbortController();
  return new Promise<T>((resolve, reject) => {
    const clear = () => {
      clearTimeout(timer);
      signal?.removeEventListener('abort', cancel);
    };
    const stop = (error: ApiError) => {
      clear();
      reject(error);
      request.abort();
    };
    const cancel = () => stop(new ApiError('aborted', common.cancelled));
    const timer = setTimeout(() => stop(new ApiError('timeout', X.requestSlow)), limit);
    if (signal?.aborted) return cancel();
    signal?.addEventListener('abort', cancel);
    work(request.signal).then(
      (value) => {
        clear();
        resolve(value);
      },
      (error: unknown) => {
        clear();
        reject(error);
      },
    );
  });
}

const later = (ms: number, signal?: AbortSignal) =>
  limited(signal, ms + LIMIT, () => new Promise<void>((done) => setTimeout(done, ms)));

async function dataUrl(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000)
    text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return `data:image/png;base64,${btoa(text)}`;
}

/**
 * 모델이 본 곳을 묻는다. 서버는 지도를 한 번에 한 건만 처리하고 겹친 요청은 바로 거절하므로,
 * 이 화면의 요청은 한 줄로 세우고 그림까지 한 차례에 받는다. 다른 사람과 겹치면 잠시 뒤 다시 청한다.
 * 가장 나중에 청한 것(지금 보는 사진)을 먼저 처리한다. 닫은 사진과 떠난 프로젝트의 요청은 보내지 않는다.
 */
export function httpExplanation(http: Http) {
  const waiting: (() => Promise<void>)[] = [];
  let running = false;

  const run = async () => {
    if (running) return;
    running = true;
    try {
      for (let next = waiting.pop(); next; next = waiting.pop()) await next();
    } finally {
      running = false;
    }
  };

  const read = async (path: string, signal?: AbortSignal): Promise<Explanation> => {
    for (let attempt = 1; ; attempt += 1) {
      const last = attempt === TRIES;
      const status = await limited(signal, LIMIT, (s) => http.get<Explanation>(path, s));
      if (status.available && status.mapUrl) {
        try {
          // 그림도 상태가 말한 사진의 것이어야 한다. 그 사이 사진이 바뀌었으면 서버가 거절하고, 다시 물어 이유를 받는다.
          const address =
            status.mapUrl.replace(/^\/api\/v2(?=\/)/, '') +
            (status.photoContent ? `?content=${status.photoContent}` : '');
          const picture = await limited(signal, LIMIT, (s) => http.blob(address, s));
          return { ...status, mapUrl: await dataUrl(picture) };
        } catch (e) {
          // 상태와 그림 사이에 다른 요청이 끼어들었다. 그 밖의 거절은 다시 물어 이유를 받는다.
          if (last || !(e instanceof ApiError) || e.code !== 'explanation_unavailable') throw e;
        }
      } else if (last || status.reasonCode !== 'busy') return status;
      await later(PAUSE, signal);
    }
  };

  return (url: string, signal?: AbortSignal) =>
    new Promise<Explanation>((resolve, reject) => {
      waiting.push(() => read(url.replace(/^\/api\/v2(?=\/)/, ''), signal).then(resolve, reject));
      void run();
    });
}
