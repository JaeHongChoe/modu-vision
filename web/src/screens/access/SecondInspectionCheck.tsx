import { countWaiting } from '../../domain/waitingCount';
import {
  PREPARATION_WAIT,
  PreparingRecords,
  preparingRecords,
  waitForRecords,
} from './recordPreparation';
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { beginRequest, storeWrite, useMutation, useQuery } from '../../api/cacheWrite';
import { useApi } from '../../api';
import { settleDecision } from '../../api/hooks';
import { usePrefetchReviewPhoto } from '../../api/photoViewHooks';
import { ApiError } from '../../api/types';
import { isUnknownOutcome } from '../../api/unknownOutcome';
import type { QueueItem } from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { useToast } from '../../components/Toast';
import { inspection as I } from '../../messages';
import { claim as C } from '../../messages.access';
import { secondCheck as M } from '../../messages.inspect';
import { lowWindow as LW } from '../../messages.lowwindow';
import { useAccount, usePersonName } from '../TeamSession';
import { allAnswered, onWay, sendAnswer, useAnswerState } from './answersOnWay';
import { UnsavedAnswers } from '../inspection/UnsavedNotice';
import { dropUnsaved, keepUnsaved, useUnsavedAnswers } from './unsavedAnswers';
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
  /** 이번에 이어서 답한 사진(검사와 번호)과, 그 답이 첫 판정과 달랐는지 */
  given?: Readonly<Record<string, boolean>>;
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

/**
 * 첫 판정과 다른 답인가. 첫 의견을 표시하지 않는 확인에서도 어느 목록의 사진인지로 안다: 불합격의 확인은 따로 모으고, 나머지는
 * 한 사람이 합격으로 판정해 기다리는 사진이다. 마친 뒤에 몇 장이었는지만 말하고 어느 사진인지는 말하지 않는다 (S206).
 */
export const differs = (item: Pick<QueueItem, 'confirmsReject'>, choice: Choice) =>
  choice === 'disagree' || choice === (item.confirmsReject ? 'OK' : 'NG');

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

/** 방금 답한 사진을 열린 사진 옆에서 부르는 말. 이어서 여는 사진은 다른 검사의 것일 수 있고 그 번호가 같을 수 있다. */
export const answeredNo = (answered: { run: string; id: number }, open: { run: string } | null) =>
  open && open.run !== answered.run ? M.otherRun(I.rowNo(answered.id)) : I.rowNo(answered.id);
/** 검사 사진의 두 사람 확인인가 (사진·이름표의 두 사람 확인은 다른 화면이다) */
export const isInspectionCheck = (item: QueueItem | undefined): item is QueueItem =>
  item?.kind === 'second' && item.source === 'inspection';

/** 실제·비운영 검사를 함께 세고, 이전 서버의 묶지 않은 응답도 지원합니다. */
export const checkCount = (items: readonly QueueItem[]) =>
  countWaiting(items.filter(isInspectionCheck)).total;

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
  const account = useAccount();
  const answered = passed.given ?? {};
  // 다음 사진을 연 뒤에 거절된 답은 확인한 것으로 세지 않는다.
  const unsaved = useUnsavedAnswers(account?.username ?? '')
    .filter((one) => one.projectId === projectId)
    .map((one) => `${one.run}-${one.photo}`);
  const counted = Object.entries(answered).filter(([photo]) => !unsaved.includes(photo));
  const checked = counted.length;
  const finished = passed.finished === true;
  /** 합격 답을 한 번 더 기다린다 */
  const [armed, setArmed] = useState(false);
  const pendingPass = usePendingPass(armed ? 1 : null);
  // 오늘의 '불합격 두 번째 확인'에서 시작했으면 그 목록만 이어 간다.
  const rejects = item.confirmsReject === true;
  const trial = !!item.trial;
  const key = useMemo(
    () => ['review-queue', projectId, 'check', rejects, trial],
    [projectId, rejects, trial],
  );
  /** 저장 중인 답의 사진을 뺀, 이 목록에 남은 확인. 비운영 검사는 오늘처럼 따로 이어 간다. */
  const loadChecks = async (
    without: readonly string[] = onWay(),
  ): Promise<{ items: QueueItem[] }> => {
    const { items } = await access!.queue(projectId, {
      kind: 'second',
      source: 'inspection',
      summary: true,
      rejects,
      without,
    });
    return { items: items.filter((one) => !one.trial === !item.trial) };
  };
  const sending = useRef(false);
  /** 답하는 사이에 첫 판정이 바뀌어 이 사진의 확인이 없어졌다 */
  const withdrawn = useRef(false);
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
    ...waitForRecords,
    queryKey: key,
    queryFn: () => loadChecks(),
    enabled: Boolean(access),
    staleTime: 30_000,
    // 답하고 이어서 연 사진이면 방금 답한 뒤에 읽은 목록이다 (advance). 다른 화면에서 왔으면 새로 읽고 나서 남은 수를 말한다.
    refetchOnMount: passed.given ? true : 'always',
    refetchInterval: 30_000,
  });
  const counts = passed.given !== undefined || queue.isFetchedAfterMount;
  const preparing = preparingRecords(queue.failureReason);
  const left =
    counts && queue.data && !queue.isError && !preparing ? checkCount(queue.data.items) : undefined;
  const release = useMutation({
    mutationFn: () => access!.act(projectId, { item: item.id, action: 'release' }),
    onSuccess: () => navigate('/'),
    onSettled: () => void cache.invalidateQueries({ queryKey: ['review-queue', projectId] }),
  });
  /** 미리 읽은 목록은 사진을 미리 받는 데만 쓴다. 맡을 순서는 답할 때 다시 읽는다. */
  const others = () => loadChecks([...new Set([...onWay(), item.id])]);
  const ahead = { queryKey: [...key, 'ahead', item.id], queryFn: others, staleTime: 30_000 };
  const upcoming = useQuery({
    ...waitForRecords,
    ...ahead,
    enabled: Boolean(access) && rejects && !finished,
  });
  const following = upcoming.data && nextCheck(upcoming.data.items, item.id);
  const nextPhoto = following && photoOf(projectId, following);
  const prefetch = usePrefetchReviewPhoto(projectId);
  const [nextRun, nextId] = [nextPhoto?.run, nextPhoto?.id];
  useEffect(() => {
    if (nextRun && nextId) void prefetch(nextRun, nextId);
  }, [nextRun, nextId, prefetch]);
  // 현재 사진의 저장과 다음 사진 맡기를 분리합니다. 저장한 뒤 연결이 끊겨도 다시 쓰지 않습니다.
  // 기록한 답은 인자로 받는다: 서버가 바로 답하면 화면을 다시 그리기 전에 이어지므로 save의 값은 아직 비어 있다.
  const advance = useMutation({
    mutationFn: async (choice: Choice) => {
      // 다른 사진을 보는 동안 읽은 목록에는 지금 답한 사진이 남아 있을 수 있다 (되돌린 뒤). 그 사진을 다시 열지 않는다.
      cache.removeQueries({
        queryKey: [...key, 'ahead'],
        predicate: (one) => one.queryKey.at(-1) !== item.id,
      });
      // 처음 읽은 목록을 다 써도 그사이 새 확정이나 재확정이 들어올 수 있습니다.
      let since = beginRequest();
      let list = await others();
      let next = nextCheck(list.items, item.id);
      if (!next && rejects) {
        // 마쳤다고 하기 전에 보낸 답을 모두 기다린다. 거절된 답의 사진은 목록에 남아 있어 다시 열린다.
        await allAnswered();
        since = beginRequest();
        list = await loadChecks();
        next = nextCheck(list.items, '');
      }
      if (next && !next.claimedBy) {
        try {
          await access!.act(projectId, { item: next.id, action: 'claim' });
        } catch (error) {
          if (
            !(error instanceof ApiError) ||
            !['claimed', 'not_found', 'invalid_review'].includes(error.code)
          )
            throw error;
          since = beginRequest();
          list = await others();
          next = nextCheck(list.items, item.id);
          if (next && !next.claimedBy)
            await access!.act(projectId, { item: next.id, action: 'claim' });
        }
      }
      storeWrite(cache, key, list, { since, reread: false });
      return { next, choice };
    },
    onSuccess: ({ next, choice }) => {
      if (next?.id === item.id) return; // 마지막 사진의 답이 거절되었다: 그 사유와 함께 이 사진에 머문다
      const to = next ? target(projectId, next) : null;
      const key = at ? `${at.run}-${at.id}` : item.id;
      const done = {
        given: { ...answered, [key]: differs(item, choice) },
        last: { item, choice },
      };
      if (next && to) {
        setNote('');
        navigate(to.path, { replace: true, state: { ...to.state, ...done } });
      } else if (withdrawn.current && checked === 0) {
        // 확인한 사진이 한 장도 없다: 마쳤다고 하지 않고 까닭을 말한다.
        void cache.invalidateQueries({ queryKey: ['review-queue'] });
        toast(M.stale);
        navigate('/', { replace: true });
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
      return sendAnswer(
        item.id,
        access!.act(
          projectId,
          choice === 'OK' || choice === 'NG'
            ? { ...answer, action: 'decide', verdict: choice }
            : { ...answer, action: choice },
        ),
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
      withdrawn.current = closed;
      // 오늘로 돌아가도 어느 사진의 답이 저장되지 않았는지 남긴다.
      if (place) keepUnsaved({ ...place, item, closed, unknown: isUnknownOutcome(error) });
      // 다음 사진이 이미 열렸으면 그 화면을 두고, 저장하지 못한 사진은 이름으로 알린다.
      if (rejects) void cache.invalidateQueries({ queryKey: ['review-queue'] });
      if (!closed || rejects) return;
      void cache.invalidateQueries({ queryKey: ['review-queue'] });
      toast(M.stale);
      navigate('/', { replace: true });
    },
  });
  /** 되돌릴 수 있는 답: 방금 이 사진에 기록했거나(다음 사진을 아직 열지 못했다) 바로 앞 사진에 기록했다 */
  const given = save.isSuccess && !finished ? save.variables.choice : undefined;
  const latest = useMemo<Answer | undefined>(
    () => (given ? { item, choice: given } : passed.last),
    [given, item, passed.last],
  );
  const lastState = useAnswerState(latest?.item.id);
  // 거절된 답과, 화면을 새로 고쳐 저장되었는지 모르는 답은 기록했다고 하지 않는다.
  const last =
    lastState === 'refused' || (rejects && !given && lastState === undefined) ? undefined : latest;
  const lastPhoto = last ? photoOf(projectId, last.item) : null;
  /**
   * 그동안 답을 받지 않는다. 되돌리기를 누른 순간부터 끝날 때까지, 그리고 거절당하면 0.4초 더: 되돌린 사진이 열릴 줄
   * 알고 바로 누른 키가 열려 있는 다른 사진에 기록되지 않게 한다. 그동안 단추도 꺼지고, 누른 키에는 안내로 답한다 (S509).
   */
  const heldBack = useRef(false);
  const [waiting, setWaiting] = useState(false);
  const [pressedEarly, setPressedEarly] = useState(false);
  const hold = useCallback((on: boolean) => {
    heldBack.current = on;
    setWaiting(on);
    if (on) setPressedEarly(false);
  }, []);
  const reopening = useRef(0);
  useEffect(() => () => window.clearTimeout(reopening.current), []);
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
          given: Object.fromEntries(
            Object.entries(answered).filter(([key]) => key !== `${at.run}-${at.id}`),
          ),
          undone: { photo: at.id, text },
          ownAnswer: true,
        },
      });
      // 되돌리기 전의 사진 기록으로 화면을 그리지 않는다.
      await cache.resetQueries({
        queryKey: ['inspectionRows', projectId, at.run, 'claimed', at.id],
      });
      // 다른 사진이 열리면 이 칸은 사라진다. 그전에 풀면 아직 보이는 이 사진에 바로 누른 키가 기록된다.
      if (opened.id === item.id) hold(false);
    },
    onError: () => {
      reopening.current = window.setTimeout(() => hold(false), MIN_DWELL_MS);
      void cache.invalidateQueries({ queryKey: ['review-queue'] });
    },
  });
  // 저장은 한 번만 한다. 준비 중 거절된 다음 목록만 이 화면에 머무는 동안 다시 읽는다.
  const retryNext = advance.mutate;
  const delayed = preparingRecords(advance.error) && save.isSuccess ? save.variables.choice : null;
  useEffect(() => {
    if (!delayed) return;
    const timer = window.setTimeout(() => retryNext(delayed), PREPARATION_WAIT);
    return () => window.clearTimeout(timer);
  }, [delayed, retryNext, advance.submittedAt]);
  // 다음 사진을 열지 못한 채 거절된 답은 이 사진에서 다시 답한다.
  const stays = rejects && save.isError && !advance.isPending;
  useEffect(() => {
    if (stays) sending.current = false;
  }, [stays]);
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
    if (save.isPending || lastState === 'sending') {
      // 되돌려진 줄 알고 바로 누른 키가 열려 있는 사진에 기록되지 않게 한다.
      window.clearTimeout(reopening.current);
      hold(true);
      reopening.current = window.setTimeout(() => hold(false), MIN_DWELL_MS);
      return void toast(ST.storing);
    }
    if (!last || undo.isPending || advance.isPending || release.isPending) return;
    window.clearTimeout(reopening.current);
    hold(true);
    acted('undo');
    undo.mutate(last);
  }, [last, lastState, undo, advance.isPending, save.isPending, release.isPending, toast, hold]);
  const act = useCallback(
    (choice: Choice, token: ConfirmToken) => {
      if (heldBack.current) return setPressedEarly(true);
      setPressedEarly(false);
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
          onSuccess: () => {
            if (!rejects) advance.mutate(choice);
          },
          onError: () => {
            if (!rejects) sending.current = false;
          },
        },
      );
      // 불합격의 확인은 합격을 내보내지 않으므로 저장을 기다리는 동안 다음 사진을 맡아 연다 (S167).
      if (rejects) advance.mutate(choice);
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
      rejects,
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
      <span>
        {undo.isPending
          ? M.undoing
          : lastState === 'sending'
            ? M.storing(answeredNo(lastPhoto, at))
            : M.recorded(answeredNo(lastPhoto, at), last.choice)}
      </span>
      <Button
        size="sm"
        disabled={
          undo.isPending ||
          advance.isPending ||
          save.isPending ||
          release.isPending ||
          lastState === 'sending'
        }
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
        <p role="status">{M.done(checked, counted.filter(([, other]) => other).length)}</p>
        <UnsavedAnswers projects={[]} />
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
        {delayed ? (
          <PreparingRecords error={advance.error} />
        ) : advance.isError ? (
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
      {(preparing ||
        preparingRecords(upcoming.failureReason) ||
        (save.isPending && preparingRecords(advance.error))) && (
        <PreparingRecords
          error={preparing ? queue.failureReason : (upcoming.failureReason ?? advance.error)}
        />
      )}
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
                  waiting ||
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
          ) : pressedEarly ? (
            <span>{M.afterUndo}</span>
          ) : guard?.early ? (
            <span>{M.tooEarly}</span>
          ) : null}
        </p>
        {release.error && <FormError>{release.error.message}</FormError>}
        {save.error && <FormError>{save.error.message}</FormError>}
        {line}
        <UnsavedAnswers projects={[]} />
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
