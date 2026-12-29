import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from '../../api';
import { settleDecision } from '../../api/hooks';
import { ApiError } from '../../api/types';
import type { QueueItem } from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { useToast } from '../../components/Toast';
import { inspection as I } from '../../messages';
import { claim as C } from '../../messages.access';
import { secondCheck as M } from '../../messages.inspect';
import { lowWindow as LW } from '../../messages.lowwindow';
import { useAccount, usePersonName } from '../TeamSession';
import { dropUnsaved, keepUnsaved } from './unsavedAnswers';
import { firstDecision, target } from './TodayQueue';
import { reviewSteps as ST } from '../../messages.steps';
import type { UndoneAnswer } from '../inspection/EarlierVerdict';
import { ArmedNote } from '../inspection/ArmedNote';
import { useSeenPass } from '../inspection/useSeenPass';
import { PlaceNote } from '../inspection/PlaceNote';
import {
  acted,
  confirmButtonHandlers,
  kindAct,
  useConfirmGuard,
  usePendingPass,
} from '../inspection/useConfirmGate';
import { MIN_DWELL_MS, type ConfirmToken } from '../inspection/confirmGate';
import { shownFor } from '../../api/inspection';
import { shortcutKey } from '../../domain/reviewKeys';
import type { SeenRecord } from '../../domain/seenRecord';

/** 동의·다른 의견, 또는 첫 확인자의 의견을 표시하지 않는 확인에서 직접 고른 합격·불합격 */
type Choice = 'agree' | 'disagree' | 'OK' | 'NG';

/** 이 화면이 다음 사진으로 넘기는 상태 */
interface Passed {
  /** 이번에 이어서 확인한 장수 */
  checked?: number;
  /** 방금 기록한 답: 다음 사진이 열린 동안 한 줄로 보이고 Z로 되돌린다 */
  last?: Answer;
  /** 남은 확인이 없어 마지막 사진에 머문다 */
  finished?: boolean;
  undone?: UndoneAnswer;
  /** 연 사진의 기록이 본인의 답이나 그 되돌리기로 바뀌어 있다 (ProjectRoute가 읽는다) */
  ownAnswer?: boolean;
}
/** 저장할 답과, 누른 순간 화면에 있던 것 */
interface Given {
  choice: Choice;
  visibleMs?: number;
  seen?: SeenRecord;
}
interface Answer {
  item: QueueItem;
  choice: Choice;
}

/** 합격을 기록하는 답인가: 직접 고른 합격과, 표시된 첫 합격에 대한 동의 */
export const recordsPass = (item: Pick<QueueItem, 'decision' | 'sorting'>, choice: Choice) =>
  choice === 'OK' || (choice === 'agree' && item.decision === 'OK' && !item.sorting);

/** 선 불합격을 그대로 두는 답 */
const confirmsReject = (choice: Choice) => choice === 'agree' || choice === 'NG';

/**
 * 첫 판정과 견주어 불합격만 기록하는 답인가: 직접 고른 불합격, 첫 불합격에 대한 동의, 첫 합격에 대한 다른 의견.
 * 이 답은 사진의 일부만 보여도 받는다. 첫 불합격에 대한 다른 의견은 그 불합격을 거두므로 합격과 같은 조건으로 받는다.
 */
export const recordsReject = (item: Pick<QueueItem, 'decision' | 'sorting'>, choice: Choice) =>
  choice === 'NG' ||
  (!item.sorting &&
    ((choice === 'agree' && item.decision === 'NG') ||
      (choice === 'disagree' && item.decision === 'OK')));

/**
 * 누름이 기록하는 일 (useConfirmGate의 acted). 직접 고른 판정과 동의는 기록하는 판정이 같으면 같은 일이고, 첫 합격에 대한
 * 동의와 첫 불합격에 대한 동의는 다른 일이다. 다른 의견은 첫 확인의 '다른 의견으로 기록'과 같은 일이다: 합격을 기록하지 않는다.
 */
export const answerAct = (item: Pick<QueueItem, 'decision' | 'sorting'>, choice: Choice) => {
  if (choice === 'disagree') return 'dispute';
  if (choice !== 'agree') return choice;
  return item.sorting ? kindAct(item.decision ?? '') : (item.decision ?? '');
};

const photoOf = (projectId: string, item: QueueItem) => {
  const id = Number(target(projectId, item)?.state.photoId);
  const run = item.run ?? /^second\/inspection\/(.+)-\d+\//.exec(item.id)?.[1];
  return run && Number.isSafeInteger(id) && id > 0 ? { run, id } : null;
};

/** 되돌린 사진을 다시 맡을 때의 항목 번호: 같은 두 사람 확인이 다시 기다리거나, 일반 재검으로 남는다. */
export const reopenItems = (item: QueueItem, photo: { run: string; id: number }): QueueItem[] => [
  item,
  // 서버는 사람의 기록이 바뀌어 다시 기다리는 재검을 'blocked/'로, 그 밖의 재검을 'inspection/'으로 센다.
  ...(['blocked', 'inspection'] as const).map((kind) => ({
    id: `${kind}/${photo.run}-${photo.id}`,
    kind,
    claimedBy: null,
    run: photo.run,
    photoId: String(photo.id),
  })),
];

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
 * 맡아 바로 연다 (첫 화면으로 돌아가지 않는다). 남은 것이 없으면 마지막 사진에 머물러 마쳤다고 알리고, 오늘로 가는
 * 단추를 둔다. 합격으로 기록하는 답은 첫 확인과 같은 조건에서 한 번 더 누르고, 방금 기록한 답은 Z로 되돌린다.
 */
export function SecondInspectionCheck({
  projectId,
  item,
  rejectOnly = false,
  onAnswered,
}: {
  projectId: string;
  item: QueueItem;
  /** 해석할 수 없는 항목이 있는 사진의 불합격: 서버는 그 불합격에 대한 동의만 저장한다 */
  rejectOnly?: boolean;
  /** 이 사진에 답을 기록했다: 이 뒤의 사진 기록은 본인의 답으로 바뀐 것이다 */
  onAnswered?: () => void;
}) {
  const api = useApi();
  const access = api.projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const person = usePersonName();
  const noteId = useId();
  const [note, setNote] = useState('');
  const passed = (useLocation().state as Passed | null) ?? {};
  const checked = passed.checked ?? 0;
  const finished = passed.finished === true;
  /** 합격 답을 한 번 더 기다린다 */
  const [armed, setArmed] = useState(false);
  const pendingPass = usePendingPass(armed ? 1 : null);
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
  const passAsks = guard?.passAsks ?? null;
  const open = guard?.open ?? false;
  const refused = guard?.refused ?? null;
  useEffect(() => {
    if (!open || refused) setArmed(false);
  }, [open, refused, photo]);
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
  // 기록한 답은 인자로 받는다: 서버가 바로 답하면 화면을 다시 그리기 전에 이어지므로 save의 값은 아직 비어 있다.
  const advance = useMutation({
    mutationFn: async (choice: Choice) => {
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
      return { next, choice };
    },
    onSuccess: ({ next, choice }) => {
      const to = next ? target(projectId, next) : null;
      const done = { checked: checked + 1, last: { item, choice } };
      if (next && to) {
        setNote('');
        navigate(to.path, { replace: true, state: { ...to.state, ...done } });
      } else {
        // 마지막 사진에 머문다: 기록한 답이 보이고, 잘못 눌렀으면 되돌릴 수 있다.
        void cache.invalidateQueries({ queryKey: ['review-queue'] });
        const stay = target(projectId, item)!;
        navigate(stay.path, {
          replace: true,
          state: { ...stay.state, ...done, finished: true, ownAnswer: true },
        });
      }
    },
  });
  // 첫 확인자의 이름과 의견을 표시하지 않는 확인: 서버가 보내지 않고, 두 번째 사람이 고른 판정과 비교해 기록한다.
  const blind = item.blind === true;
  const account = useAccount();
  const at = photoOf(projectId, item);
  const place = at && {
    who: account?.username ?? '',
    projectId,
    run: at.run,
    photo: at.id,
  };
  const save = useMutation({
    mutationFn: ({ choice, visibleMs, seen }: Given) => {
      const answer = { item: item.id, note, visibleMs, seen };
      return access!.act(
        projectId,
        choice === 'OK' || choice === 'NG'
          ? { ...answer, action: 'decide', verdict: choice }
          : { ...answer, action: choice },
      );
    },
    onSuccess: () => {
      if (place) dropUnsaved(place);
      // 이 사진의 기록은 이제 본인의 답으로 바뀐다. 다음 사진이 열릴 때까지 다른 사람이 바꾼 것으로 보지 않는다.
      onAnswered?.();
      if (item.run) settleDecision(cache, projectId, item.run, undefined);
    },
    onError: (error) => {
      const closed =
        error instanceof ApiError &&
        ['not_found', 'invalid_review', 'claimed'].includes(error.code);
      // 오늘로 돌아가도 어느 사진의 답이 저장되지 않았는지 남긴다.
      if (place) keepUnsaved({ ...place, item, closed });
      if (!closed) return;
      void cache.invalidateQueries({ queryKey: ['review-queue'] });
      toast(M.stale);
      navigate('/', { replace: true });
    },
  });
  /** 되돌릴 수 있는 답: 방금 이 사진에 기록했거나(다음 사진을 아직 열지 못했다) 바로 앞 사진에 기록했다 */
  const given = save.isSuccess && !finished ? save.variables.choice : undefined;
  const last = useMemo<Answer | undefined>(
    () => (given ? { item, choice: given } : passed.last),
    [given, item, passed.last],
  );
  const lastPhoto = last ? photoOf(projectId, last.item) : null;
  /**
   * 이때까지 답을 받지 않는다. 되돌리기를 누른 순간부터 끝날 때까지, 그리고 거절당하면 0.4초 더: 되돌린 사진이 열릴 줄
   * 알고 바로 누른 키가 열려 있는 다른 사진에 기록되지 않게 한다.
   */
  const closedUntil = useRef(0);
  const undo = useMutation({
    mutationFn: async (answer: Answer) => {
      const at = photoOf(projectId, answer.item)!;
      const [run, page] = await Promise.all([
        api.getInspection(projectId, at.run),
        api.listInspectionRows(projectId, at.run, { after: at.id - 1, limit: 1 }),
      ]);
      const row = page.items.find((one) => one.id === at.id);
      // 본인의 답이 마지막 기록일 때만 되돌린다. 다른 사람의 기록이 이어졌으면 되돌리기가 그 기록에 대한 이견이 된다.
      if (!row || row.undoRecords === 'disagreement') throw new Error(M.undoGone);
      const left = await api.undoInspection(projectId, at.run, at.id, {
        revision: row.decisionRevision,
        policyRevision: run.policyRevision,
        records: 'undo',
      });
      // 되돌리기는 끝났다. 다시 맡지 못해도 되돌린 사실을 알린다.
      let opened: QueueItem | null = null;
      for (const one of reopenItems(answer.item, at)) {
        try {
          await access!.act(projectId, { item: one.id, action: 'claim' });
          opened = one;
          break;
        } catch {
          // 이 번호로는 기다리지 않거나 다른 사람이 먼저 맡았다.
        }
      }
      return { at, left, opened };
    },
    onSuccess: async ({ at, left, opened }) => {
      const no = I.rowNo(at.id);
      settleDecision(cache, projectId, at.run, undefined);
      void cache.invalidateQueries({ queryKey: ['review-queue'] });
      const to = opened ? target(projectId, opened) : null;
      if (!opened || !to) {
        toast(M.undoneOnly(no));
        navigate('/');
        return;
      }
      const text = left.returnedFor === 'decision_undone' ? M.undoneRecheck(no) : M.undone(no);
      navigate(to.path, {
        replace: true,
        state: {
          ...to.state,
          checked: Math.max(0, finished || !save.isSuccess ? checked - 1 : checked),
          undone: { photo: at.id, text },
          ownAnswer: true,
        },
      });
      // 되돌리기 전의 사진 기록으로 화면을 그리지 않는다.
      await cache.resetQueries({
        queryKey: ['inspectionRows', projectId, at.run, 'claimed', at.id],
      });
      closedUntil.current = 0;
    },
    onError: () => {
      closedUntil.current = performance.now() + MIN_DWELL_MS;
      void cache.invalidateQueries({ queryKey: ['review-queue'] });
    },
  });
  const disarm = useCallback(() => setArmed(false), []);
  /** 물은 합격에 Enter를 눌렀다 */
  const confirmArmed = useRef<(e: KeyboardEvent) => void>(() => undefined);
  const {
    press: pressPass,
    notice: passNotice,
    ready: noticeRead,
  } = useSeenPass(
    guard?.seen ?? null,
    armed,
    disarm,
    undo.isPending,
    (e) => void confirmArmed.current(e),
  );
  const passReady = pendingPass && noticeRead;
  const undoLast = useCallback(() => {
    if (save.isPending) return void toast(ST.storing);
    if (!last || undo.isPending || advance.isPending || release.isPending) return;
    closedUntil.current = Infinity;
    acted('undo');
    undo.mutate(last);
  }, [last, undo, advance.isPending, save.isPending, release.isPending, toast]);
  const act = useCallback(
    (choice: Choice, token: ConfirmToken) => {
      if (performance.now() < closedUntil.current) return;
      if (finished || (!blind && !item.decision) || sending.current) return;
      if (release.isPending || undo.isPending) return;
      const pass = recordsPass(item, choice);
      if (pass && !passReady) return;
      const pressed = pressPass(pass, passAsks !== null, token);
      if (pressed.ignored) return;
      if (pressed.ask) return setArmed(true);
      setArmed(false);
      sending.current = true;
      acted(answerAct(item, choice));
      save.mutate(
        { choice, visibleMs: shownFor(token.visibleMs), seen: pressed.seen },
        {
          onSuccess: () => advance.mutate(choice),
          onError: () => {
            sending.current = false;
          },
        },
      );
    },
    [
      blind,
      item,
      save,
      release.isPending,
      advance,
      undo.isPending,
      finished,
      passAsks,
      passReady,
      pressPass,
    ],
  );
  confirmArmed.current = (e) => {
    const token = guard && photo !== null ? guard.press(e, photo) : null;
    if (token) act(blind ? 'OK' : 'agree', token);
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const key = shortcutKey(e);
      if (key === null || e.altKey) return;
      if (document.querySelector('[role="alertdialog"], [role="dialog"]')) return;
      if (key === 'z' && !e.shiftKey) {
        if (last) e.preventDefault();
        if (!e.repeat) undoLast();
        return;
      }
      if (e.ctrlKey || e.metaKey || save.isSuccess || finished) return;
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
      if (choice === null || (rejectOnly && !confirmsReject(choice))) return;
      e.preventDefault();
      const kind = { reject: recordsReject(item, choice) };
      const token = guard && photo !== null ? guard.press(e, photo, kind) : null;
      if (token) act(choice, token);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [act, blind, item, rejectOnly, save.isSuccess, guard, photo, finished, last, undoLast]);
  if (!access) return null;
  const line = last && lastPhoto && (
    <div className="review-last check-last small" role="status">
      <span>{undo.isPending ? M.undoing : M.recorded(I.rowNo(lastPhoto.id), last.choice)}</span>
      <Button
        size="sm"
        disabled={undo.isPending || advance.isPending || save.isPending || release.isPending}
        onClick={() => guard?.takes('undo') && undoLast()}
      >
        {M.undo} <kbd aria-hidden="true">Z</kbd>
      </Button>
      {undo.error && <FormError>{undo.error.message}</FormError>}
    </div>
  );
  if (finished)
    return (
      <div className="stack">
        <strong>{M.heading}</strong>
        <p role="status">{M.done(checked)}</p>
        {line}
        <PlaceNote by={refused} />
        <div>
          <Button variant="primary" onClick={() => navigate('/')}>
            {M.toToday}
          </Button>
        </div>
      </div>
    );
  if (save.isSuccess)
    return (
      <div className="stack">
        <strong>{M.heading}</strong>
        {advance.isError ? (
          <>
            {line}
            <PlaceNote by={refused} />
            <p role="alert">{M.nextFailed}</p>
            <Button variant="primary" onClick={() => advance.mutate(save.variables.choice)}>
              {M.retryNext}
            </Button>
          </>
        ) : (
          <p role="status">{M.opening}</p>
        )}
      </div>
    );
  const decision = blind ? '' : firstDecision(item);
  const passButton = { label: blind ? M.blind.pass : M.agree };
  const choices: readonly { choice: Choice; label: string; key: string; primary: boolean }[] = blind
    ? [
        { choice: 'OK', label: M.blind.pass, key: M.blind.passKey, primary: false },
        { choice: 'NG', label: M.blind.reject, key: M.blind.rejectKey, primary: false },
      ]
    : [
        { choice: 'agree', label: M.agree, key: M.agreeKey, primary: true },
        { choice: 'disagree', label: M.disagree, key: M.disagreeKey, primary: false },
      ];
  const offered = rejectOnly ? choices.filter(({ choice }) => confirmsReject(choice)) : choices;
  return (
    <div className="stack check-panel">
      <div className="stack check-ask">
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
      </div>
      {/* 답 단추와 그 안내, 방금 기록한 답은 옆 칸의 아래 끝에 붙어 있다. 나머지는 그 위에서 스크롤한다. */}
      <div className="stack check-dock">
        <div className="row decide-buttons">
          {offered.map(({ choice, label, key, primary }) => {
            const reject = recordsReject(item, choice);
            return (
              <Button
                key={choice}
                variant={primary ? 'primary' : undefined}
                disabled={
                  save.isPending ||
                  release.isPending ||
                  undo.isPending ||
                  !(reject ? guard?.rejectOpen : guard?.open) ||
                  (recordsPass(item, choice) && !passReady)
                }
                aria-keyshortcuts={key}
                aria-describedby={
                  armed && recordsPass(item, choice) ? noteId + '-armed' : undefined
                }
                {...confirmButtonHandlers(guard, photo, (token) => act(choice, token), {
                  reject,
                  act: answerAct(item, choice),
                })}
              >
                {label} <kbd aria-hidden="true">{key}</kbd>
              </Button>
            );
          })}
        </div>
        {armed && (
          <ArmedNote
            id={noteId + '-armed'}
            text={passNotice(passAsks?.(passButton) ?? null, passButton)}
          />
        )}
        <p className="small muted check-status" role="status" data-place={LW.samePlace}>
          <PlaceNote by={refused} />
          {save.isPending ? (
            <span>{M.saving}</span>
          ) : guard?.covered ? (
            <span>{LW.notInView}</span>
          ) : guard?.early ? (
            <span>{M.tooEarly}</span>
          ) : null}
        </p>
        {release.error && <FormError>{release.error.message}</FormError>}
        {save.error && <FormError>{save.error.message}</FormError>}
        {line}
      </div>
      <div className="stack">
        <div className="field">
          <label className="flabel" htmlFor={noteId}>
            {C.note}
          </label>
          <input
            id={noteId}
            className="input"
            value={note}
            maxLength={1000}
            aria-describedby={rejectOnly ? undefined : noteId + '-hint'}
            onChange={(e) => setNote(e.target.value)}
          />
          {!rejectOnly && (
            <span className="hint" id={noteId + '-hint'}>
              {C.noteHint}
            </span>
          )}
        </div>
        <p className="small muted">
          {rejectOnly ? M.rejectOnlyNote : blind ? M.blind.note : M.disagreeNote}
        </p>
        <div>
          <LinkButton
            disabled={save.isPending || release.isPending}
            onClick={() => release.mutate()}
          >
            {C.release}
          </LinkButton>
        </div>
      </div>
    </div>
  );
}
