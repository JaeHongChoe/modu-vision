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
  draftKey,
  emptyDraft,
  loadDraft,
  readSlot,
  writeSlot,
  type DraftSlot,
  type ReadingDraft,
  type Unsent,
  type UnsentDraft,
} from '../../domain/reading';

/** 바꾼 뒤 이만큼 조용하면 서버에 저장한다 */
export const SAVE_DELAY_MS = 600;

/** 고르기를 기다리는 초안들. server는 화면의 내용과 다른 서버의 초안, others는 이 브라우저의 다른 창이 남긴 내용이다 */
export type DraftChoice = { server: ReadingDraft | null; others: ReadingDraft[] };

/**
 * kept가 false이면 화면의 내용이 이 브라우저에 없다. 서버가 받았다고 답할 때까지 화면을 떠나면 사라진다(Q14).
 * 서버에 저장된 상태(saved)에는 없다.
 */
export type DraftSync =
  | { state: 'loading'; kept?: boolean }
  /** 서버에 두지 못한다. again이면 서버를 읽지 못한 것이고, 아니면 서버가 받지 않는다 (팀 서버의 프로세스 토큰 등) */
  | { state: 'local'; at: number | null; kept: boolean; again: boolean }
  | { state: 'saving'; kept?: boolean }
  | { state: 'saved'; at: number | null; moved?: boolean; kept?: undefined }
  | { state: 'failed'; kept: boolean }
  /** 한 초안에 함께 둘 수 없는 내용이 있다. 사람이 고르기 전에는 어느 쪽도 버리지 않는다 */
  | ({ state: 'choose'; kept: boolean } & DraftChoice);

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

const newWriter = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

/**
 * 리더를 만들기 전의 영역·정답. 서버에 사람마다 프로젝트에 하나 두어 다시 불러오거나 다른 PC에서 열어도 이어서 쓴다.
 * 바꾸면 SAVE_DELAY_MS 뒤 서버에 저장하고(revision으로 다른 곳의 변경과 겹치지 않게), 이 브라우저에도 사본을 둔다.
 * 서버에 없고 이 브라우저에만 있던 본인의 초안은 처음 열 때 서버로 옮긴다. 팀에서는 사본을 계정마다 따로 둔다.
 * 그 사이에 다른 사람이 로그인했으면 보내지 않는다.
 *
 * 바꾼 내용은 서버가 받았다고 답할 때까지 이 브라우저에 ‘보내지 않음’으로 남는다(R577, R587).
 * 한 사람의 여러 창이 한 칸을 함께 쓰므로 창마다 자기 내용만 바꾸고 다른 창의 내용은 그대로 둔다(Q13).
 * 다시 열면 가장 최근의 것을 잇는다. 서버의 초안이 그 변경을 시작한 판이거나 이 브라우저가 저장했다고 서버가 답한 판이면
 * 이어서 저장하고, 아니거나(Q15) 다른 창의 내용이 남아 있으면 사람이 고른다.
 * 이 브라우저에 남기지 못했으면 서버가 답할 때까지 그렇게 알린다(R588, Q14).
 */
export function useDraft(projectId: string) {
  const api = useApi().site;
  const owner = useAccount()?.id;
  const [draft, setDraft] = useState<ReadingDraft>(() =>
    loadDraft(projectId, browserStorage(), owner),
  );
  const [sync, setSync] = useState<DraftSync>({ state: 'loading' });
  /** 이 화면이 칸에 남기는 내용의 표시 */
  const writer = useRef(newWriter());
  /** 다른 화면이 남긴 것을 이어받은 내용. 이 화면이 처음 남길 때 그 자리를 대신한다 */
  const adopted = useRef<string | null>(null);
  /** 화면의 내용이 시작한 서버 초안과, 그 앞에 보낸 내용 */
  const origin = useRef<Unsent>({});
  const loaded = useRef(false);
  /** 서버에 두지 못하는 동안의 상태. 서버를 읽었으면 null */
  const off = useRef<{ again: boolean } | null>(null);
  /** 서버가 받지 않은 화면의 내용 */
  const pending = useRef<ReadingDraft | null>(null);
  /** 보내고 답을 기다리는 내용 */
  const sending = useRef<ReadingDraft | null>(null);
  const kept = useRef(true);
  /** 고르기를 기다리는 동안의 서버 초안과 다른 창의 내용 */
  const question = useRef<{
    server: ReadingDraft | null;
    revision: string | null;
    others: UnsentDraft[];
  } | null>(null);
  const closed = useRef(false);
  const visit = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  const saveRef = useRef<() => void>(() => {});

  const slot = useCallback(() => readSlot(projectId, browserStorage(), owner), [projectId, owner]);

  /** 칸에 있는 이 화면의 내용 */
  const own = useCallback((): UnsentDraft | undefined => {
    const { unsent } = slot();
    return (
      unsent.find((e) => e.writer === writer.current) ??
      unsent.find((e) => keyOf(e.draft) === adopted.current)
    );
  }, [slot]);

  /** 먼저 닫힌 화면의 저장 답이 이 화면이 시작한 판을 바꾸어 적었을 수 있다(confirm) */
  const refresh = useCallback(() => {
    const mine = kept.current ? own() : undefined;
    if (mine?.revision !== undefined)
      origin.current = { revision: mine.revision, sent: mine.sent ?? origin.current.sent };
  }, [own]);

  const put = useCallback(
    (next: DraftSlot) => writeSlot(projectId, next, browserStorage(), owner),
    [projectId, owner],
  );

  /**
   * 서버가 받지 않은 내용은 표시와 함께, 받은 내용은 그 서버 초안과 함께 이 브라우저에 둔다.
   * 다른 창이 남긴 내용은 건드리지 않는다. drop은 사람이 고르지 않은 내용이다.
   */
  const store = useCallback(
    (d: ReadingDraft, unsent: boolean, drop: string[] = []) => {
      const gone = new Set([...drop, ...(adopted.current ? [adopted.current] : [])]);
      // 서버가 받은 것과 같은 내용은 더 남길 것이 없다
      if (!unsent) gone.add(keyOf(d));
      const rest = slot().unsent.filter(
        (e) => e.writer !== writer.current && !gone.has(keyOf(e.draft)),
      );
      kept.current = put(
        unsent
          ? { unsent: [{ ...origin.current, writer: writer.current, draft: d }, ...rest] }
          : { unsent: rest, copy: { draft: d, base: origin.current.revision } },
      );
      if (kept.current) adopted.current = null;
    },
    [slot, put],
  );

  /** 서버가 이 내용을 이 판으로 받았다고 답했다. 이 내용에서 이어진 변경은 이제 그 판에서 시작한 것이다 */
  const confirm = useCallback(
    (key: string, revision: string | null) => {
      const now = slot();
      let changed = false;
      const unsent = now.unsent.map((e) => {
        if (!e.sent?.includes(key)) return e;
        changed = true;
        return { ...e, revision, sent: e.sent.slice(e.sent.indexOf(key) + 1) };
      });
      if (changed) put({ ...now, unsent });
    },
    [slot, put],
  );

  const choice = useCallback((): DraftSync => {
    const { server = null, others = [] } = question.current ?? {};
    const mine = pending.current;
    return {
      state: 'choose',
      kept: kept.current,
      server: mine && server && keyOf(mine) !== keyOf(server) ? server : null,
      others: others.map((e) => e.draft),
    };
  }, []);

  const ask = useCallback(
    (server: ReadingDraft | null, revision: string | null, others: UnsentDraft[] = []) => {
      question.current = { server, revision, others };
      return choice();
    },
    [choice],
  );

  const save = useCallback(async () => {
    window.clearTimeout(timer.current);
    if (!api || !loaded.current || off.current || sending.current || question.current) return;
    const body = pending.current;
    if (!body) return;
    // 닫은 화면의 내용을 다른 화면이 이어받았으면 그 화면이 저장한다
    const taken = () => closed.current && kept.current && !own();
    if (taken()) return;
    pending.current = null;
    sending.current = body;
    let next: DraftSync | null = null;
    const key = keyOf(body);
    refresh();
    const start = origin.current;
    // 답을 받기 전에 문서가 사라질 수 있으므로 보내기 전에 표시한다. 답이 늦은 앞의 저장이 뒤에 닿을 수도 있다
    origin.current = {
      ...start,
      sent: [...(start.sent ?? []).filter((k) => k !== key), key].slice(-5),
    };
    store(body, true);
    setSync({ state: 'saving', kept: kept.current });
    try {
      if (!signInIsOwn(owner) && !(await ownSignIn(owner)))
        throw new Error('signed in as another person');
      const res = await api.putRegionDraft(projectId, start.revision ?? null, toServer(body));
      origin.current = { revision: res.revision };
      confirm(key, res.revision);
      next = { state: 'saved', at: Date.now() };
    } catch (e) {
      const conflict = e instanceof ApiError && e.code === 'revision_conflict';
      if (conflict || isUnknownOutcome(e)) {
        try {
          const res = await api.getRegionDraft(projectId);
          const d = res.draft ? fromServer(res.draft) : null;
          const more = pending.current;
          refresh();
          if (d && keyOf(d) === key && (!more || keyOf(more) === key)) {
            // 서버와 화면의 내용이 같다. 누가 저장했든 잃는 것이 없다
            pending.current = null;
            origin.current = { revision: res.revision };
            next = { state: 'saved', at: Date.now() };
          } else if (
            (conflict && !d) ||
            (res.revision !== start.revision && res.revision === origin.current.revision)
          ) {
            // 서버의 초안이 기한이 지나 지워졌거나, 이 브라우저가 저장했다고 서버가 답한 판이다. 그 위에 이어서 저장한다
            origin.current = { ...origin.current, revision: res.revision };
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
      sending.current = null;
    }
    if (!taken()) store(pending.current ?? body, pending.current !== null);
    if (next?.state === 'choose') next = choice();
    // 저장하는 동안 더 바뀌었으면 이어서 저장한다. 그때까지는 저장됐다고 하지 않는다
    const more = next && next.state !== 'choose' && pending.current;
    setSync(
      more
        ? { state: 'saving', kept: kept.current }
        : (next ?? { state: 'failed', kept: kept.current }),
    );
    if (more) timer.current = window.setTimeout(() => saveRef.current(), SAVE_DELAY_MS);
  }, [api, projectId, owner, own, refresh, store, confirm, ask, choice]);
  saveRef.current = () => void save();

  const load = useCallback(() => {
    const turn = ++visit.current;
    loaded.current = false;
    off.current = null;
    const now = slot();
    if (!pending.current) {
      // 저장하지 못한 본인의 변경이 있으면 그 표시와 함께 잇는다
      const last = now.unsent[0];
      if (last) {
        pending.current = last.draft;
        origin.current = { revision: last.revision, sent: last.sent };
        adopted.current = keyOf(last.draft);
        kept.current = true;
        setDraft(last.draft);
      } else origin.current = { revision: now.copy?.base };
    }
    if (!api) {
      off.current = { again: false };
      setSync({ state: 'local', at: null, kept: kept.current, again: false });
      return;
    }
    setSync({ state: 'loading', kept: kept.current });
    const move = () =>
      void save().then(() => setSync((s) => (s.state === 'saved' ? { ...s, moved: true } : s)));
    // 읽는 동안 다른 창이 새로 바꾼 것은 그 창이 저장한다. 읽기 전부터 남아 있던 것만 묻는다
    const before = new Set(now.unsent.map((e) => keyOf(e.draft)));
    api
      .getRegionDraft(projectId)
      .then((res) => {
        if (turn !== visit.current) return;
        loaded.current = true;
        refresh();
        const server = res.draft ? fromServer(res.draft) : null;
        const mine = pending.current;
        const same = mine && server && keyOf(mine) === keyOf(server);
        const conflict = mine && server && !same && origin.current.revision !== res.revision;
        const seen = new Set([mine, server].flatMap((d) => (d ? [keyOf(d)] : [])));
        const others = slot().unsent.filter((e) => {
          const key = keyOf(e.draft);
          if (e.writer === writer.current || !before.has(key) || seen.has(key)) return false;
          seen.add(key);
          return true;
        });
        if (server && (!mine || same)) {
          pending.current = null;
          origin.current = { revision: res.revision };
          setDraft(server);
          store(server, false);
        }
        if (conflict || others.length > 0) {
          setSync(ask(server, res.revision, others));
          return;
        }
        origin.current = { ...origin.current, revision: res.revision };
        if (!mine && !server) {
          const old = loadDraft(projectId, browserStorage(), owner);
          if (hasContent(old)) pending.current = old;
        }
        if (pending.current) move();
        else setSync({ state: 'saved', at: null });
      })
      .catch((e: unknown) => {
        if (turn !== visit.current) return;
        // 서버가 초안을 받지 않으면(권한·옛 서버) 이 브라우저에만 둔다
        const refused = e instanceof ApiError && REFUSED.includes(e.code);
        off.current = { again: !refused };
        setSync({ state: 'local', at: null, kept: kept.current, again: !refused });
      });
  }, [api, projectId, owner, save, slot, refresh, store, ask]);

  const leave = useCallback(() => {
    closed.current = true;
    visit.current++;
    window.clearTimeout(timer.current);
  }, []);

  useEffect(() => {
    closed.current = false;
    load();
    return leave;
  }, [load, leave]);

  // 화면을 떠나거나 창을 닫기 전에 남은 변경을 바로 보낸다
  useEffect(() => {
    const flush = () => saveRef.current();
    window.addEventListener('pagehide', flush);
    return () => {
      window.removeEventListener('pagehide', flush);
      flush();
    };
  }, []);

  // 두 창이 거의 같은 때에 남기면 나중 것이 앞의 것을 보지 못하고 덮을 수 있다. 화면의 내용이 칸에서 사라졌으면 다시 남긴다
  useEffect(() => {
    const check = (event: StorageEvent) => {
      if (event.key !== null && event.key !== draftKey(projectId, owner)) return;
      const mine = pending.current ?? sending.current;
      if (!mine) return;
      const { unsent, copy } = slot();
      const key = keyOf(mine);
      if ([...unsent, ...(copy ? [copy] : [])].some((e) => keyOf(e.draft) === key)) return;
      store(mine, true);
      setSync((s) => (s.state === 'saved' ? s : { ...s, kept: kept.current }));
    };
    window.addEventListener('storage', check);
    return () => window.removeEventListener('storage', check);
  }, [projectId, owner, slot, store]);

  /** automatic: 사람이 바꾼 것이 아니라 화면이 채운 기본값이다. 서버를 읽지 못한 동안에는 사람의 변경으로 남기지 않는다 */
  const update = useCallback(
    (
      patch: Partial<ReadingDraft> | ((d: ReadingDraft) => ReadingDraft),
      { automatic = false } = {},
    ) =>
      setDraft((d) => {
        const next = typeof patch === 'function' ? patch(d) : { ...d, ...patch };
        if (automatic && off.current && !pending.current) return next;
        refresh();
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
        else if (question.current) setSync(choice());
        else if (loaded.current) {
          setSync({ state: 'saving', kept: kept.current });
          timer.current = window.setTimeout(() => saveRef.current(), SAVE_DELAY_MS);
        } else setSync({ state: 'loading', kept: kept.current });
        return next;
      }),
    [refresh, store, choice],
  );

  /** 다시 저장한다. 서버를 읽지 못했으면 먼저 읽어 대조한다 */
  const retry = useCallback(() => {
    // 이 브라우저의 저장 공간이 다시 생겼을 수 있다
    if (!kept.current && pending.current) store(pending.current, true);
    if (off.current) load();
    else if (pending.current) saveRef.current();
  }, [load, store]);

  /** 고르지 않은 초안은 이때 지운다 */
  const choose = useCallback(
    (which: 'mine' | 'server') => {
      const asked = question.current;
      if (!asked || (which === 'server' && !asked.server)) return;
      question.current = null;
      origin.current = { revision: asked.revision };
      const drop = asked.others.map((e) => keyOf(e.draft));
      if (which === 'mine' && pending.current) {
        store(pending.current, true, drop);
        return saveRef.current();
      }
      pending.current = null;
      if (!asked.server) return;
      setDraft(asked.server);
      store(asked.server, false, drop);
      setSync({ state: 'saved', at: null });
    },
    [store],
  );

  /** 다른 창의 초안을 화면에 놓는다. 화면에 있던 내용이 그 자리에 남으므로 아무것도 지우지 않는다 */
  const view = useCallback(
    (index: number) => {
      const asked = question.current;
      const shown = asked?.others[index];
      if (!asked || !shown) return;
      const others = asked.others.filter((_, i) => i !== index);
      const mine = pending.current && {
        ...origin.current,
        writer: newWriter(),
        draft: pending.current,
      };
      const moved = new Set([shown, ...(mine ? [mine] : [])].map((e) => keyOf(e.draft)));
      const rest = slot().unsent.filter(
        (e) => e.writer !== writer.current && !moved.has(keyOf(e.draft)),
      );
      pending.current = shown.draft;
      origin.current = { revision: shown.revision, sent: shown.sent };
      adopted.current = null;
      kept.current = put({
        unsent: [{ ...shown, writer: writer.current }, ...(mine ? [mine] : []), ...rest],
      });
      setDraft(shown.draft);
      question.current = { ...asked, others: mine ? [...others, mine] : others };
      setSync(choice());
    },
    [slot, put, choice],
  );

  return [draft, update, { sync, retry, choose, view }] as const;
}
