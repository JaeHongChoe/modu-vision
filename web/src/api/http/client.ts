import { friendlyMessage } from '../errors';
import { checkSession, csrfHeaders } from '../session';
import { common } from '../../messages';
import { ApiError } from '../types';

export type Fetch = typeof fetch;

export interface ClientOptions {
  /** 기본은 같은 출처의 /api/v2 (개발 서버가 /api를 백엔드로 넘긴다) */
  baseUrl?: string;
  fetch?: Fetch;
}

/** 서버의 {code, message} 오류를 ApiError로 바꾼다. 서버가 아예 안 닿으면 그것도 ApiError. */
export async function toApiError(res: Response): Promise<ApiError> {
  let code = `http-${res.status}`;
  let message: string = common.serverFailed;
  let details: Record<string, unknown> | undefined;
  try {
    const body: unknown = await res.json();
    if (body && typeof body === 'object') {
      const b = body as { code?: unknown; message?: unknown; detail?: unknown; details?: unknown };
      if (typeof b.code === 'string') code = b.code;
      if (typeof b.message === 'string') message = b.message;
      else if (typeof b.detail === 'string') message = b.detail;
      if (b.details && typeof b.details === 'object')
        details = b.details as Record<string, unknown>;
    }
  } catch {
    /* 본문이 JSON이 아니면 기본 문구 */
  }
  return new ApiError(code, friendlyMessage(code, message, details));
}

export class Http {
  private readonly base: string;
  private readonly doFetch: Fetch;

  constructor(options: ClientOptions = {}) {
    this.base = options.baseUrl ?? '/api/v2';
    this.doFetch = options.fetch ?? ((...a) => fetch(...a));
  }

  url(path: string): string {
    return `${this.base}${path}`;
  }

  private async send(path: string, init: RequestInit): Promise<Response> {
    let res: Response;
    try {
      res = await this.doFetch(this.url(path), {
        ...init,
        headers: { ...init.headers, ...csrfHeaders() },
      });
      checkSession(res.status);
    } catch {
      throw new ApiError('unreachable', common.serverUnreachable);
    }
    if (!res.ok) throw await toApiError(res);
    return res;
  }

  async json<T>(path: string, init: RequestInit = {}): Promise<T> {
    const res = await this.send(path, init);
    return (await res.json()) as T;
  }

  /** 파일을 통째로 받는다 (취소하면 ApiError('aborted')). */
  async blob(path: string, signal?: AbortSignal): Promise<Blob> {
    try {
      const res = await this.send(path, signal ? { signal } : {});
      return await res.blob();
    } catch (e) {
      if (signal?.aborted) throw new ApiError('aborted', common.cancelled);
      throw e;
    }
  }

  /** 파일과 응답 머리글(X-Next-Cursor 등)을 함께 받는다. */
  async blobWithHeaders(path: string): Promise<{ blob: Blob; headers: Headers }> {
    const res = await this.send(path, {});
    return { blob: await res.blob(), headers: res.headers };
  }

  get<T>(path: string): Promise<T> {
    return this.json<T>(path);
  }

  /** POST하고 응답 상태와 본문을 함께 받는다 (202로 작업을 넘겨받는 요청). */
  async postWithStatus<T>(path: string, body?: unknown): Promise<{ status: number; data: T }> {
    const res = await this.send(path, {
      method: 'POST',
      ...(body === undefined
        ? {}
        : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    });
    return { status: res.status, data: (await res.json()) as T };
  }

  async *pages<T>(path: string, count: (page: T) => number): AsyncGenerator<T> {
    let page = await this.get<T>(path);
    yield page;
    const separator = path.includes('?') ? '&' : '?';
    for (let offset = 100; count(page) === 100; offset += 100) {
      const next = await this.get<T>(path + separator + 'offset=' + offset);
      // An older server can ignore offset and return the same last page.
      if (JSON.stringify(next) === JSON.stringify(page)) return;
      page = next;
      yield page;
    }
  }

  async collection<T extends { items: unknown[] }>(path: string): Promise<T> {
    let result: T | undefined;
    for await (const page of this.pages<T>(path, (p) => p.items.length)) {
      if (result) result.items.push(...page.items);
      else result = { ...page, items: [...page.items] };
    }
    return result!;
  }

  /** 본문과 함께 응답 머리글(ETag 등)을 받는다. */
  async getWithHeaders<T>(path: string): Promise<{ data: T; headers: Headers }> {
    const res = await this.send(path, {});
    return { data: (await res.json()) as T, headers: res.headers };
  }

  post<T>(path: string, body?: unknown): Promise<T> {
    return this.json<T>(path, {
      method: 'POST',
      ...(body === undefined
        ? {}
        : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    });
  }

  patch<T>(path: string, body: unknown, headers: Record<string, string> = {}): Promise<T> {
    return this.json<T>(path, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify(body),
    });
  }

  delete<T>(path: string): Promise<T> {
    return this.json<T>(path, { method: 'DELETE' });
  }

  /** 본문 없이 204로 답하는 삭제 */
  async deleteEmpty(path: string): Promise<void> {
    await this.send(path, { method: 'DELETE' });
  }

  postForm<T>(path: string, form: FormData, headers?: Record<string, string>): Promise<T> {
    return this.json<T>(path, { method: 'POST', body: form, ...(headers ? { headers } : {}) });
  }

  /** 파일을 올리고 파일과 응답 머리글을 받는다 (PNG 응답 등). */
  async postFormWithHeaders(
    path: string,
    form: FormData,
  ): Promise<{ blob: Blob; headers: Headers }> {
    const res = await this.send(path, { method: 'POST', body: form });
    return { blob: await res.blob(), headers: res.headers };
  }

  /** 브라우저에서는 XHR로 올려 업로드 진행률을 받는다. 그 밖의 환경(시험)은 fetch. */
  async postFormWithProgress<T>(
    path: string,
    form: FormData,
    onProgress: (loaded: number, total: number) => void,
    headers?: Record<string, string>,
    signal?: AbortSignal,
  ): Promise<T> {
    if (signal?.aborted) throw new ApiError('aborted', common.cancelled);
    if (typeof XMLHttpRequest === 'undefined')
      return this.json<T>(path, {
        method: 'POST',
        body: form,
        ...(headers ? { headers } : {}),
        ...(signal ? { signal } : {}),
      }).catch((e: unknown) => {
        if (signal?.aborted) throw new ApiError('aborted', common.cancelled);
        throw e;
      });
    const url = this.url(path);
    return new Promise<T>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const onAbort = () => xhr.abort();
      signal?.addEventListener('abort', onAbort, { once: true });
      xhr.onloadend = () => signal?.removeEventListener('abort', onAbort);
      xhr.onabort = () => reject(new ApiError('aborted', common.cancelled));
      xhr.open('POST', url);
      for (const [k, v] of Object.entries({ ...headers, ...csrfHeaders() }))
        xhr.setRequestHeader(k, v);
      xhr.responseType = 'text';
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable && e.total > 0) onProgress(e.loaded, e.total);
      };
      xhr.onerror = () => reject(new ApiError('unreachable', common.serverUnreachable));
      xhr.onload = () => {
        checkSession(xhr.status);
        let body: unknown = null;
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          /* JSON이 아님 */
        }
        if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
        else {
          const b = (body ?? {}) as {
            code?: string;
            message?: string;
            details?: Record<string, unknown>;
          };
          const code = b.code ?? `http-${xhr.status}`;
          reject(
            new ApiError(code, friendlyMessage(code, b.message ?? common.serverFailed, b.details)),
          );
        }
      };
      xhr.send(form);
    });
  }
}
