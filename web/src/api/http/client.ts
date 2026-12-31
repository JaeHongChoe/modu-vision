import { creationRequests } from '../useOnePress';
import type { EvaluationPending, JobResponse } from '../generated';
import { askPhotosAgain } from '../photoAsk';
import { record as R } from '../../messages.record';
import { errorReferences, friendlyMessage } from '../errors';
import { csrfHeaders, sessionCheck } from '../session';
import { ownSignIn, signInIsOwn } from '../ownSignIn';
import { reportStartCheck, START_CHECK_CODE } from '../startCheck';
import { common } from '../../messages';
import {
  AllowedFolderInUse,
  ApiError,
  ConfirmationRequired,
  type DesignationBlocker,
  GoodLabelWaiting,
  type EvaluationStage,
  WithdrawnCopiesRemain,
  type WithdrawnCopy,
} from '../types';

export type Fetch = typeof fetch;

export interface ClientOptions {
  /** 기본은 같은 출처의 /api/v2 (개발 서버가 /api를 백엔드로 넘긴다) */
  baseUrl?: string;
  fetch?: Fetch;
  /** 접수 여부를 알 수 없는 요청 뒤에 현재 보이는 목록과 작업 상태를 다시 읽는다. */
  refreshViews?: (path: string) => Promise<void>;
  /** 서버가 작업으로 넘긴 평가를 다시 묻는 간격 */
  pollMs?: number;
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

const stageOf = (stage: string | null | undefined): EvaluationStage =>
  stage === 'evaluating' ? 'evaluating' : 'waiting';

/** 202로 넘겨받은 작업이 끝날 때까지 조회한다. 실패하면 서버가 말한 이유로 ApiError를 던진다. */
export async function finished(
  read: (path: string) => Promise<JobResponse>,
  projectId: string,
  pending: EvaluationPending,
  pollMs: number,
  onWait?: (stage: EvaluationStage) => void,
): Promise<JobResponse> {
  onWait?.(stageOf(pending.stage));
  for (;;) {
    await sleep(pollMs);
    const job = await read(
      `/projects/${encodeURIComponent(projectId)}/jobs/${encodeURIComponent(pending.id)}`,
    );
    if (job.state === 'done' && job.result) return job;
    if (job.state === 'failed' || job.state === 'stopped') {
      const code = job.code ?? 'evaluation_failed';
      throw new ApiError(code, friendlyMessage(code, job.error ?? R.evaluationFailed));
    }
    onWait?.(stageOf(job.stage));
  }
}

export interface Settling {
  projectId?: string;
  pollMs?: number;
  onWait?: (stage: EvaluationStage) => void;
}

/** 하나도 가져오지 못해도 파일마다 건너뛴 이유가 다를 수 있다. */
export class SkippedUpload extends ApiError {
  constructor(
    code: string,
    message: string,
    readonly skipped: { name: string; reason: string; sourceIndex?: number }[],
  ) {
    super(code, message);
  }
}

function serverError(code: string, message: string, details?: Record<string, unknown>) {
  const text = friendlyMessage(code, message, details);
  const skipped = details?.skipped;
  if (
    (code === 'unsupported_depth' || code === 'multiple_frames') &&
    Array.isArray(skipped) &&
    skipped.length &&
    skipped.every(
      (row: unknown) =>
        row &&
        typeof row === 'object' &&
        'name' in row &&
        typeof row.name === 'string' &&
        'reason' in row &&
        typeof row.reason === 'string',
    )
  )
    return new SkippedUpload(code, text, skipped);
  if (code === 'allowed_folder_in_use' && details) {
    const strings = (value: unknown) =>
      Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
    const runs = Array.isArray(details.inspections) ? details.inspections : [];
    return new AllowedFolderInUse(
      text,
      strings(details.folders),
      runs
        .filter((run): run is Record<string, unknown> => !!run && typeof run === 'object')
        .map((run) => ({
          project: typeof run.project === 'string' ? run.project : '',
          watch: run.watch === true,
          ...(run.importing === true && { importing: true }),
          ...(run.copying === true && { copying: true }),
          folders: strings(run.folders),
        })),
    );
  }
  if (
    code === 'good_label_waiting' &&
    typeof details?.openRequests === 'number' &&
    typeof details.unsettledMisses === 'number'
  )
    return new GoodLabelWaiting(text, details.openRequests, details.unsettledMisses);
  if (
    (code === 'withdrawn_copies_remain' || code === 'withdrawn_copies_changed') &&
    Array.isArray(details?.items) &&
    typeof details.copies === 'string'
  )
    return new WithdrawnCopiesRemain(code, text, details.items as WithdrawnCopy[], details.copies);
  if (code === 'photo_not_shown') askPhotosAgain();
  const blocker = details?.designationBlocker as Partial<DesignationBlocker> | undefined;
  if (
    code === 'confirmation_required' &&
    blocker?.code === 'pretrained_required' &&
    typeof blocker.message === 'string' &&
    typeof blocker.howToRegister === 'string'
  )
    return new ConfirmationRequired(blocker as DesignationBlocker);
  return new ApiError(code, text, errorReferences(code, details));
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
      if (typeof b.message === 'string' && b.message.trim()) message = b.message;
      else if (typeof b.detail === 'string' && b.detail.trim()) message = b.detail;
      if (b.details && typeof b.details === 'object')
        details = b.details as Record<string, unknown>;
    }
  } catch {
    /* 본문이 JSON이 아니면 기본 문구 */
  }
  if (res.status === 507) code = 'disk_nearly_full';
  let error = serverError(code, message, details);
  if (!error.message.trim()) error = new ApiError(code, common.serverFailed, error.details);
  error.status = res.status;
  return error;
}

/** 파일 이름: Content-Disposition의 filename*를 먼저 읽는다 */
export function filenameOf(headers: Headers, fallback: string): string {
  const value = headers.get('content-disposition') ?? '';
  const star = /filename\*=UTF-8''([^;]+)/i.exec(value);
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1]);
    } catch {
      /* 그대로 둔다 */
    }
  }
  return /filename="([^"]+)"/i.exec(value)?.[1] ?? fallback;
}

export class Http {
  readonly admission: ReturnType<typeof creationRequests>;

  create<T>(subject: string, path: string, body?: unknown): Promise<T> {
    return this.admission(subject, path, body, (key) =>
      this.post<T>(path, body, { 'Idempotency-Key': key }),
    );
  }

  private readonly base: string;
  private readonly doFetch: Fetch;
  private readonly pollMs: number;
  readonly timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  constructor(options: ClientOptions = {}) {
    this.admission = creationRequests(options.refreshViews);
    this.base = options.baseUrl ?? '/api/v2';
    this.doFetch = options.fetch ?? ((...a) => fetch(...a));
    this.pollMs = options.pollMs ?? 1000;
  }

  url(path: string): string {
    return `${this.base}${path}`;
  }

  /** 작업 상태 조회 */
  readonly jobs = (path: string) => this.json<JobResponse>(path);

  /**
   * 조회 요청. 사진이 많은 모델의 평가가 아직 없으면 서버는 사진을 학습 당시 기록과 비교하고 평가하는 일을
   * 작업으로 넘긴다(202). 어느 화면의 조회든 작업이 끝난 뒤 다시 읽는다. 작업이 실패했을 때도 한 번 다시 읽는다:
   * 어느 사진이 달라졌는지는 그 응답에 있다. 같은 모델의 작업이 끝났는데도 다시 202이면 평가하지 못한 것으로 끝낸다.
   */
  private async send(path: string, init: RequestInit, how: Settling = {}): Promise<Response> {
    let res = await this.request(path, init);
    const ended = new Set<string | null | undefined>();
    let failure: ApiError | null = null;
    while (res.status === 202 && (init.method ?? 'GET') === 'GET') {
      const pending = (await res.json()) as EvaluationPending;
      if (failure) throw failure;
      if (ended.has(pending.modelId)) throw new ApiError('evaluation_failed', R.evaluationFailed);
      ended.add(pending.modelId);
      try {
        const read = async (job: string) =>
          (await (await this.request(job, init)).json()) as JobResponse;
        const projectId = how.projectId ?? pending.projectId;
        await finished(read, projectId, pending, how.pollMs ?? this.pollMs, how.onWait);
      } catch (e) {
        if (!(e instanceof ApiError)) throw e;
        failure = e;
      }
      res = await this.request(path, init);
    }
    return res;
  }

  private async request(path: string, init: RequestInit): Promise<Response> {
    let res: Response;
    const check = sessionCheck({ method: init.method, path });
    try {
      res = await this.doFetch(this.url(path), {
        ...init,
        headers: { 'X-Modu-Timezone': this.timeZone, ...init.headers, ...csrfHeaders() },
      });
      check(res.status, res.headers.get('X-Session-End'));
    } catch {
      throw new ApiError('unreachable', common.serverUnreachable);
    }
    if (!res.ok) {
      if (res.status === 503) {
        // 업그레이드 확인 중인 프로젝트: 어느 화면의 요청이든 머리글 안내가 진행 정도를 보인다.
        const body: unknown = await res
          .clone()
          .json()
          .catch(() => null);
        if (body && typeof body === 'object' && 'code' in body && body.code === START_CHECK_CODE)
          reportStartCheck(path, 'details' in body ? body.details : undefined);
      }
      throw await toApiError(res);
    }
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
  async blobWithHeaders(
    path: string,
    init: RequestInit = {},
  ): Promise<{ blob: Blob; headers: Headers }> {
    const res = await this.send(path, init);
    return { blob: await res.blob(), headers: res.headers };
  }

  /** 조회 결과가 작업이면 호출한 화면이 직접 진행 상황과 결과를 받는다. */
  async getOnce<T>(path: string): Promise<T> {
    return (await (await this.request(path, {})).json()) as T;
  }

  get<T>(path: string, signal?: AbortSignal): Promise<T> {
    return this.json<T>(path, signal ? { signal } : {});
  }

  /** 서버가 평가하는 동안 단계를 알리는 조회 */
  async settled<T>(path: string, how: Settling): Promise<T> {
    return (await (await this.send(path, {}, how)).json()) as T;
  }

  /** POST하고 응답 상태와 본문을 함께 받는다 (202로 작업을 넘겨받는 요청). */
  async postWithStatus<T>(
    path: string,
    body?: unknown,
    key?: string,
  ): Promise<{ status: number; data: T }> {
    const res = await this.send(path, {
      method: 'POST',
      headers: {
        ...(key ? { 'Idempotency-Key': key } : {}),
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: JSON.stringify(body),
    });
    return { status: res.status, data: (await res.json()) as T };
  }

  async *pages<T>(
    path: string,
    count: (page: T) => number,
    nextLimit: 100 | 500 = 100,
    signal?: AbortSignal,
    firstLimit = 100,
  ): AsyncGenerator<T> {
    const request = signal ? { signal } : {};
    const separator = path.includes('?') ? '&' : '?';
    const first = firstLimit === 100 ? path : path + separator + 'limit=' + firstLimit;
    let page = await this.json<T>(first, request);
    yield page;
    // 오늘 목록은 앞쪽 프로젝트의 열람 권한을 매번 다시 확인하므로 두 번째 쪽부터
    // 한 번에 더 읽습니다. 100개씩만 주는 서버에서도 실제 받은 수만큼 이동합니다.
    const limit = nextLimit === 100 ? '' : '&limit=' + nextLimit;
    let offset = 0;
    while (true) {
      const size = count(page);
      if (size !== 100 && size !== nextLimit && (offset > 0 || size !== firstLimit)) return;
      offset += size;
      const next = await this.json<T>(path + separator + 'offset=' + offset + limit, request);
      // An older server can ignore offset and return the same last page.
      if (JSON.stringify(next) === JSON.stringify(page)) return;
      page = next;
      yield page;
    }
  }

  async collection<T extends { items: unknown[] }>(
    path: string,
    nextLimit: 100 | 500 = 100,
  ): Promise<T> {
    let result: T | undefined;
    for await (const page of this.pages<T>(path, (p) => p.items.length, nextLimit)) {
      if (result) result.items.push(...page.items);
      else result = { ...page, items: [...page.items] };
    }
    return result!;
  }

  /** 본문과 함께 응답 머리글(ETag 등)을 받는다. */
  getWithHeaders<T>(path: string): Promise<{ data: T; headers: Headers }> {
    return this.jsonWithHeaders<T>(path);
  }

  async jsonWithHeaders<T>(
    path: string,
    init: RequestInit = {},
  ): Promise<{ data: T; headers: Headers }> {
    const res = await this.send(path, init);
    return { data: (await res.json()) as T, headers: res.headers };
  }

  post<T>(path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
    return this.json<T>(path, {
      method: 'POST',
      ...(body === undefined
        ? { headers }
        : {
            headers: { 'Content-Type': 'application/json', ...headers },
            body: JSON.stringify(body),
          }),
    });
  }

  async patchWithHeaders<T>(
    path: string,
    body: unknown,
    headers: Record<string, string> = {},
  ): Promise<{ data: T; headers: Headers }> {
    const res = await this.send(path, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify(body),
    });
    return { data: (await res.json()) as T, headers: res.headers };
  }

  async patch<T>(path: string, body: unknown, headers: Record<string, string> = {}): Promise<T> {
    return (await this.patchWithHeaders<T>(path, body, headers)).data;
  }

  delete<T>(path: string): Promise<T> {
    return this.json<T>(path, { method: 'DELETE' });
  }

  /** 본문 없이 204로 답하는 삭제 */
  /** 204로 답하는 POST */
  async postEmpty(
    path: string,
    body: unknown,
    headers: Record<string, string> = {},
  ): Promise<void> {
    await this.send(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify(body),
    });
  }

  async deleteEmpty(path: string, headers: Record<string, string> = {}): Promise<void> {
    await this.send(path, { method: 'DELETE', headers });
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
    // 예약과 전송 사이에도 다른 탭에서 로그인할 수 있다. 확인을 기다리는 사이에 다시 바뀌어도 보내지 않는다.
    if (!signInIsOwn() && (!(await ownSignIn()) || !signInIsOwn()))
      throw new ApiError('aborted', common.cancelled);
    if (signal?.aborted) throw new ApiError('aborted', common.cancelled);
    const url = this.url(path);
    return new Promise<T>((resolve, reject) => {
      const check = sessionCheck({ method: 'POST', path });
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
        check(xhr.status, xhr.getResponseHeader('X-Session-End'));
        let body: unknown = null;
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          /* JSON이 아님 */
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          if (body == null) reject(new ApiError('unreachable', common.serverUnreachable));
          else resolve(body as T);
        } else {
          const b = (body ?? {}) as {
            code?: string;
            message?: string;
            details?: Record<string, unknown>;
          };
          const code = xhr.status === 507 ? 'disk_nearly_full' : (b.code ?? `http-${xhr.status}`);
          reject(serverError(code, b.message ?? common.serverFailed, b.details));
        }
      };
      xhr.send(form);
    });
  }
}
