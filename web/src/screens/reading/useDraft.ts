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
  loadDraft,
  loadUnsent,
  saveDraft,
  type ReadingDraft,
} from '../../domain/reading';

/** 바꾼 뒤 이만큼 조용하면 서버에 저장한다 */
export const SAVE_DELAY_MS = 600;

export type DraftSync =
  | { state: 'loading' }
  /** 서버가 초안을 받지 않는다 (팀 서버의 프로세스 토큰 등): 이 브라우저에만 둔다 */
  | { state: 'local'; at: number | null }
  | { state: 'saving' }
  | { state: 'saved'; at: number | null; moved?: boolean }
  | { state: 'failed' }
  | { state: 'conflict' };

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

/**
 * 리더를 만들기 전의 영역·정답. 서버에 사람마다 프로젝트에 하나 두어 다시 불러오거나 다른 PC에서 열어도 이어서 쓴다.
 * 바꾸면 SAVE_DELAY_MS 뒤 서버에 저장하고(revision으로 다른 곳의 변경과 겹치지 않게), 이 브라우저에도 사본을 둔다.
 * 서버에 없고 이 브라우저에만 있던 본인의 초안은 처음 열 때 서버로 옮긴다. 팀에서는 사본을 계정마다 따로 둔다.
 * 그 사이에 다른 사람이 로그인했으면 보내지 않는다. 사본에 표시해 두었다가, 본인이 다시 열고 서버의 초안이 그대로이면 이어서 저장한다.
 */
export function useDraft(projectId: string) {
  const api = useApi().site;
  const owner = useAccount()?.id;
  const [draft, setDraft] = useState<ReadingDraft>(() =>
    loadDraft(projectId, browserStorage(), owner),
  );
  // 첫 변경이 사본을 덮기 전에 읽어 둔다
  const [kept] = useState(() => loadUnsent(projectId, browserStorage(), owner));
  const [sync, setSync] = useState<DraftSync>({ state: 'loading' });
  const revision = useRef<string | null>(null);
  const loaded = useRef(false);
  const serverOff = useRef(false);
  const pending = useRef<ReadingDraft | null>(null);
  const unanswered = useRef<ReadingDraft | null>(null);
  const inflight = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  const saveRef = useRef<() => void>(() => {});

  const save = useCallback(async () => {
    window.clearTimeout(timer.current);
    if (!api || !loaded.current || serverOff.current || inflight.current) return;
    const body = pending.current;
    if (!body) return;
    pending.current = null;
    inflight.current = true;
    setSync({ state: 'saving' });
    let next: DraftSync = { state: 'failed' };
    // 답을 받기 전에 문서가 사라질 수 있으므로 보내기 전에 표시한다
    saveDraft(projectId, body, browserStorage(), owner, { revision: revision.current });
    try {
      if (!signInIsOwn(owner) && !(await ownSignIn(owner)))
        throw new Error('signed in as another person');
      const res = await api.putRegionDraft(projectId, revision.current, toServer(body));
      unanswered.current = null;
      revision.current = res.revision;
      if (!pending.current) saveDraft(projectId, body, browserStorage(), owner);
      next = { state: 'saved', at: Date.now() };
    } catch (e) {
      const prior = unanswered.current;
      const conflict = e instanceof ApiError && e.code === 'revision_conflict';
      if (isUnknownOutcome(e)) unanswered.current = body;
      if (conflict || isUnknownOutcome(e)) {
        try {
          const res = await api.getRegionDraft(projectId);
          const d = res.draft ? fromServer(res.draft) : emptyDraft();
          const matches = (attempt: ReadingDraft) =>
            hashKey([toServer(d)]) === hashKey([toServer(attempt)]);
          if (res.draft && (matches(body) || (prior && matches(prior)))) {
            revision.current = res.revision;
            unanswered.current = null;
            if (!matches(body)) pending.current ??= body;
            saveDraft(
              projectId,
              pending.current ?? d,
              browserStorage(),
              owner,
              pending.current ? { revision: res.revision } : undefined,
            );
            next = { state: 'saved', at: Date.now() };
          } else if (conflict || res.revision !== revision.current) {
            revision.current = res.revision;
            pending.current = unanswered.current = null;
            setDraft(d);
            saveDraft(projectId, d, browserStorage(), owner);
            next = { state: 'conflict' };
          } else pending.current ??= body;
        } catch {
          pending.current = pending.current ?? body;
        }
      } else {
        pending.current = pending.current ?? body;
      }
    } finally {
      inflight.current = false;
    }
    setSync(next);
    // 저장하는 동안 더 바뀌었으면 이어서 저장한다
    if (next.state === 'saved' && pending.current)
      timer.current = window.setTimeout(() => saveRef.current(), SAVE_DELAY_MS);
  }, [api, projectId, owner]);
  saveRef.current = () => void save();

  useEffect(() => {
    let live = true;
    loaded.current = false;
    serverOff.current = false;
    revision.current = null;
    setSync({ state: 'loading' });
    if (!api) {
      serverOff.current = true;
      setSync({ state: 'local', at: null });
      return;
    }
    api
      .getRegionDraft(projectId)
      .then((res) => {
        if (!live) return;
        revision.current = res.revision;
        loaded.current = true;
        if (res.draft && kept && kept.revision === res.revision) {
          // 이 서버 초안에서 시작했는데 저장하지 못한 본인의 변경이다. 사이에 바뀐 것이 없으므로 이어서 저장한다.
          setDraft(kept.draft);
          pending.current = kept.draft;
          void save().then(() => setSync((s) => (s.state === 'saved' ? { ...s, moved: true } : s)));
          return;
        }
        if (res.draft) {
          // 서버 초안이 이긴다. 불러오기 전의 변경(이 브라우저의 사본 위에서 한 것)은 서버 초안을 덮지 않는다.
          // 다른 PC에서 열면 이 브라우저의 사본은 비어 있거나 낡았다.
          pending.current = null;
          const d = fromServer(res.draft);
          setDraft(d);
          saveDraft(projectId, d, browserStorage(), owner);
          setSync({ state: 'saved', at: null });
          return;
        }
        if (pending.current) {
          // 서버에 초안이 없고 불러오기 전에 바꾼 것이 있으면 그것을 저장한다
          saveRef.current();
          return;
        }
        const local = loadDraft(projectId, browserStorage(), owner);
        if (hasContent(local)) {
          pending.current = local;
          void save().then(() => setSync((s) => (s.state === 'saved' ? { ...s, moved: true } : s)));
        } else setSync({ state: 'saved', at: null });
      })
      .catch(() => {
        if (!live) return;
        // 서버가 초안을 받지 않으면(권한·옛 서버) 이 브라우저에만 둔다
        serverOff.current = true;
        setSync({ state: 'local', at: null });
      });
    return () => {
      live = false;
      window.clearTimeout(timer.current);
    };
  }, [api, projectId, owner, kept, save]);

  // 화면을 떠나거나 창을 닫기 전에 남은 변경을 바로 보낸다
  useEffect(() => {
    const flush = () => saveRef.current();
    window.addEventListener('pagehide', flush);
    return () => {
      window.removeEventListener('pagehide', flush);
      flush();
    };
  }, []);

  const update = useCallback(
    (patch: Partial<ReadingDraft> | ((d: ReadingDraft) => ReadingDraft)) =>
      setDraft((d) => {
        const next = typeof patch === 'function' ? patch(d) : { ...d, ...patch };
        saveDraft(projectId, next, browserStorage(), owner);
        pending.current = next;
        window.clearTimeout(timer.current);
        if (serverOff.current) setSync({ state: 'local', at: Date.now() });
        else timer.current = window.setTimeout(() => saveRef.current(), SAVE_DELAY_MS);
        return next;
      }),
    [projectId, owner],
  );

  const retry = useCallback(() => {
    if (pending.current) saveRef.current();
  }, []);

  return [draft, update, { sync, retry }] as const;
}
