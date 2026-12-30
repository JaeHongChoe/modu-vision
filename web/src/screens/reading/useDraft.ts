import { hashKey } from '@tanstack/react-query';
import { isUnknownOutcome } from '../../api/unknownOutcome';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, useApi } from '../../api';
import { ownSignIn, signInIsOwn } from '../../api/ownSignIn';
import { useAccount } from '../TeamSession';
import type { RegionDraftBody, RegionDraftState } from '../../api/reading';
import {
  browserStorage,
  cleanRule,
  emptyDraft,
  loadBase,
  loadDraft,
  loadUnsent,
  saveDraft,
  type ReadingDraft,
  type Unsent,
} from '../../domain/reading';

/** 바꾼 뒤 이만큼 조용하면 서버에 저장한다 */
export const SAVE_DELAY_MS = 600;

/** kept: 화면의 내용이 이 브라우저에 남아 있는가. 아니면 화면을 떠날 때 사라진다. */
export type DraftSync =
  | { state: 'loading' }
  /** 서버에 두지 못한다. again이면 서버를 읽지 못한 것이고, 아니면 서버가 받지 않는다 (팀 서버의 프로세스 토큰 등) */
  | { state: 'local'; at: number | null; kept: boolean; again: boolean }
  | { state: 'saving' }
  | { state: 'saved'; at: number | null; moved?: boolean }
  | { state: 'failed'; kept: boolean }
  /** 저장하지 못한 변경과 서버의 초안이 다르다. 사람이 고르기 전에는 어느 쪽도 버리지 않는다 */
  | { state: 'choose'; kept: boolean; server: ReadingDraft };

/** 서버가 받는 모양: 빈 규칙 칸은 보내지 않는다 (서버 규칙은 빈 글자를 받지 않는다) */
export function toServer(d: ReadingDraft): RegionDraftBody {
  return {
    referencePhotoId: d.referencePhotoId,
    regions: d.regions.map((r) => ({ id: r.id, box: r.box, rule: cleanRule(r.rule) })),
    answerRegionIds: d.answerRegionIds ?? null,
    checkAnswers: d.checkAnswers ?? false,
    calibration: d.calibration.filter((c) => c.texts.length > 0),
    detector: d.detector,
    recognizer: d.recognizer,
    enhanced: d.enhanced,
    automatic: d.automatic,
  };
}

export function fromServer(d: NonNullable<RegionDraftState['draft']>): ReadingDraft {
  const empty = emptyDraft();
  return {
    referencePhotoId: d.referencePhotoId ?? null,
    regions: (d.regions ?? []).map((r) => ({
      id: r.id,
      box: (r.box as ReadingDraft['regions'][number]['box']) ?? null,
      // 서버는 비운 칸을 null로 돌려준다
      rule: cleanRule(r.rule ?? {}),
    })),
    answerRegionIds: d.answerRegionIds,
    checkAnswers: d.checkAnswers,
    calibration: d.calibration ?? [],
    detector: d.detector ?? empty.detector,
    recognizer: d.recognizer ?? empty.recognizer,
    enhanced: d.enhanced ?? empty.enhanced,
    automatic: d.automatic ?? empty.automatic,
  };
}

/** 브라우저에만 있던 옛 초안에 옮길 내용이 있는가 */
const hasContent = (d: ReadingDraft) =>
  Boolean(d.referencePhotoId) || d.regions.length > 0 || d.calibration.length > 0;

/** 이 서버나 로그인으로는 초안을 두지 못한다. 다른 오류는 다시 읽어 볼 수 있다 */
const REFUSED = ['session_required', 'not_found', 'http-403', 'http-404'];

const keyOf = (d: ReadingDraft) => hashKey([toServer(d)]);

/**
 * 리더를 만들기 전의 영역·정답. 서버에 사람마다 프로젝트에 하나 두어 다시 불러오거나 다른 PC에서 열어도 이어서 쓴다.
 * 바꾸면 SAVE_DELAY_MS 뒤 서버에 저장하고(revision으로 다른 곳의 변경과 겹치지 않게), 이 브라우저에도 사본을 둔다.
 * 서버에 없고 이 브라우저에만 있던 본인의 초안은 처음 열 때 서버로 옮긴다. 팀에서는 사본을 계정마다 따로 둔다.
 * 그 사이에 다른 사람이 로그인했으면 보내지 않는다.
 *
 * 바꾼 내용은 서버가 받았다고 답할 때까지 사본에 ‘보내지 않음’으로 표시한다(R577, R587). 다시 열면
 * 서버의 초안이 그 변경을 시작한 것이거나 본인이 보낸 것이면 이어서 저장하고, 아니면 사람이 고른다.
 * 어디에도 없는 내용을 저장했다고 하지 않는다(R588).
 */
export function useDraft(projectId: string) {
  const api = useApi().site;
  const owner = useAccount()?.id;
  const [draft, setDraft] = useState<ReadingDraft>(() =>
    loadDraft(projectId, browserStorage(), owner),
  );
  const [sync, setSync] = useState<DraftSync>({ state: 'loading' });
  /** 화면의 내용이 시작한 서버 초안 */
  const origin = useRef<Unsent>({});
  const loaded = useRef(false);
  /** 서버에 두지 못하는 동안의 상태. 서버를 읽었으면 null */
  const off = useRef<{ again: boolean } | null>(null);
  /** 서버가 받지 않은 화면의 내용 */
  const pending = useRef<ReadingDraft | null>(null);
  const kept = useRef(true);
  const other = useRef<{ draft: ReadingDraft; revision: string | null } | null>(null);
  const inflight = useRef(false);
  const visit = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  const saveRef = useRef<() => void>(() => {});

  /** 서버가 받지 않은 내용은 표시와 함께, 받은 내용은 그 서버 초안과 함께 이 브라우저에 둔다 */
  const store = useCallback(
    (d: ReadingDraft, unsent: boolean) => {
      kept.current = unsent
        ? saveDraft(projectId, d, browserStorage(), owner, origin.current)
        : saveDraft(projectId, d, browserStorage(), owner, undefined, origin.current.revision);
    },
    [projectId, owner],
  );

  const ask = useCallback((server: ReadingDraft, revision: string | null): DraftSync => {
    other.current = { draft: server, revision };
    return { state: 'choose', kept: kept.current, server };
  }, []);

  const save = useCallback(async () => {
    window.clearTimeout(timer.current);
    if (!api || !loaded.current || off.current || inflight.current || other.current) return;
    const body = pending.current;
    if (!body) return;
    pending.current = null;
    inflight.current = true;
    setSync({ state: 'saving' });
    let next: DraftSync | null = null;
    const start = origin.current;
    // 답을 받기 전에 문서가 사라질 수 있으므로 보내기 전에 표시한다. 답이 늦은 앞의 저장이 뒤에 닿을 수도 있다
    origin.current = { ...start, sent: [...(start.sent ?? []), keyOf(body)].slice(-5) };
    store(body, true);
    try {
      if (!signInIsOwn(owner) && !(await ownSignIn(owner)))
        throw new Error('signed in as another person');
      const res = await api.putRegionDraft(projectId, start.revision ?? null, toServer(body));
      origin.current = { revision: res.revision };
      next = { state: 'saved', at: Date.now() };
    } catch (e) {
      const conflict = e instanceof ApiError && e.code === 'revision_conflict';
      const unknown = isUnknownOutcome(e);
      if (!unknown) origin.current = start;
      if (conflict || unknown) {
        try {
          const res = await api.getRegionDraft(projectId);
          const d = res.draft ? fromServer(res.draft) : emptyDraft();
          const found = res.draft ? keyOf(d) : null;
          if (found === keyOf(body)) {
            origin.current = { revision: res.revision };
            next = { state: 'saved', at: Date.now() };
          } else if (found !== null && origin.current.sent?.includes(found)) {
            // 앞서 보낸 본인의 내용이다. 그 위에 이어서 저장한다
            origin.current = { ...origin.current, revision: res.revision };
            pending.current ??= body;
            next = { state: 'saving' };
          } else if (conflict && !res.draft) {
            // 서버의 초안은 기한이 지나 지워졌다. 고를 것이 없다
            origin.current = { revision: res.revision };
            pending.current ??= body;
            next = { state: 'saving' };
          } else if (conflict || res.revision !== start.revision) {
            pending.current ??= body;
            next = ask(d, res.revision);
          }
        } catch {
          /* 서버를 읽지 못했다: 다시 저장할 때 대조한다 */
        }
      }
      if (!next) pending.current ??= body;
    } finally {
      inflight.current = false;
    }
    store(pending.current ?? body, pending.current !== null);
    if (next?.state === 'choose') next = { ...next, kept: kept.current };
    // 저장하는 동안 더 바뀌었으면 이어서 저장한다. 그때까지는 저장됐다고 하지 않는다
    const more = next && next.state !== 'choose' && pending.current;
    setSync(more ? { state: 'saving' } : (next ?? { state: 'failed', kept: kept.current }));
    if (more) timer.current = window.setTimeout(() => saveRef.current(), SAVE_DELAY_MS);
  }, [api, projectId, owner, store, ask]);
  saveRef.current = () => void save();

  const load = useCallback(() => {
    const turn = ++visit.current;
    loaded.current = false;
    off.current = null;
    setSync({ state: 'loading' });
    if (!api) {
      off.current = { again: false };
      setSync({ state: 'local', at: null, kept: true, again: false });
      return;
    }
    const move = () =>
      void save().then(() => setSync((s) => (s.state === 'saved' ? { ...s, moved: true } : s)));
    api
      .getRegionDraft(projectId)
      .then((res) => {
        if (turn !== visit.current) return;
        loaded.current = true;
        const mine = pending.current;
        const { revision, sent } = origin.current;
        const server = res.draft ? fromServer(res.draft) : null;
        if (mine && server && keyOf(mine) !== keyOf(server)) {
          if (revision === res.revision || sent?.includes(keyOf(server))) {
            // 이 서버 초안에서 시작했거나 본인이 보낸 초안이다. 사이에 바뀐 것이 없으므로 이어서 저장한다
            origin.current = { revision: res.revision, sent };
            move();
          } else setSync(ask(server, res.revision));
          return;
        }
        origin.current = { revision: res.revision };
        if (server) {
          pending.current = null;
          setDraft(server);
          store(server, false);
          setSync({ state: 'saved', at: null });
          return;
        }
        pending.current = mine ?? loadDraft(projectId, browserStorage(), owner);
        if (mine || hasContent(pending.current)) move();
        else {
          pending.current = null;
          setSync({ state: 'saved', at: null });
        }
      })
      .catch((e: unknown) => {
        if (turn !== visit.current) return;
        // 서버가 초안을 받지 않으면(권한·옛 서버) 이 브라우저에만 둔다
        const refused = e instanceof ApiError && REFUSED.includes(e.code);
        off.current = { again: !refused };
        setSync({ state: 'local', at: null, kept: kept.current, again: !refused });
      });
  }, [api, projectId, owner, save, store, ask]);

  const leave = useCallback(() => {
    visit.current++;
    window.clearTimeout(timer.current);
  }, []);

  useEffect(() => {
    // 저장하지 못한 본인의 변경이 있으면 그 표시와 함께 잇는다
    const unsent = loadUnsent(projectId, browserStorage(), owner);
    pending.current = unsent?.draft ?? null;
    origin.current = unsent
      ? { revision: unsent.revision, sent: unsent.sent }
      : { revision: loadBase(projectId, browserStorage(), owner) };
    other.current = null;
    kept.current = true;
    load();
    return leave;
  }, [projectId, owner, load, leave]);

  // 화면을 떠나거나 창을 닫기 전에 남은 변경을 바로 보낸다
  useEffect(() => {
    const flush = () => saveRef.current();
    window.addEventListener('pagehide', flush);
    return () => {
      window.removeEventListener('pagehide', flush);
      flush();
    };
  }, []);

  /** automatic: 사람이 바꾼 것이 아니라 화면이 채운 기본값이다. 서버를 읽지 못한 동안에는 사람의 변경으로 남기지 않는다 */
  const update = useCallback(
    (
      patch: Partial<ReadingDraft> | ((d: ReadingDraft) => ReadingDraft),
      { automatic = false } = {},
    ) =>
      setDraft((d) => {
        const next = typeof patch === 'function' ? patch(d) : { ...d, ...patch };
        if (automatic && off.current && !pending.current) return next;
        pending.current = next;
        store(next, true);
        window.clearTimeout(timer.current);
        const now = off.current;
        if (now)
          setSync({
            state: 'local',
            at: kept.current ? Date.now() : null,
            kept: kept.current,
            again: now.again,
          });
        else if (other.current)
          setSync({ state: 'choose', kept: kept.current, server: other.current.draft });
        else if (loaded.current) {
          setSync({ state: 'saving' });
          timer.current = window.setTimeout(() => saveRef.current(), SAVE_DELAY_MS);
        }
        return next;
      }),
    [store],
  );

  /** 다시 저장한다. 서버를 읽지 못했으면 먼저 읽어 대조한다 */
  const retry = useCallback(() => {
    if (off.current) load();
    else if (pending.current) saveRef.current();
  }, [load]);

  const choose = useCallback(
    (which: 'mine' | 'server') => {
      const server = other.current;
      if (!server) return;
      other.current = null;
      origin.current = { revision: server.revision };
      if (which === 'mine') return saveRef.current();
      pending.current = null;
      setDraft(server.draft);
      store(server.draft, false);
      setSync({ state: 'saved', at: null });
    },
    [store],
  );

  return [draft, update, { sync, retry, choose }] as const;
}
