import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from '../../api';
import { settleDecision } from '../../api/hooks';
import { ApiError } from '../../api/types';
import type { QueueItem } from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { useToast } from '../../components/Toast';
import { claim as C } from '../../messages.access';
import { secondCheck as M } from '../../messages.inspect';
import { reviewFlow as RF } from '../../messages.review';
import { usePersonName } from '../TeamSession';
import { firstDecision, target } from './TodayQueue';
import { confirmButtonHandlers, useConfirmGuard } from '../inspection/useConfirmGate';
import type { ConfirmToken } from '../inspection/confirmGate';
import { shownFor } from '../../api/inspection';

/** 동의·다른 의견, 또는 첫 확인자의 의견을 표시하지 않는 확인에서 직접 고른 합격·불합격 */
type Choice = 'agree' | 'disagree' | 'OK' | 'NG';

/** 검사 사진의 두 사람 확인인가 (사진·이름표의 두 사람 확인은 다른 화면이다) */
export const isInspectionCheck = (item: QueueItem | undefined): item is QueueItem =>
  item?.kind === 'second' && item.source === 'inspection';

/** 실제·비운영 검사를 함께 세고, 이전 서버의 묶지 않은 응답도 지원합니다. */
export const checkCount = (items: readonly QueueItem[]) =>
  items.reduce((sum, item) => sum + (isInspectionCheck(item) ? (item.group?.total ?? 1) : 0), 0);

/** 같은 프로젝트에서 이어서 볼 다음 두 사람 확인: 이미 맡은 것부터, 그다음 아무도 맡지 않은 것 */
export function nextCheck(items: readonly QueueItem[], done: string): QueueItem | undefined {
  const open = items.filter((i) => isInspectionCheck(i) && i.id !== done);
  return open.find((i) => i.claimedBy) ?? open.find((i) => !i.claimedBy);
}

/**
 * 한 장씩 확인 화면 옆 칸에 두는 두 사람 확인. 동의(A)·다른 의견(D)을 기록하면 같은 프로젝트의 다음 두 사람 확인을
 * 맡아 바로 연다 (첫 화면으로 돌아가지 않는다). 남은 것이 없으면 그때 오늘로 돌아간다.
 */
export function SecondInspectionCheck({ projectId, item }: { projectId: string; item: QueueItem }) {
  const api = useApi();
  const access = api.projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const person = usePersonName();
  const noteId = useId();
  const [note, setNote] = useState('');
  /** 이번에 이어서 확인한 장수 (다음 사진으로 넘어갈 때 화면 상태로 넘긴다) */
  const checked = (useLocation().state as { checked?: number } | null)?.checked ?? 0;
  // 오늘의 '불합격 두 번째 확인'에서 시작했으면 그 목록만 이어 간다.
  const rejects = item.confirmsReject === true;
  const key = ['review-queue', projectId, rejects ? 'rejects' : 'second'];
  const loadChecks = async (): Promise<{ items: QueueItem[] }> => {
    if (!rejects)
      return access!.queue(projectId, { kind: 'second', source: 'inspection', summary: true });
    const list = (await access!.today([projectId])).groups[projectId];
    if (!list) throw new Error(M.stale);
    return { items: list.filter((one) => one.confirmsReject) };
  };
  const sending = useRef(false);
  // 한 장씩 확인 화면의 확정 보호를 함께 쓴다: 사진이 다 그려져 0.4초 보인 뒤, 키를 뗀 뒤의 누름만 받는다.
  const guard = useConfirmGuard();
  const photo = guard?.photo ?? null;
  const queue = useQuery({
    queryKey: key,
    queryFn: loadChecks,
    enabled: Boolean(access),
    staleTime: 30_000,
    refetchInterval: 30_000,
  });
  const left = queue.data && !queue.isError ? checkCount(queue.data.items) : undefined;
  const release = useMutation({
    mutationFn: () => access!.act(projectId, { item: item.id, action: 'release' }),
    onSuccess: () => navigate('/'),
    onSettled: () => void cache.invalidateQueries({ queryKey: ['review-queue', projectId] }),
  });
  // 현재 사진의 저장과 다음 사진 맡기를 분리합니다. 저장한 뒤 연결이 끊겨도 다시 쓰지 않습니다.
  const advance = useMutation({
    mutationFn: async () => {
      // 처음 읽은 목록을 다 써도 그사이 새 확정이나 재확정이 들어올 수 있습니다.
      let list = await loadChecks();
      let next = nextCheck(list.items, item.id);
      if (next && !next.claimedBy) {
        try {
          await access!.act(projectId, { item: next.id, action: 'claim' });
        } catch (error) {
          if (
            !(error instanceof ApiError) ||
            !['claimed', 'not_found', 'invalid_review'].includes(error.code)
          )
            throw error;
          list = await loadChecks();
          next = nextCheck(list.items, item.id);
          if (next && !next.claimedBy)
            await access!.act(projectId, { item: next.id, action: 'claim' });
        }
      }
      await cache.cancelQueries({ queryKey: key, exact: true });
      cache.setQueryData(key, list);
      return next;
    },
    onSuccess: (next) => {
      const to = next ? target(projectId, next) : null;
      if (next && to) {
        setNote('');
        navigate(to.path, { replace: true, state: { ...to.state, checked: checked + 1 } });
      } else {
        void cache.invalidateQueries({ queryKey: ['review-queue'] });
        toast(M.done(checked + 1));
        navigate('/');
      }
    },
  });
  // 첫 확인자의 이름과 의견을 표시하지 않는 확인: 서버가 보내지 않고, 두 번째 사람이 고른 판정과 비교해 기록한다.
  const blind = item.blind === true;
  const save = useMutation({
    mutationFn: ({ choice, visibleMs }: { choice: Choice; visibleMs?: number }) =>
      access!.act(
        projectId,
        choice === 'OK' || choice === 'NG'
          ? { item: item.id, action: 'decide', verdict: choice, note, visibleMs }
          : { item: item.id, action: choice, note, visibleMs },
      ),
    onSuccess: () => {
      if (item.run) settleDecision(cache, projectId, item.run, undefined);
    },
    onError: (error) => {
      if (
        !(error instanceof ApiError) ||
        !['not_found', 'invalid_review', 'claimed'].includes(error.code)
      )
        return;
      void cache.invalidateQueries({ queryKey: ['review-queue'] });
      toast(M.stale);
      navigate('/', { replace: true });
    },
  });
  const act = useCallback(
    (choice: Choice, token: ConfirmToken) => {
      if ((!blind && !item.decision) || sending.current || release.isPending) return;
      sending.current = true;
      save.mutate(
        { choice, visibleMs: shownFor(token.visibleMs) },
        {
          onSuccess: () => advance.mutate(),
          onError: () => {
            sending.current = false;
          },
        },
      );
    },
    [blind, item.decision, save, release.isPending, advance],
  );
  useEffect(() => {
    if (save.isSuccess) return;
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (
        t instanceof HTMLInputElement ||
        t instanceof HTMLTextAreaElement ||
        t instanceof HTMLSelectElement ||
        e.altKey ||
        e.ctrlKey ||
        e.metaKey
      )
        return;
      if (document.querySelector('[role="alertdialog"], [role="dialog"]')) return;
      const key = e.key.toLowerCase();
      const choice: Choice | null = blind
        ? key === 'p'
          ? 'OK'
          : key === 'f'
            ? 'NG'
            : null
        : key === 'a'
          ? 'agree'
          : key === 'd'
            ? 'disagree'
            : null;
      if (choice === null) return;
      e.preventDefault();
      const token = guard && photo !== null ? guard.press(e, photo) : null;
      if (token) act(choice, token);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [act, blind, save.isSuccess, guard, photo]);
  if (!access) return null;
  if (save.isSuccess)
    return (
      <div className="stack">
        <strong>{M.heading}</strong>
        {advance.isError ? (
          <>
            <p role="alert">{M.nextFailed(save.variables.choice)}</p>
            <Button variant="primary" onClick={() => advance.mutate()}>
              {M.retryNext}
            </Button>
          </>
        ) : (
          <p role="status">{M.opening}</p>
        )}
      </div>
    );
  const decision = blind ? '' : firstDecision(item);
  const choices: readonly { choice: Choice; label: string; key: string; primary: boolean }[] = blind
    ? [
        { choice: 'OK', label: M.blind.pass, key: M.blind.passKey, primary: false },
        { choice: 'NG', label: M.blind.reject, key: M.blind.rejectKey, primary: false },
      ]
    : [
        { choice: 'agree', label: M.agree, key: M.agreeKey, primary: true },
        { choice: 'disagree', label: M.disagree, key: M.disagreeKey, primary: false },
      ];
  return (
    <div className="stack">
      <p className="row between">
        <strong>{M.heading}</strong>
        {left !== undefined && left > 0 && (
          <span className="small muted" aria-label={M.positionLabel} aria-live="polite">
            {M.position(checked + 1, left)}
          </span>
        )}
      </p>
      {blind ? (
        <p className="small">{M.blind.first}</p>
      ) : (
        item.firstReviewer && (
          <p className="small">{M.first(person(item.firstReviewer), decision)}</p>
        )
      )}
      <p>{blind ? M.blind.question : M.question}</p>
      <div className="field">
        <label className="flabel" htmlFor={noteId}>
          {C.note}
        </label>
        <input
          id={noteId}
          className="input"
          value={note}
          maxLength={1000}
          aria-describedby={noteId + '-hint'}
          onChange={(e) => setNote(e.target.value)}
        />
        <span className="hint" id={noteId + '-hint'}>
          {C.noteHint}
        </span>
      </div>
      <div className="row decide-buttons">
        {choices.map(({ choice, label, key, primary }) => (
          <Button
            key={choice}
            variant={primary ? 'primary' : undefined}
            disabled={save.isPending || release.isPending || !guard?.open}
            aria-keyshortcuts={key}
            {...confirmButtonHandlers(guard, photo, (token) => act(choice, token))}
          >
            {label} <kbd aria-hidden="true">{key}</kbd>
          </Button>
        ))}
      </div>
      <p className="small muted" role="status">
        {save.isPending
          ? M.saving
          : guard?.covered
            ? RF.notInView
            : guard?.early
              ? M.tooEarly
              : blind
                ? M.blind.note
                : M.disagreeNote}
      </p>
      <div>
        <LinkButton disabled={save.isPending || release.isPending} onClick={() => release.mutate()}>
          {C.release}
        </LinkButton>
      </div>
      {release.error && <FormError>{release.error.message}</FormError>}
      {save.error && <FormError>{save.error.message}</FormError>}
    </div>
  );
}
