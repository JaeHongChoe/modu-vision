import { Link } from 'react-router-dom';
import { onlineManager } from '@tanstack/react-query';
import { disconnected, newerVerdict, Unsaved } from './unsaved';
import { UnsavedNotice } from './UnsavedNotice';
import { useAnswerSeen } from '../access/unsavedAnswers';
import { readError } from '../../messages.sfRun';
import { storageWarning } from '../../api/errors';
import { CurrentSecondCheck, tellsSecondCheck } from './SecondCheckNotice';
import { HeldPhoto } from './ReviewClaim';
import { ReviewedRegion } from './InspectionRegionNotice';
import { RegionLegend, RegionOutline } from './RegionOutline';
import { useAccount, usePersonName } from '../TeamSession';
import { CheckIcon, SortIcon } from '../../components/icons';
import { mayTakeFocus } from '../../assistant/keepFocus';
import { evidence as E } from '../../messages.evidence';
import { RunRejectNotice } from '../operation/RejectSafetyNotice';
import { HeldNote, isHeld } from '../result/PassEvidence';
import {
  ExplanationControls,
  ExplanationLayer,
  useExplanation,
} from '../../components/HeatmapOverlay';
import { weak as W } from '../../messages.weak';
import {
  type ReactNode,
  useContext,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import {
  ApiError,
  ROW_PAGE,
  useInspection,
  useInspectionPhotoView,
  useInspectionUrls,
  useInspectionViewUrl,
  photoToCheck,
  usePhotoAsk,
  usePrefetchInspectionPhotoView,
  useSettleInspection,
  type InspectionBox,
  type InspectionPhotoView,
  type InspectionRow,
  type InspectionRun,
  type Project,
} from '../../api';
import { ZoomStage, type StageHandle, type ZoomTiles } from '../../components/ZoomStage';
import { corners, type Rotated } from '../../domain/rotated';
import { pixelsFor } from '../../domain/pixels';
import { shortcuts as SC, stageNav as SN } from '../../messages.workscreen';
import { useFitHeight } from '../data/useFitHeight';
import { useShortcuts } from '../../components/ShortcutSheet';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { PhotoWindowLink } from '../../components/PhotoWindowLink';
import { operation as O } from '../../messages.operation';
import { Pill } from '../../components/Tag';
import { useDismissibleToast } from '../../components/Toast';
import { Readings } from '../reading/Readings';
import { actsHere, RejectElsewhere } from './HeldElsewhere';
import { RecordedVerdict } from '../../components/RecordedVerdict';
import { VerdictBadge } from '../../components/VerdictBadge';
import {
  canDecide,
  canUndo,
  decisionWord,
  watchPeriods,
  rowVerdict,
  undoneToRecheck,
  saidDecision,
  isAuditSample,
  inspectionOutlines,
  isCarried,
  isPending,
  isUnconfirmedReject,
  previousDecisionLine,
  opinionsDiffer,
  recheckReason,
  reviewPrefetchCount,
  reviewRunStatus,
  reviewReason,
  shortHold,
  unsupportedPhoto,
  nextPending,
  step,
  suspicionLevel,
} from '../../domain/inspection';
import { CarryPanel } from './CarryPanel';
import { useReception } from './useReception';
import { EarlierVerdict } from './EarlierVerdict';
import { LastSettlement, SettlePanel } from './SettlePanel';
import { common, inspection as M, photoPreparation } from '../../messages';
import { scorePercentText } from '../../domain/thresholdText';
import { formatStampSeconds, formatTimeOfDay } from '../../domain/format';
import { heldPass, reviewFlow as RF } from '../../messages.review';
import { carryNotice, reviewKeys as RK, watchHistory } from '../../messages.inspect';
import { currentLast, latestRow, settlementSides, useDecisions } from './useDecisions';
import { rejectsClosing, rejectsLeft, reviewClosing, reviewTally } from './reviewTally';
import { ReviewWaits } from './ReviewWaits';
import { reviewLeft as RL } from '../../messages.reviewleft';
import { lowWindow as LW } from '../../messages.lowwindow';
import { photoKey, type ConfirmToken } from './confirmGate';
import { useReviewMarks } from './useReviewMarks';
import { useSeenPass } from './useSeenPass';
import { useReviewSight, type StageSight } from './ReviewSight';
import { PlaceNote } from './PlaceNote';
import {
  ConfirmGuardContext,
  acted,
  confirmButtonHandlers,
  kindAct,
  useConfirmGate,
  usePendingPass,
} from './useConfirmGate';
import {
  isProcessingFailed,
  isWithoutPhoto,
  modelOpinion,
  overturned,
  passAsksTwice,
  passConfirmation,
  type PassButton,
} from '../../domain/reviewOpinion';
import { intoView, onePress, useReviewSteps } from './useReviewSteps';
import { afterUndo, endsOn, nextStep, previousStep, type Step } from '../../domain/reviewSteps';
import { reviewSteps as ST } from '../../messages.steps';
import { shortcutKey } from '../../domain/reviewKeys';
import { returnedCause, returnedWithoutCause } from '../../domain/returnedPass';
import { reviewNext as RN } from '../../messages.reviewnext';
import { AfterSettlement, CopyAway, NextRun, ReviewEnd, answerCounts } from './ReviewNext';
import { DefinitionToggle, useDefinition } from './Definition';
import { WithdrawalMark, WithdrawalOfRun } from './WithdrawalWarnings';

/** 되돌리기 단추의 일: 본인의 확정을 되돌리거나, 다른 사람의 확정에 다른 의견을 기록한다. */
const undoAct = (row: InspectionRow) => (row.undoRecords === 'disagreement' ? 'dispute' : 'undo');

/**
 * 종류가 많아 단추 묶음 안에서 스크롤하는 검사: 종류의 목록이 같은 동안 사진이 바뀌어도, 단추가 없는 사진을 지나도
 * 스크롤한 자리를 지킨다. 같은 자리에는 늘 같은 종류가 있다.
 */
function useKindsPlace(list: string | null, photo: number | undefined) {
  const group = useRef<HTMLDivElement>(null);
  const place = useRef({ list, top: 0 });
  useLayoutEffect(() => {
    if (place.current.list !== list) place.current = { list, top: 0 };
    if (list !== null && group.current) group.current.scrollTop = place.current.top;
  }, [list, photo]);
  const scrolled = (e: { currentTarget: HTMLElement }) => {
    place.current.top = e.currentTarget.scrollTop;
  };
  return { group, scrolled };
}

/** 서버가 이 사진을 내주지 않는 까닭: 보관한 파일이 없거나 판정한 사진이 아니다. 다른 실패는 다시 시도할 수 있다. */
const refusedPhoto = (error: unknown) =>
  error instanceof ApiError && ['unreadable', 'photo_changed'].includes(error.code)
    ? error.message
    : null;

/**
 * 한 장씩 확인. 번호는 서버가 매긴 사진 번호라 바뀌지 않고, 순서는 재검 → 불합격 → 확정한 재검 → 합격이다.
 * 키보드: ← → (J K) 이전·다음, P 합격으로 확정, F 불합격으로 확정 (종류 분류는 1~9), Z 또는 Ctrl+Z 되돌리기, O 찾은 영역, Esc 목록.
 * 누르고 있어 반복되는 키는 받지 않고, 확정에 쓴 키는 뗀 뒤에야 다음 확정을 받는다 (한 번 누름이 한 장이다).
 * 확정(키·마우스·터치, 두 사람 확인 포함)은 사진이 다 그려져 보인 지 0.4초가 지난 뒤에만 받고, 누른 순간의 사진에 묶인다
 * (confirmGate.ts). 불량을 합격으로 내보내지 않는다: 모델이 양품으로 본 사진의 합격 확정은 한 번이고, 모델이 불량으로
 * 보았거나 판정하지 못한 사진, 판정 근거가 바뀐 사진, 이전에 사람이 불합격으로 확정한 사진의 합격 확정은 한 번 더 눌러야 한다.
 * 불합격 확정은 늘 한 번이다. 확정은 누른 즉시 서버에 감사 기록으로 남고, 되돌리기도 기록으로 남는다. 큰 사진은 지금 것과 다음 두 장만 미리 받는다.
 * 찾은 영역·후보 표시는 끌 수 있고, 끄면 사진 원본 그대로 보인다.
 */
export function ReviewMode({
  project,
  run,
  rows: supplied,
  linkedError,
  startId,
  prepended: startsApart = false,
  ranked = false,
  rank,
  more,
  check: secondCheck,
  ownDecision = false,
  assignment,
  listLabel = M.filterAll,
  returnToToday = false,
  onClose,
}: {
  project: Project;
  run: InspectionRun;
  rows: InspectionRow[];
  linkedError?: unknown;
  startId: number;
  /** 목록에 아직 없는 사진 한 장을 먼저 열었다. */
  prepended?: boolean;
  /** 목록을 쪽 단위로 읽을 때: 끝에 가까워지면 다음 쪽을 읽고, 남은 수는 서버의 재검 수로 보인다. */
  more?: {
    includesPending?: boolean;
    syncError?: Error | null;
    error?: Error | null;
    retry?: () => void;
    /** 목록을 아직 한 번도 읽지 못했다 */
    loading?: boolean;
    hasMore: boolean;
    loadMore: () => void;
  };
  /** 목록이 불량 가능성이 높은 순서로 놓였다 */
  ranked?: boolean;
  /** 사진마다의 불량 가능성 (순서를 매긴 목록에서 지금 사진의 값을 보인다) */
  rank?: (row: InspectionRow) => number | null;
  /**
   * 두 사람 확인: 첫 확인용 확정·되돌리기·이전/다음·남은 재검 대신 이 내용(동의·다른 의견과 그 위치)을 둔다.
   * 사진·근거·확대는 그대로 쓴다.
   */
  check?: ReactNode;
  /** 동의 여부가 아니라 합격·불합격을 직접 고르는 두 사람 확인: 단축키 안내를 직접 판정으로 바꾼다. */
  ownDecision?: boolean;
  /** 오늘에서 맡은 사진을 보고 있을 때만 맡기 해제를 보인다. */
  assignment?: ReactNode;
  listLabel?: string;
  returnToToday?: boolean;
  onClose: () => void;
}) {
  const { failed, forget, lostAt } = useContext(Unsaved);
  // 목록의 필터를 바꿨거나 아직 읽지 않은 쪽에 있어도 직접 지목한 사진을 연다.
  const [revisited, setRevisited] = useState<InspectionRow>();
  const outside = [...failed.values()].map((item) => item.row);
  if (revisited && !failed.has(revisited.id)) outside.push(revisited);
  const loaded = outside.length ? [...supplied] : supplied;
  for (const item of outside) {
    const i = loaded.findIndex((r) => r.id === item.id);
    if (i < 0) loaded.push(item);
    else if (loaded[i]!.decisionRevision < item.decisionRevision) loaded[i] = item;
  }
  const person = usePersonName();
  const runStatus = reviewRunStatus(run, useReception(project.id, [run]).of(run.id));
  const notify = useDismissibleToast();
  const {
    last: latest,
    clear,
    claimed,
    visited,
    leaving,
    saved,
    record,
    close,
    undo,
    busy,
    undoing,
    inFlight,
    sending,
    events,
  } = useDecisions(project.id, run, loaded, notify);
  const { opened, show, rows, prepended, decided, recorded } = useReviewSteps({
    projectId: project.id,
    runId: run.id,
    sorting: run.mode === 'sorting',
    startId,
    loaded,
    prepended: startsApart,
    rank,
    claimed,
    visited,
    saved,
    latest,
  });
  const last = currentLast(recorded, rows);
  /** 이 창에서 사진마다 누른 판정 (마침 안내의 장수) */
  const answers = useRef(new Map<number, string>());
  /** 검사 요약을 받은 시각: 그 뒤에 보낸 확정은 요약의 재검 수에 아직 들어 있지 않다 */
  const summary = useInspection(project.id, run.id);
  const summaryAt = summary.dataUpdatedAt;
  const readLost = disconnected(summary.error) || disconnected(linkedError);
  // 브라우저가 연결이 끊겼다고 알리면 서버에 물어본다. 판정을 막는 것은 닿지 않은 요청이며 그 표시가 아니다. 다시 연결되었을
  // 때에는 모든 조회가 스스로 다시 읽는다. 가고 있는 조회는 끊지 않는다: 안내가 두 번 나타나면 누름을 그만큼 더 거절한다.
  const { refetch: askServer } = summary;
  useEffect(
    () => onlineManager.subscribe((online) => void (online || askServer({ cancelRefetch: false }))),
    [askServer],
  );
  const offline =
    !secondCheck &&
    (readLost || lostAt > summaryAt || disconnected(more?.error) || disconnected(more?.syncError));
  const retryRows = useRef(more);
  retryRows.current = more;
  useEffect(() => {
    const list = retryRows.current;
    if (!readLost && disconnected(list?.error)) list?.retry?.();
  }, [readLost, summaryAt]);
  const lastNormal = run.policy?.normalLabel ?? project.normalLabel;
  const periodFor = useMemo(() => watchPeriods(run, lastNormal), [run, lastNormal]);
  /** 합격 확정을 한 번 더 기다리는 사진 번호 (모델이 불량으로 본 사진) */
  const [armed, setArmed] = useState<number | null>(null);
  /**
   * 다른 사람의 확정에 다른 의견으로 기록하기 전에 한 번 더 기다리는 사진 번호. 그 확정은 되돌리지 않고
   * 다른 의견으로 기록되므로, 사람이 그 사실을 읽은 뒤 한 번 더 눌러야 보낸다.
   */
  const [disputeArmed, setDisputeArmed] = useState<number | null>(null);
  /** 이견을 묻는 첫 누름이 그 사진을 연다: 사진이 바뀌어도 이 번호의 물음은 지우지 않는다. */
  const askedOn = useRef<number | null>(null);
  /** 되돌린 뒤에는 열린 사진이 0.4초 보일 때까지 다음 되돌리기를 받지 않는다: 한 동작이 두 장을 되돌리지 않는다. */
  const undoHeld = useRef(false);
  /** 지금 열린 사진이 0.4초 보였는가 (다른 사진을 여는 순간부터 아니다) */
  const photoSeen = useRef<() => boolean>(() => false);
  /** 열린 사진이 보이지 않아 되돌리기를 받지 않는 중이다 (0.4초를 기다리는 동안은 말하지 않는다) */
  const undoUnseen = useRef(false);
  /** 누른 확정 가운데 서버의 답을 아직 받지 못한 것이 있다 */
  const storing = claimed.size > 0;
  /** 담당자는 이견이 있는 사진에서 남길 판정과 사유를 기록한다 (이견 정리). */
  const manager = !project.access || project.access.actions.includes('manage');
  const settling = useSettleInspection(project.id, run.id);
  const pendingPass = usePendingPass(armed);
  const urls = useInspectionUrls(project.id, run.id, '');
  const ask = usePhotoAsk();
  const [highlight, setHighlight] = useState<{ rowId: number; index: number } | null>(null);
  const [index, setIndex] = useState(() =>
    Math.max(
      0,
      rows.findIndex((r) => r.id === startId),
    ),
  );
  // 사진 이름은 겹칠 수 있다. 현재 행의 표시용 파일이 실제로 열린 뒤에만 확인을 받는다.
  const [imageResult, setImageResult] = useState<{
    rowId: number;
    src: string;
    ready: boolean;
  } | null>(null);
  const [closureReason, setClosureReason] = useState('');
  const root = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, []);
  /**
   * 키보드 초점은 사진 보기에 둔다: 확대했을 때 방향키가 사진을 옮기고(마우스 없이), 맞춤 상태에서는 사진을 넘긴다.
   * 사진 보기가 아직 없으면(읽는 중) 검토 영역에 둔다. 입력란이나 단추에 초점이 있으면 옮기지 않는다.
   */
  const focusStage = useCallback((force = false) => {
    const el = root.current;
    if (!el) return;
    const active = document.activeElement;
    // 사진이 늦게 준비되거나 바뀌어도 도우미에 적고 있는 사람의 초점은 가져오지 않는다. 가져오면 이어서 누른 키가 판정이 된다.
    if (!force && !mayTakeFocus()) return;
    if (!force && active && active !== document.body && active !== el && el.contains(active)) {
      if (!active.classList.contains('zs-viewport')) return;
    }
    const stage = el.querySelector<HTMLElement>('.zs-viewport');
    (stage ?? el).focus({ preventScroll: true });
  }, []);

  // 목록이 다시 읽혀도 보던 번호에 머문다.
  const currentId = opened.open;
  const found = rows.findIndex((r) => r.id === currentId);
  const at = found >= 0 ? found : Math.min(index, Math.max(0, rows.length - 1));
  const listed = rows[at];
  const row = listed ? latestRow(listed, saved) : undefined;
  // 다른 판정이 새로 들어온 뒤 직접 연 경우에만 안내를 지운다. 필터 밖으로 빠진 사진도 그대로 보인다.
  const lastOpening = useRef<Step | null>(null);
  useEffect(() => {
    if (lastOpening.current === opened || row?.id !== opened.open) return;
    lastOpening.current = opened;
    const prior = failed.get(row.id);
    if (prior && newerVerdict(row, prior)) {
      setRevisited(row);
      forget(row.id);
    } else setRevisited(undefined);
  }, [opened, row, failed, forget]);
  /** 서버가 불합격만 저장하는 사진. 기다리는 합격에는 동의도 다른 의견도 받지 않으므로 확정 단추(불합격)를 둔다. */
  const rejectOnly = row?.rejectOnly === true;
  const check = rejectOnly && row?.decision !== 'NG' ? undefined : secondCheck;
  const period = row && periodFor(row);
  const normal = period?.normal ?? null;
  const changedNormal =
    period?.differentNormal && (project.task === 'goodbad' || project.task === 'kinds');
  // claimed는 이 창에서 확정 중인 번호다. 다른 사람이 맡은 사진은 남은 재검에 포함하되
  // 다음 재검으로 자동 이동할 때와 확정·되돌리기에서 제외한다.
  const otherClaims = useMemo(
    () =>
      new Set(
        Object.entries(run.reviewClaims ?? {})
          .filter(([, owner]) => owner === 'other')
          .map(([id]) => Number(id)),
      ),
    [run.reviewClaims],
  );
  const otherClaim = !!row && otherClaims.has(row.id);
  const locked = otherClaim || !!more?.syncError;
  /** 담당자가 이견을 정리하는 사진: 답하는 곳은 정리 양식 하나이고 확정 단추와 그 키를 두지 않는다. */
  const settlesHere =
    manager && !secondCheck && run.mode !== 'sorting' && !rejectOnly && !!row?.settlement?.toSettle;
  const lastLocked = !!last && (offline || otherClaims.has(last.rowId) || !!more?.syncError);
  const hasMore = more?.hasMore ?? false;
  /** 목록을 한 번은 읽었다. 그전에는 장수도 순서도 모르므로 말하지 않고 자리만 둔다. */
  const [read, setRead] = useState(!more);
  if (!read && more && !more.loading && !more.error) setRead(true);
  /** 목록에 없는 사진을 먼저 열었다: 목록의 순서를 말하지 않는다 */
  const direct = prepended && at === 0;
  /** 불합격 사진을 확인하는 중: 불합격 사진에서 시작했거나 하나를 확정했다. 그 뒤로는 불합격 사진도 이어서 연다. */
  const [rejecting, setRejecting] = useState(() =>
    rows.some((r) => r.id === startId && isUnconfirmedReject(r)),
  );
  const includesPending = more?.includesPending !== false;
  // 지금 재검인 사진은 누가 무엇을 눌렀든 센다 (reviewTally). 아직 읽지 않은 쪽이 있으면 서버가 센 수를 쓴다.
  const latestRows = rows.map((r) => latestRow(r, saved));
  const tally = reviewTally({
    rows: latestRows,
    sorting: run.mode === 'sorting',
    answered: saved,
    leaving,
    otherClaims,
    // 불합격 사진을 확인하는 중이면 이 목록에 있는 재검만 센다.
    hasMore: hasMore || (!includesPending && !rejecting),
    run,
    summaryAt,
    sending,
    events,
  });
  const remaining = tally.total;
  const rejects = rejectsLeft(latestRows, visited, otherClaims);
  const unchecked = !rejecting && !remaining && run.uncheckedRejects;
  /** 불합격 사진을 확인한 뒤 남은 재검. 재검이 없는 목록에서는 검사 요약의 수다. */
  const recheckLeft = rejecting && !includesPending ? run.reviewCount : remaining;
  /** 머리에 적는 남은 사진: 이 화면이 이어서 열 사진과 다른 사람을 기다리는 사진. 아직 세지 못하면 null */
  const left =
    !read || (rejecting && hasMore)
      ? null
      : remaining + (rejecting ? rejects.mine + rejects.others : 0);
  const closing =
    read &&
    (rejecting
      ? rejectsClosing({
          run,
          tally,
          left: rejects,
          decided: saved.size > 0,
          storing,
          hasMore,
          includesPending,
        })
      : reviewClosing(run, tally, inFlight, events));
  const loadMore = more?.loadMore;
  // 다음 쪽은 한 쪽 앞서 읽어 둔다: 앞으로 갈 재검 대기 사진이 한 쪽보다 적어지면(그 쪽을 확정하기 시작하면)
  // 바로 읽는다. 빠르게 확정하면 기록 요청이 서버에 줄을 서므로, 끝에 가까워서야 읽으면 그 요청이 줄 뒤에서
  // 기다리는 동안 다음 사진이 없어 누른 키가 버려진다(부하가 큰 팀 서버에서 재검 100장째에 잰 현상).
  // 확정한 사진은 목록 뒤쪽(확정한 재검)으로 옮겨 가므로 보고 있는 위치만으로는 알 수 없고,
  // 지나온 대기 사진(처리하지 못한 사진 등)은 세지 않는다.
  const pendingAhead = rows
    .slice(at + 1)
    .filter(
      (r) =>
        (isPending(r) || (rejecting && isUnconfirmedReject(r))) &&
        !claimed.has(r.id) &&
        !otherClaims.has(r.id),
    ).length;
  useEffect(() => {
    if (hasMore && loadMore && (at >= rows.length - 5 || pendingAhead < ROW_PAGE - 1)) loadMore();
  }, [hasMore, loadMore, at, rows.length, pendingAhead]);
  /** 확정했는데 읽은 쪽에 다음 재검 대기 사진이 없어 다음 쪽을 기다리는 중 */
  const [advancing, setAdvancing] = useState(false);

  /** 다른 사진을 여는 순간 확정을 닫는다: 화면을 다시 그리기 전에 온 키가 떠나는 사진에 기록되지 않는다. */
  const closeGate = useRef<() => void>(() => undefined);
  const openPhoto = useCallback(
    (to: Step | null) => {
      if (!to) return;
      const place = rows.findIndex((r) => r.id === to.open);
      if (place >= 0) setIndex(place);
      show(to);
      if (to.open !== rows[at]?.id) {
        closeGate.current();
        setImageResult(null);
      }
      setHighlight(null);
      setArmed(null);
      setDisputeArmed(null);
      setAdvancing(false);
    },
    [rows, at, show],
  );
  const go = useCallback(
    (to: number) => {
      const next = rows[step(at, to - at, rows.length)];
      if (next) openPhoto({ open: next.id, from: null });
    },
    [rows, at, openPhoto],
  );
  /** 되돌리면 되돌린 사진을 연다: 다음에 누르는 키는 그 사진에 대한 것이다 (서버가 거절해도 알림이 말하는 사진이다). */
  const undoOrDispute = useCallback(
    (target: InspectionRow) => {
      if (!canUndo(target)) return false;
      const refuse = () => {
        if (undoUnseen.current) notify(ST.undoUnseen);
        return true;
      };
      if (undoHeld.current && !photoSeen.current()) return refuse();
      undoHeld.current = false;
      if (target.undoRecords === 'disagreement' && disputeArmed !== target.id) {
        if (target.id !== rows[at]?.id) {
          askedOn.current = target.id;
          openPhoto(afterUndo(target.id));
        }
        setDisputeArmed(target.id);
        return true;
      }
      if (target.undoRecords === 'disagreement' && !photoSeen.current()) return refuse();
      setDisputeArmed(null);
      if (!undo(target)) return false;
      acted(undoAct(target));
      undoHeld.current = true;
      openPhoto(afterUndo(target.id));
      closeGate.current();
      return true;
    },
    [undo, disputeArmed, rows, at, openPhoto, notify],
  );
  const walk = useMemo(
    () => ({ ...opened, open: rows[at]?.id ?? opened.open, list: rows.map((r) => r.id), decided }),
    [opened, rows, at, decided],
  );
  const previous = previousStep(walk);
  const following = nextStep(walk);
  /** 확정 뒤 다음 재검 대기 사진(불합격 사진을 확인하는 중이면 불합격 사진도)으로 간다. 읽은 쪽에 없고 더 읽을 쪽이 있으면 읽은 뒤 간다. */
  // 목록을 아직 다 읽지 않았으면 앞쪽(이미 지나온 사진)으로 돌아가지 않고 다음 쪽을 기다린다.
  // 지나온 대기 사진(예: 처리하지 못해 사유를 적어야 하는 사진)으로 돌아가면 빠르게 누르던 F가 멈춘다.
  const ahead = useCallback(
    (skip: ReadonlySet<number>, rejects: boolean) => {
      const passed = new Set([...skip, ...otherClaims, ...failed.keys()]);
      const next = nextPending(rows, at, passed, rejects);
      return hasMore && next <= at ? -1 : next;
    },
    [rows, at, hasMore, otherClaims, failed],
  );
  const advance = useCallback(
    (decided: InspectionRow) => {
      const rejects = rejecting || isUnconfirmedReject(decided);
      setRejecting(rejects);
      const next = ahead(new Set(visited).add(decided.id), rejects);
      if (next >= 0) go(next);
      else if (hasMore) setAdvancing(true);
    },
    [ahead, visited, go, hasMore, rejecting],
  );
  useEffect(() => {
    if (!advancing) return;
    const next = ahead(visited, rejecting);
    if (next >= 0) go(next);
    else if (!hasMore) setAdvancing(false);
  }, [advancing, ahead, visited, go, hasMore, rejecting]);

  // 사진 보기: 서버가 원본 크기와 원본 해상도 조각을 주면 확대할 때 보이는 자리만 원본으로 받는다.
  const unsupported = row && unsupportedPhoto(row);
  const photoView = useInspectionPhotoView(
    project.id,
    run.id,
    unsupported ? null : (row?.id ?? null),
  );
  const viewUrl = useInspectionViewUrl(project.id, run.id);
  /** 조각을 주는 서버인가 (첫 사진으로 안다. 모르면 줄인 사진만 쓴다) */
  const [tiled, setTiled] = useState<boolean | null>(null);
  useEffect(() => {
    if (photoView.isSuccess) setTiled(photoView.data !== null);
    else if (photoView.isError) setTiled(false);
  }, [photoView.isSuccess, photoView.isError, photoView.data]);

  // 연속 확정 중에는 작은 사진을 더 멀리까지 준비한다. 크기는 사진마다 다시 확인한다.
  // 미리 받은 사진이어도 현재 화면의 onLoad 전에는 확정할 수 없다.
  const prefetchView = usePrefetchInspectionPhotoView(project.id, run.id);
  const upcoming = useRef(new Map<string, HTMLImageElement>());
  const lookahead = reviewPrefetchCount(photoView.data, inFlight + events.length);
  useEffect(() => {
    if (tiled === null) return;
    let active = true;
    const previous = upcoming.current;
    const next = new Map<string, HTMLImageElement>();
    const prepare = (src: string) => {
      if (!active) return;
      const image = previous.get(src) ?? new Image();
      // 표시용 사진이 이후의 연속 저장 요청 뒤로 계속 밀리지 않도록 처음 요청할 때 지정한다.
      if (!image.src) {
        image.fetchPriority = 'high';
        image.src = src;
      }
      next.set(src, image);
    };
    const count = tiled ? Math.max(6, lookahead) : 2;
    rows.slice(at + 1, at + 1 + count).forEach((r, index) => {
      if (unsupportedPhoto(r)) return;
      if (!tiled) {
        if (index < 2) prepare(shown(r, false, urls, ask));
        return;
      }
      // 화면이 쓰는 주소와 같아야 미리 받은 사진을 다시 쓴다. 주소에는 사진 내용의 표식이 들어간다.
      void prefetchView(r.id).then((info) => {
        if (index < 2 || index < reviewPrefetchCount(info))
          prepare(viewUrl(r.id, 'base', false, info?.photoContent));
      });
    });
    upcoming.current = next;
    return () => {
      active = false;
    };
  }, [rows, at, urls, ask, tiled, viewUrl, prefetchView, lookahead]);

  const sorting = run.mode === 'sorting';
  const definition = useDefinition(
    project,
    // 모델의 답을 아직 말하지 않는 사진에서는 어느 종류를 펼칠지도 말하지 않는다.
    row && !check && !isAuditSample(row) ? row : null,
  );
  // 사진 칸은 남은 화면 높이를 채운다 (1366×768에서도 사진과 확정 단추가 한 화면에 들어온다)
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: 16, min: 300 });
  const choices = useMemo<{ decision: string; label: string }[]>(
    () =>
      sorting
        ? run.classes.map((c) => ({ decision: c, label: c }))
        : [
            { decision: 'OK', label: M.verdict.OK },
            { decision: 'NG', label: M.verdict.NG },
          ],
    [sorting, run.classes],
  );
  const kinds = useKindsPlace(sorting ? choices.map((c) => c.decision).join('\n') : null, row?.id);
  const view = photoView.isPending ? undefined : (photoView.data ?? null);
  const blind = !!row && isAuditSample(row);
  const independent = row?.reason === 'legacy_model_inputs';
  // 이전 판정이 바뀌어 돌아온 사진은 처음 재검을 요청한 모델 사유와 지금의 사유를 구분한다.
  const returned =
    row && opinionsDiffer(row) && isPending(row)
      ? row.differenceOwn
        ? RN.ownDifference
        : row.needsReview && !row.rejectOnly
          ? null // 아래의 재검토 안내가 같은 말을 한다
          : RF.returned
      : row?.needsReview && !blind && !independent && !check
        ? previousDecisionLine(row, 'row', sorting)
        : row && !check && undoneToRecheck(row)
          ? previousDecisionLine(row, 'row', sorting)
          : null;
  const [mapOn, setMapOn] = useState(false);
  /** 검사 영역의 경계는 설정이지 모델의 판단이 아니므로 모델 표시(O)와 따로 켜고 끈다. */
  const [regionOn, setRegionOn] = useState(true);
  const [mapOpacity, setMapOpacity] = useState(100);
  const mapShown = !check && !blind && !independent && Boolean(row?.explanationUrl);
  const marks = useReviewMarks(blind || independent ? undefined : row, mapShown, mapOn, setMapOn);
  const { available: hasOverlay, outlines: showOverlay, painted, toggle, clearPaint } = marks;
  const toggleOverlay = useCallback(() => {
    setHighlight(null);
    toggle();
  }, [toggle]);
  // 확정이나 되돌리기로 판정 상태가 바뀌면 받아 둔 지도를 쓰지 않고 볼 수 있는지 다시 묻는다.
  const map = useExplanation(row?.explanationUrl, mapShown && mapOn, row?.decisionRevision);
  // 지도는 그 지도를 만든 사진 위에만 겹친다. 화면의 사진 주소는 파일의 식별값을 담아 다른 파일을 받지 않는다.
  const mapContent = map.data?.available ? map.data.photoContent : null;
  const otherPhoto = Boolean(view !== undefined && mapContent && mapContent !== view?.photoContent);
  const mapUrl =
    mapShown && mapOn && map.data?.available && view !== undefined && !otherPhoto
      ? (map.data.mapUrl ?? null)
      : null;
  // 받아 둔 사진 정보가 오래되었을 수 있다. 지도를 만든 파일마다 한 번만 다시 묻는다.
  const askedAgain = useRef('');
  const { refetch: readViewAgain } = photoView;
  useEffect(() => {
    const pair = `${row?.id}/${mapContent}`;
    if (!otherPhoto || askedAgain.current === pair) return;
    askedAgain.current = pair;
    void readViewAgain();
  }, [otherPhoto, row?.id, mapContent, readViewAgain]);
  // 원본 크기를 받지 못하면 화면이 테두리를 겹칠 수 없으므로, 서버가 테두리를 그린 사진을 받는다.
  const imageSrc = !row
    ? ''
    : view
      ? viewUrl(row.id, 'base', false, view.photoContent)
      : view === undefined && tiled
        ? ''
        : shown(row, view === null && showOverlay ? 'lines' : false, urls, ask);
  const forCurrentImage =
    imageResult && imageResult.rowId === row?.id && imageResult.src === imageSrc;
  const imageReady = !unsupported && Boolean(forCurrentImage && imageResult.ready);
  const withoutPhoto = !!row && isWithoutPhoto(row);
  const priorClosure = row ? failed.get(row.id) : undefined;
  const draft = priorClosure?.revision === row?.decisionRevision ? priorClosure?.note : undefined;
  const imageFailed = Boolean(
    unsupported || withoutPhoto || (forCurrentImage && !imageResult.ready),
  );
  // 읽기 실패에서 회복한 순간에만 현재 사진을 다시 연다. 사진만 실패하면 수동 재시도를 기다린다.
  const wasOffline = useRef(offline);
  useEffect(() => {
    if (wasOffline.current && !offline && forCurrentImage && !imageResult.ready)
      setImageResult(null);
    wasOffline.current = offline;
  }, [offline, forCurrentImage, imageResult]);
  const processFailed = !!row && isProcessingFailed(row);
  const unavailable = processFailed || imageFailed;
  const lookedAt = row !== undefined && opened.from !== null && visited.has(row.id);
  const rowPending =
    row !== undefined &&
    canDecide(row) &&
    !claimed.has(row.id) &&
    !lookedAt &&
    !locked &&
    !settlesHere;
  /**
   * 확정이 적용될 사진의 식별 (같은 번호라도 판정 기록이 바뀌면 다른 사진). 되돌리는 동안은 없다: 답이 온 뒤 새로 연
   * 사진처럼 처음부터 잰다. 두 번째 의견의 되돌리기는 기록 번호를 바꾸지 않으므로 번호만으로는 다시 재지 않는다.
   */
  const rowKey = row && !undoing && !offline ? photoKey(row.id, row.decisionRevision) : null;
  /**
   * 확정 보호가 기다리는 화면: 사진이 다 그려졌을 때. 처리하지 못한 사진을 열 수도 없으면 화면에 보이는 것은
   * 그 안내이고 할 수 있는 확정은 사유를 적은 불합격 마감뿐(서버가 합격을 거절한다)이므로, 안내가 보인 때부터 같은 0.4초를 잰다.
   */
  const gateShown = imageReady || (processFailed && imageFailed);
  // 불합격 키는 사진의 일부만 보여도 받는다. 종류 분류에는 늘 불합격인 키가 없다.
  const rejectKey = sorting ? undefined : 'f';
  const confirmGate = useConfirmGate(
    gateShown && rowKey !== null ? rowKey : null,
    undefined,
    rejectKey,
  );
  useEffect(() => {
    if (!confirmGate.open || confirmGate.refused) setArmed(null);
  }, [confirmGate.open, confirmGate.refused]);
  const takes = confirmGate.takes;
  /** 되돌리기 단추를 눌렀다 (Z는 undoOrDispute를 바로 부른다) */
  // 두 사람 확인에서 저장하지 못한 답의 사진이면, 지금 상태를 본 것으로 오늘의 안내에서 뺀다.
  const account = useAccount();
  useAnswerSeen(
    row
      ? { who: account?.username ?? '', projectId: project.id, run: run.id, photo: row.id }
      : null,
    confirmGate.rejectOpen,
  );
  const pressUndo = (target: InspectionRow) => {
    if (takes(undoAct(target))) undoOrDispute(target);
  };
  const guard = useMemo(
    () => ({ ...confirmGate, photo: gateShown ? rowKey : null }),
    [confirmGate, gateShown, rowKey],
  );
  closeGate.current = () => confirmGate.gate.hide();
  /** 되돌리기가 남기는 것은 합격이 아니다 (서버 verdicts 규칙 4·6): 불합격과 같은 조건이면 된다. 종류는 합격과 같이 묻는다. */
  const undoOpen = sorting ? confirmGate.open : confirmGate.rejectOpen;
  photoSeen.current = () => undoOpen && confirmGate.gate.current !== null;
  undoUnseen.current = !undoing && (confirmGate.covered || (imageFailed && !processFailed));
  /** 받지 않는 동안에는 되돌리기 단추도 꺼 둔다 */
  const undoWaits = !undoOpen && (undoHeld.current || disputeArmed === row?.id);
  useEffect(() => {
    if (undoOpen) undoHeld.current = false;
  }, [undoOpen]);
  // '이전'으로 연 사진의 되돌리기 단추가 옆 칸의 아래로 밀려 있으면 보이는 곳까지 올린다.
  const takeBack = useRef<HTMLDivElement>(null);
  const lookedBack = opened.from !== null && last?.rowId === opened.open;
  useEffect(() => {
    if (lookedBack) intoView(takeBack.current);
  }, [lookedBack, opened.open]);
  useLayoutEffect(() => {
    // 근거로 삼은 판정이 바뀌면 이전의 합격 대기와 마감 사유를 재사용하지 않는다.
    setArmed(null);
    if (askedOn.current !== row?.id) setDisputeArmed(null);
    askedOn.current = null;
    setClosureReason(draft ?? '');
  }, [locked, row?.id, row?.decisionRevision, run.policyRevision, draft]);
  const stage = useRef<StageHandle>(null);
  const sight = useReviewSight({
    projectId: project.id,
    stage,
    // 모델의 판단을 말하지 않는 사진에서는 모델이 표시한 자리도 말하지 않는다.
    area: useMemo(
      () => (row && !blind && !independent ? (inspectionOutlines(row).outlines[0] ?? null) : null),
      [row, blind, independent],
    ),
    retry: photoView.isFetching ? null : () => void photoView.refetch(),
  });
  const covered = showOverlay || painted;
  const seenFrom = useMemo(
    () => ({
      stage,
      smallest: sight.smallest,
      overlay: covered,
      clearPaint: painted ? clearPaint : undefined,
    }),
    [sight.smallest, covered, painted, clearPaint],
  );
  const disarm = useCallback(() => setArmed(null), []);
  /** 물은 합격에 Enter를 눌렀다 */
  const confirmArmed = useRef<(e: KeyboardEvent) => void>(() => undefined);
  const {
    press: pressPass,
    record: readSeen,
    notice: passNotice,
    ready: noticeRead,
  } = useSeenPass(
    seenFrom,
    armed !== null && armed === row?.id,
    disarm,
    undoing,
    (e) => void confirmArmed.current(e),
  );
  const passReady = pendingPass && noticeRead;
  const countKeys = rowPending && !unavailable ? Math.min(9, choices.length) : 0;
  const digitKeys = countKeys === 0 ? null : countKeys === 1 ? '1' : `1–${countKeys}`;
  const shortcutRows = check
    ? ownDecision
      ? SC.reviewSecondBlind(hasOverlay)
      : SC.reviewSecond(hasOverlay)
    : unavailable || locked || settlesHere
      ? SC.reviewUnavailable
      : rejectOnly
        ? SC.reviewRejectOnly(hasOverlay)
        : sorting
          ? SC.reviewSorting(digitKeys, hasOverlay)
          : SC.reviewBinary(hasOverlay);
  useShortcuts(
    'review',
    imageFailed
      ? shortcutRows
      : [
          ...shortcutRows,
          ...(showOverlay && !locked && !rejectOnly && row?.regionDecisions?.length
            ? RN.regionRows
            : []),
          ...RK.rows,
        ],
    imageFailed ? null : 'view',
  );
  const opinion = useMemo(
    () =>
      row && !sorting && !independent
        ? modelOpinion(
            isCarried(row) ? { ...row, decisionSourceRun: null } : row,
            project.task,
            normal,
          )
        : null,
    [row, sorting, independent, project.task, normal],
  );
  const confirmPass = passAsksTwice(row, opinion, changedNormal);
  // 두 사람 확인의 합격도 같은 조건에서 한 번 더 누른다.
  const checkGuard = {
    ...guard,
    seen: seenFrom,
    passAsks:
      row && !sorting && confirmPass
        ? (button: PassButton) => passConfirmation(row, opinion, changedNormal, normal, button)
        : null,
  };

  useLayoutEffect(() => {
    if (armed !== null) {
      root.current?.querySelector('.decide-armed')?.scrollIntoView({ block: 'nearest' });
    }
  }, [armed]);

  const decide = useCallback(
    (choice: { decision: string; label: string }, token: ConfirmToken) => {
      if (!imageReady || !row || !rowPending || undoing || processFailed) return;
      // 누른 순간의 사진과 지금 적용할 사진이 다르면(그사이 사진이 바뀌었으면) 버린다.
      if (token.photo !== rowKey || !confirmGate.gate.stillShown(token)) return;
      if (choice.decision === 'OK' && !passReady) return;
      // 불량 쪽 사진과 다 보지 않은 사진의 합격은 안내를 본 뒤의 Enter나 단추로만 기록한다. 다른 확정은 대기 중인
      // 합격을 지운다.
      const pressed = pressPass(!sorting && choice.decision === 'OK', confirmPass, token);
      if (pressed.ignored) return;
      if (pressed.ask) {
        setArmed(row.id);
        return;
      }
      setArmed(null);
      acted(sorting ? kindAct(choice.decision) : choice.decision);
      answers.current.set(row.id, choice.decision);
      record(row, choice, token.visibleMs, pressed.seen);
      // 단추로 확정하면 단추가 꺼져 초점이 body로 빠지므로, 키로 확정할 때와 같이 사진 보기에 둔다.
      focusStage(true);
      // 확정을 누르면 다음으로 확인할 사진으로 넘어간다.
      advance(row);
    },
    [
      imageReady,
      row,
      rowPending,
      undoing,
      record,
      advance,
      sorting,
      confirmPass,
      pressPass,
      passReady,
      processFailed,
      focusStage,
      rowKey,
      confirmGate.gate,
    ],
  );

  const press = confirmGate.press;
  confirmArmed.current = (e) => {
    const token = choices[0] && rowKey !== null ? press(e, rowKey) : null;
    if (token) decide(choices[0]!, token);
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const key = shortcutKey(e);
      if (key === null || e.altKey) return;
      // Ctrl+Z(Mac은 ⌘Z)는 되돌리기로 받는다. 다른 조합키는 브라우저에 맡긴다.
      const undoKey = (e.ctrlKey || e.metaKey) && !e.shiftKey && key === 'z';
      if ((e.ctrlKey || e.metaKey) && !undoKey) return;
      if (document.querySelector('[role="alertdialog"], [role="dialog"]')) return;
      // 키를 누르고 있으면 확정·되돌리기가 여러 장에 걸리므로 반복 입력은 받지 않는다 (이동만 반복한다).
      if (e.repeat && !['arrowright', 'arrowleft', 'j', 'k', '[', ']'].includes(key)) {
        e.preventDefault();
        return;
      }
      // 확대해 옮길 수 있는 사진에 초점이 있으면 방향키는 사진을 옮기는 키다 (사진 보기가 처리한다).
      // 끝에 닿아 더 옮기지 못해도 다음 사진으로 넘기지 않는다: 넘기기는 [ ]·J·K로 한다.
      const arrow = key === 'arrowright' || key === 'arrowleft';
      if (
        arrow &&
        (e.shiftKey || (t?.classList.contains('zs-viewport') && t.classList.contains('can-pan')))
      )
        return;
      // 두 사람 확인에서는 첫 확인의 키(확정·되돌리기·넘기기)를 받지 않는다: 동의·다른 의견은 그 화면이 받는다
      if (check) {
        if (e.key === 'Escape' && !e.defaultPrevented) {
          e.preventDefault();
          onClose();
        } else if (key === 'o' && hasOverlay) toggleOverlay();
        return;
      }
      // 이전·다음은 모든 작업 화면과 같은 [ ]도 받는다
      if (key === 'arrowright' || key === 'j' || key === ']') {
        e.preventDefault();
        openPhoto(following);
      } else if (key === 'arrowleft' || key === 'k' || key === '[') {
        e.preventDefault();
        openPhoto(previous);
      } else if (e.key === 'Escape') {
        // 단축키 목록 같은 창을 닫은 Esc는 그 창이 이미 처리했다: 한 장씩 확인까지 닫지 않는다.
        if (e.defaultPrevented) return;
        e.preventDefault();
        onClose();
      } else if (key === 'o' && hasOverlay) toggleOverlay();
      else if (key === 'z') {
        if (last && !lastLocked && undoOrDispute(last.row)) e.preventDefault();
        else if (!last && storing) {
          e.preventDefault();
          notify(ST.storing);
        }
      } else {
        const choice =
          !sorting && key === 'p' && !rejectOnly
            ? choices[0]
            : !sorting && key === 'f'
              ? choices[1]
              : sorting && /^[1-9]$/.test(key)
                ? choices[Number(key) - 1]
                : undefined;
        if (!choice || rowKey === null) return;
        // 확정 키는 사진을 본 뒤에만, 뗀 뒤에 다시 누를 때만 받는다. 받지 않은 키도 브라우저에 넘기지 않는다.
        e.preventDefault();
        const token = press(e, rowKey);
        if (token) decide(choice, token);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [
    openPhoto,
    previous,
    following,
    storing,
    notify,
    onClose,
    undoOrDispute,
    decide,
    sorting,
    rejectOnly,
    choices,
    last,
    lastLocked,
    check,
    hasOverlay,
    toggleOverlay,
    press,
    rowKey,
  ]);

  // 처음 열 때와 사진을 넘길 때마다 초점을 사진 보기에 둔다 (사진 보기는 사진 정보를 받은 뒤에 생긴다).
  const shownId = rows[at]?.id;
  const stageReady = imageReady ? 'ready' : 'wait';
  useEffect(() => {
    const frame = requestAnimationFrame(() => focusStage());
    return () => cancelAnimationFrame(frame);
  }, [focusStage, shownId, stageReady]);

  const closeLabel = returnToToday ? M.reviewToday : M.reviewClose;
  if (!row)
    return (
      <Card pad className="stack">
        <WithdrawalOfRun projectId={project.id} run={run.id} />
        <p>{M.reviewStartNone}</p>
        <div>
          <Button onClick={onClose}>{closeLabel}</Button>
        </div>
      </Card>
    );

  const { tone, text: word } = rowVerdict(row, sorting);
  const regionMode = blind
    ? 'blind'
    : !view || inspectionOutlines(row).offset === null
      ? 'unmapped'
      : !showOverlay
        ? 'hidden'
        : 'visible';
  const highlightedRegion =
    regionMode === 'visible' && highlight?.rowId === row.id ? highlight.index : null;
  const patch = row.candidates !== undefined;
  const confirmed = row.decision !== null && !row.decisionSourceRun && !row.needsReview;
  /** '이전'으로 되짚어 연, 이 창에서 판정한 사진 */
  const mine = opened.from !== null && last?.rowId === row.id;
  /** 다른 사람의 불합격이 남아 있는 사진의 합격은 판정이 아니라 다른 의견으로 기록된다 (서버 passRecords) */
  const passLabel = row.passRecords === 'disagreement' ? M.undoAsDisagreement : M.decideOk;
  const caution =
    !blind &&
    !independent &&
    !check &&
    !processFailed &&
    row.prediction &&
    row.confidence != null &&
    (sorting || ((project.task === 'goodbad' || project.task === 'kinds') && normal)) ? (
      <span className="small muted">
        <br />
        {RF.scoreCaution}
      </span>
    ) : null;
  /** 모델이 재검으로 보낸 이유. 그 뒤에 판정이 바뀌어 돌아온 사진이면 처음의 이유다. */
  const modelReason =
    !row.reason || (blind && !independent)
      ? null
      : opinion?.lean === 'unknown' &&
          project.task === 'anomaly' &&
          row.reason === 'low_confidence' &&
          row.failThreshold !== undefined
        ? RF.opinion.bandReview
        : reviewReason(row);
  /** 사진 위의 보류 안내가 이번 버전의 문장을 이미 말하는 때에는 짧은 표시로 쓴다 */
  const shownReason =
    modelReason &&
    !sorting &&
    !check &&
    !period?.label &&
    (run.automaticPassHeld ?? isHeld(project))
      ? shortHold(modelReason)
      : modelReason;
  /** 합격으로 판정했지만 지금은 재검인 사진: 무엇을 기다리는지가 지금의 이유다 */
  const stopped = !rejectOnly && !!row.recordedVerdict && !!row.handoutStop?.message;
  const again = rejectOnly
    ? row.decision === 'NG'
      ? null
      : carryNotice.recheckReason.record_unmatched
    : (returned ?? (opinionsDiffer(row) && isPending(row) ? RF.returned : null));
  /** 위에 다른 이유를 적었거나 확정한 사진이면 모델의 이유는 아래에 처음의 이유로 적는다 */
  const firstReason = again || stopped || (confirmed && !independent) ? shownReason : null;
  /** 이 창에서 저장한 판정: 이 사람이 누른 대로 센다 */
  const given = [...saved.keys()].map((id) => answers.current.get(id));
  const finished = !check && !more?.syncError && !undoing && closing;
  /** 확정할 것이 없는 마지막 사진: 단추 자리에서 마쳤다고 말한다. 되짚어 보는 사진은 endsOn이
   *  정한다. */
  const endsHere = finished && !rowPending && endsOn(opened, decided);
  return (
    <div
      className="review"
      ref={root}
      tabIndex={-1}
      aria-label={M.reviewTitle}
      // 확정을 받을 수 있는 사진 (브라우저 시험이 키를 누르기 전에 기다린다)
      data-confirm-photo={confirmGate.open && passReady ? (rowKey ?? undefined) : undefined}
    >
      <div className="row between review-head">
        <div className="row">
          <h2>
            {M.reviewTitle} · <span className="mono">{M.rowNo(row.id)}</span>
            {run.trial && (
              <>
                {' '}
                <Pill tone="warn">{O.trial.tag}</Pill>
              </>
            )}
          </h2>
          {period?.label && <span className="small">{period.label}</span>}
          {row.id === startId &&
            !claimed.has(row.id) &&
            (isPending(row)
              ? run.reviewClaims == null || run.reviewClaims[row.id] === 'mine'
              : rejectOnly && row.decision !== 'NG') &&
            assignment}
          {!check &&
            (!assignment || row.id !== startId) &&
            isPending(row) &&
            !claimed.has(row.id) &&
            run.reviewClaims?.[row.id] === 'mine' && (
              <HeldPhoto key={row.id} projectId={project.id} runId={run.id} row={row} />
            )}
          {runStatus && (
            <span
              role={runStatus.warning ? 'alert' : undefined}
              // 진행 안내는 검사가 끝나면 사라진다. 줄을 바꾸게 두면 그 순간 사진과 확정 단추가 올라간다.
              className={runStatus.warning ? undefined : 'review-progress'}
              title={runStatus.warning ? undefined : runStatus.text}
            >
              <Pill tone={runStatus.warning ? 'warn' : undefined}>{runStatus.text}</Pill>
            </span>
          )}
        </div>
        <div className="row">
          {!check && !more?.syncError && (!sorting || remaining > 0) && (
            <span className="review-remaining">
              {/* 확인하지 않은 불합격 사진이 있으면 남은 사진이 없다고 말하지 않는다 */}
              {left !== null &&
                (left > 0 || (!inFlight && !undoing && !unchecked)) &&
                RF.remaining(left)}
            </span>
          )}
          {!check && !more?.syncError && left !== null && tally.second > 0 && (
            <span className="small muted">{RL.waiting(tally.second, left)}</span>
          )}
          {!check && inFlight > 0 && (
            <span className="small muted" role="status">
              {RF.saving(inFlight)}
            </span>
          )}
          {!check && undoing && (
            <span className="small muted" role="status">
              {RF.undoing}
            </span>
          )}
          {advancing && (
            <span className="small muted" role="status">
              {rejecting ? RK.waitingReject : RK.waitingMore}
            </span>
          )}
          {/* 이전·다음은 사진 바로 위에 둔다: 옆 막대가 길어도 화면 아래로 밀리지 않는다 */}
          {!check && (
            <div className="review-nav" role="group" aria-label={SN.group}>
              <Button size="sm" disabled={!previous} onClick={() => openPhoto(previous)}>
                {M.reviewPrev} <kbd aria-hidden="true">[</kbd>
              </Button>
              <span
                className={read ? 'small muted' : 'small muted order-wait'}
                aria-hidden={read ? undefined : 'true'}
                title={direct ? M.reviewDirectHelp : M.reviewListHelp}
              >
                {read && direct ? M.reviewDirect : listLabel}
              </span>
              <span className="sr" aria-live="polite">
                {M.rowNo(row.id)}
              </span>
              <Button size="sm" disabled={!following} onClick={() => openPhoto(following)}>
                {M.reviewNext} <kbd aria-hidden="true">]</kbd>
              </Button>
            </div>
          )}
          <Button size="sm" onClick={onClose}>
            {closeLabel}
          </Button>
        </div>
      </div>
      <WithdrawalOfRun projectId={project.id} run={run.id} />
      <div className="review-notes">
        {more?.syncError && (
          <p className="small form-error" role="alert">
            {storageWarning(more.syncError) ?? M.changedReviewFailed}
          </p>
        )}
        {!check && otherClaim && (
          <p className="small" role="status" title={M.claimedByOther}>
            <Pill tone="warn">{confirmed ? M.otherUndo : M.otherClaim}</Pill>
          </p>
        )}
        {/* 두 사람 확인은 한 장씩 맡아 보므로 목록 순서를 말하지 않는다 */}
        {check || independent ? null : !read ? (
          <p className="small muted order-wait" aria-hidden="true">
            {M.reviewOrder}
          </p>
        ) : direct && !blind ? (
          <p className="small muted">{M.reviewDirectHelp}</p>
        ) : blind ? (
          <p className="small muted">{E.order.auditOrder}</p>
        ) : sorting && (unavailable || !rowPending) ? null : sorting ? (
          <p className="small muted">{M.sortingOrder}</p>
        ) : ranked ? (
          <p
            className="order-note"
            title={project.task === 'anomaly' ? E.order.anomalyHint : E.order.rankedHint}
          >
            <SortIcon /> {E.order.label}{' '}
            <b>{project.task === 'anomaly' ? E.order.anomalyRanked : E.order.ranked}</b>
          </p>
        ) : (
          <p className="small muted">{M.reviewOrder}</p>
        )}
        {!sorting &&
          !independent &&
          !blind &&
          !check &&
          (period?.label ? (
            <>
              {row.heldModelGood === true && <p className="held-note">{watchHistory.heldPhoto}</p>}
              {row.reason === 'reject_suspended' && (
                <p className="held-note">{watchHistory.heldReject}</p>
              )}
            </>
          ) : (
            <>
              <HeldNote project={project} held={run.automaticPassHeld ?? undefined} />
              <RunRejectNotice run={run} compact />
            </>
          ))}
        <ReviewedRegion
          task={project.task}
          key={row.id}
          row={row}
          showInput={!blind && !unavailable && imageReady}
        />
        {period?.label &&
        (project.task === 'location' || project.task === 'segmentation') &&
        (!period.modelId || period.modelId !== project.passEvidence?.modelId) ? (
          <p className="whole-photo-note" role="note">
            {watchHistory.entireImage}
          </p>
        ) : (
          locationUnreliable(project, { modelId: period?.modelId ?? run.modelId }) && (
            <p className="whole-photo-note" role="note">
              {W.reviewWholePhoto}
            </p>
          )
        )}
      </div>

      <div className="review-grid" ref={fit}>
        <div
          ref={confirmGate.viewport}
          className="review-image"
          onErrorCapture={(event) => {
            if ((event.target as Element).classList.contains('zs-paint')) marks.onError();
          }}
          aria-busy={!imageReady && !imageFailed}
        >
          {unsupported ? (
            <div className="stack review-image-failed">
              <p role="alert">{photoPreparation[unsupported]}</p>
            </div>
          ) : imageFailed ? (
            <div className="stack review-image-failed">
              <p role="alert" className="small">
                {withoutPhoto
                  ? RF.handled.title
                  : processFailed
                    ? `${M.photoLoadFailed} ${M.checkSource}`
                    : `${refusedPhoto(photoView.error) ?? M.photoLoadFailed} ${M.photoDecisionBlocked} ${M.missingOriginal}`}
              </p>
              {!withoutPhoto && (
                <Button
                  size="sm"
                  onClick={() => {
                    // 보관된 사진이 바뀌었으면 그 파일의 정보부터 다시 받는다.
                    void photoView.refetch();
                    setImageResult(null);
                    setArmed(null);
                  }}
                >
                  {common.retry}
                </Button>
              )}
            </div>
          ) : (
            <ReviewImage
              row={row}
              sight={sight.stageProps}
              overlay={showOverlay}
              paint={
                painted && !mapShown
                  ? view
                    ? viewUrl(row.id, 'base', true, view?.photoContent)
                    : shown(row, true, urls, ask)
                  : undefined
              }
              highlightedRegion={highlightedRegion}
              region={regionOn}
              view={view}
              src={imageSrc}
              viewUrl={viewUrl}
              layer={mapUrl ? <ExplanationLayer src={mapUrl} opacity={mapOpacity} /> : null}
              onLoad={() => setImageResult({ rowId: row.id, src: imageSrc, ready: true })}
              onError={() => {
                setImageResult({ rowId: row.id, src: imageSrc, ready: false });
                setArmed(null);
              }}
            />
          )}
          {!imageReady && !imageFailed && (
            <span className="review-loading small" role="status">
              {M.photoLoading}
            </span>
          )}
        </div>
        <Card key={row.id} pad className="stack review-side">
          {!check && <UnsavedNotice open={(id) => openPhoto({ open: id, from: null })} />}
          {offline && !readLost && (
            <p className="small warn" role="alert" data-keep-clear="">
              {readError.disconnected}
            </p>
          )}
          {/* 재검으로 온 이유는 파일 이름 바로 아래에 있고, 창이 낮아도 잘리거나 밀려 내려가지 않는다. */}
          <div className="review-top">
            <p className="mono name" title={row.name}>
              {row.name}
            </p>
            {stopped ? (
              <RecordedVerdict row={row} />
            ) : again || (modelReason && (!confirmed || independent)) ? (
              <p className="review-why small">
                <span className="muted">{RF.reasonTitle}</span> {again ?? shownReason}
              </p>
            ) : null}
            {isAuditSample(row) && (
              <p className="audit-mark">
                <span>
                  <Pill>{E.audit.tag}</Pill>
                </span>
                <span>{row.fieldAssignment?.percent === 100 ? E.audit.all : E.audit.why}</span>
              </p>
            )}
          </div>
          <div className="review-info">
            <div className="row review-verdict">
              <VerdictBadge tone={tone}>{word}</VerdictBadge>
              <WithdrawalMark projectId={project.id} run={run.id} photo={row.id} />
              {row.needsReview && <Pill tone="warn">{M.decisionRecheck}</Pill>}
              {patch && <Pill tone="warn">{M.experimentalTag}</Pill>}
              {!blind && !independent && project.task !== 'anomaly' && ranked && rank && (
                <Suspicion score={rank(row)} />
              )}
            </div>
            {/* 무엇이 합격을 막고 있는지는 낮은 창에서도 여는 때 보이도록 판정 바로 아래에 둔다. */}
            <RejectElsewhere projectId={project.id} row={row} />
            {!check && <CopyAway row={row} />}
            {definition.panel}
            {!check && !sorting && !run.trial && actsHere(row) && (
              <p className="small" role="note">
                {heldPass.actsHere}
              </p>
            )}
            {marks.controls}
            {imageReady && view?.region && (
              <RegionLegend region={view.region} on={regionOn} onChange={setRegionOn} />
            )}
            {mapShown && (
              <ExplanationControls
                on={mapOn}
                onChange={setMapOn}
                opacity={mapOpacity}
                onOpacity={setMapOpacity}
                state={map}
                otherPhoto={otherPhoto}
              />
            )}
            {!stopped && <RecordedVerdict row={row} reason={false} />}
            {!check && !confirmed && !rejectOnly && returnedWithoutCause(row) && (
              <p className="small" role="note">
                {RF.causeUnrecorded}
              </p>
            )}
            {!sorting && (check || isPending(row)) && <EarlierVerdict row={row} />}
            {changedNormal && !independent && !blind && !check && (
              <p className="small warn-text" role="note">
                {watchHistory.previous(normal)}
              </p>
            )}
            {sorting && !blind && !independent && !check && row.prediction && !processFailed && (
              <p className="small">
                {M.sortingPrediction(
                  M.sortedKind(row.prediction),
                  row.confidence == null ? null : scorePercentText(row.confidence),
                )}
                {caution}
              </p>
            )}
            {opinion && (
              <dl className="review-opinion">
                <dt>{RF.opinionTitle}</dt>
                <dd className={opinion.hidden ? 'muted' : undefined} title={opinion.exactLine}>
                  {opinion.line}
                  {caution}
                </dd>
                {firstReason && (
                  <>
                    <dt>{RF.firstReasonTitle}</dt>
                    <dd>{firstReason}</dd>
                  </>
                )}
              </dl>
            )}
            {patch && (
              <p className="small">
                <Pill tone="warn">{M.experimentalTag}</Pill> {M.experimentalNote}
              </p>
            )}
            {!opinion && firstReason && (
              <p className="small">
                {RF.firstReasonTitle} · {firstReason}
              </p>
            )}
            {row.readings && <Readings readings={row.readings} />}
            {imageReady && (
              <PhotoWindowLink href={urls.image(row.id, false, 2560)} name={row.name}>
                {M.openPreview}
              </PhotoWindowLink>
            )}
            {opinion?.exactLine && (
              <Fold summary={RF.exactOpinion}>
                <p className="small">{opinion.exactLine}</p>
              </Fold>
            )}
            {!blind && patch && <CandidateList row={row} />}
            {/* 확정·되돌리기와 그 키 안내는 첫 확인의 것이다 (두 사람 확인은 자기 칸에 A·D를 둔다) */}
            {!check && !locked && (
              <>
                {rowPending && !processFailed && !rejectOnly && imageReady && (
                  <p className="small muted">{M.decideNote}</p>
                )}
                {confirmed && canUndo(row) && (
                  <p className="small muted">
                    {row.undoRecords === 'disagreement'
                      ? M.undoDisagreementHint
                      : row.verdict === 'REVIEW'
                        ? M.undoHint
                        : M.undoAutomaticHint}
                  </p>
                )}
              </>
            )}
            <p className="small muted">{SC.more}</p>
          </div>
          {/* 확정 단추는 칸의 아래 끝에 붙어 있고, 위의 글이 길어지거나 안내가 나오면 .review-info가 줄어든다. */}
          {check ? (
            <div className="review-decide review-check">
              <ConfirmGuardContext.Provider value={checkGuard}>
                {imageReady && check}
              </ConfirmGuardContext.Provider>
              <DefinitionToggle definition={definition} />
            </div>
          ) : (
            <div className="review-decide">
              {processFailed && rowPending && (
                <form
                  className="stack"
                  data-keep-clear=""
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!rowPending || !closureReason.trim() || busy || rowKey === null) return;
                    if (withoutPhoto) {
                      acted('closure');
                      answers.current.set(row.id, 'handled');
                      close(row, closureReason.trim());
                      advance(row);
                      return;
                    }
                    const token = guard.point(rowKey, { reject: true, act: 'closure' });
                    if (!token) return;
                    acted('closure');
                    answers.current.set(row.id, 'NG');
                    record(
                      row,
                      {
                        decision: 'NG',
                        label: RF.closure.label,
                        closureReason: closureReason.trim(),
                      },
                      token.visibleMs,
                      readSeen(false),
                    );
                    advance(row);
                  }}
                >
                  <label className="field">
                    {withoutPhoto ? RF.handled.reason : RF.closure.reason}
                    <textarea
                      className="input"
                      maxLength={500}
                      value={closureReason}
                      onChange={(e) => setClosureReason(e.target.value)}
                    />
                  </label>
                  <div>
                    <Button
                      type="submit"
                      disabled={!closureReason.trim() || busy || !confirmGate.rejectOpen}
                    >
                      {withoutPhoto ? RF.handled.submit : RF.closure.submit}
                    </Button>
                  </div>
                </form>
              )}
              {row.closureReason && <p className="small">{RF.closure.line(row.closureReason)}</p>}
              {row.partCheck && !row.needsReview && (
                <p className="small">
                  {RF.partCheck(person(row.partCheck.by ?? null) || null, row.partCheck.note)}
                </p>
              )}
              {row.handled && (
                <p className="small">
                  {RF.handled.line(row.handled.note)}
                  <span className="muted">
                    {' '}
                    {RF.handled.by(person(row.handled.by), formatStampSeconds(row.handled.at))}
                  </span>
                </p>
              )}
              {/* 마친 뒤에는 정할 것이 없다. 펼쳐 둔 정의는 접을 수 있게 남긴다. */}
              {!settlesHere && (!endsHere || definition.open) && (
                <DefinitionToggle definition={definition} />
              )}
              {finished && (endsHere || rowPending) && (
                <ReviewEnd
                  waiting={!!(recheckLeft || unchecked || rejects.others)}
                  title={
                    given.length
                      ? RF.done(given.length, sorting ? null : answerCounts(given))
                      : RL.closeTitle
                  }
                  next={<NextRun projectId={project.id} run={run} takes={takes} />}
                  backLabel={returnToToday ? M.reviewToday : RF.doneBack}
                  backShort={returnToToday ? M.reviewToday : RF.doneBackShort}
                  onBack={() => {
                    if (takes('leave')) onClose();
                  }}
                >
                  {rejecting && rejects.others > 0 && (
                    <p className="small">{RF.rejectsHeld(rejects.others)}</p>
                  )}
                  {recheckLeft > 0 ? (
                    <ReviewWaits tally={{ ...tally, total: recheckLeft }} manager={manager} />
                  ) : unchecked ? (
                    <p className="small">
                      {RF.unchecked(unchecked.count)}{' '}
                      <Link
                        className="link"
                        to={`/p/${project.id}/operate/inspect/${run.id}`}
                        state={{ review: true, photoId: String(unchecked.first) }}
                      >
                        {RF.checkRejects}
                      </Link>
                    </p>
                  ) : (
                    [...saved.values()].some((r) => r.secondCheck === 'pending') && (
                      <p className="small">{RF.doneTeam}</p>
                    )
                  )}
                </ReviewEnd>
              )}
              {!processFailed && !settlesHere && !endsHere && (
                <div
                  className="row decide-buttons"
                  ref={kinds.group}
                  onScroll={sorting ? kinds.scrolled : undefined}
                  onPointerDownCapture={(e) => {
                    const off = (e.target as Element).closest('button')?.disabled;
                    if (off && rowPending && !undoing && !imageFailed && armed !== row.id)
                      confirmGate.tooSoon();
                  }}
                >
                  {choices.map((c, i) => {
                    const text = sorting
                      ? M.decideClass(c.label)
                      : i === 0
                        ? passLabel
                        : M.decideNg;
                    if (rejectOnly && c.decision !== 'NG') return null;
                    const key = sorting
                      ? i < 9
                        ? String(i + 1)
                        : undefined
                      : i === 0
                        ? RF.keyHint.pass
                        : RF.keyHint.fail;
                    const reject = !sorting && c.decision === 'NG';
                    return (
                      <button
                        key={c.decision}
                        type="button"
                        className={`btn decide-btn ${sorting ? 'kind' : i === 0 ? 'pass' : 'fail'}${
                          !sorting && i === 0 && armed === row.id ? ' armed' : ''
                        }`}
                        disabled={
                          undoing ||
                          !rowPending ||
                          !imageReady ||
                          !(reject ? confirmGate.rejectOpen : confirmGate.open) ||
                          (c.decision === 'OK' && !passReady)
                        }
                        aria-label={text}
                        aria-keyshortcuts={key}
                        aria-describedby={
                          rejectOnly
                            ? 'reject-only-note'
                            : !sorting && i === 0 && armed === row.id
                              ? 'decide-armed-note'
                              : undefined
                        }
                        // 다음 사진이 이미 열려도 이전 사진을 누른 입력은 이어받지 않는다: 누르기 시작한 순간에
                        // 보인 지 0.4초가 지난 사진에만 적용한다 (마우스·터치·단추의 Enter·Space 모두).
                        {...confirmButtonHandlers(guard, rowKey, (token) => decide(c, token), {
                          reject,
                          act: sorting ? kindAct(c.decision) : c.decision,
                        })}
                      >
                        <span>{sorting ? M.sortedKind(c.label) : text}</span>
                        {key && <kbd aria-hidden="true">{key}</kbd>}
                      </button>
                    );
                  })}
                </div>
              )}
              {rejectOnly && (
                <p className="small" id="reject-only-note">
                  {row.decision === 'NG' ? RF.rejectOnly.after : RF.rejectOnly.before}
                </p>
              )}
              <div className="decide-status small" role="status" data-place={LW.samePlace}>
                <PlaceNote by={confirmGate.refused} />
                {confirmGate.covered && rowPending && imageReady ? (
                  <span className="muted">{LW.notInView}</span>
                ) : confirmGate.early && rowPending && armed !== row.id ? (
                  <span className="muted">{RF.tooEarly}</span>
                ) : armed === row.id ? (
                  <span className="decide-armed" id="decide-armed-note">
                    {passNotice(
                      confirmPass
                        ? passConfirmation(row, opinion, changedNormal, normal, {
                            label: passLabel,
                          })
                        : null,
                      { label: passLabel },
                    )}
                  </span>
                ) : isCarried(row) && row.decision !== null ? (
                  <>
                    <strong>
                      {RF.carriedTitle(decisionWord(saidDecision(row) ?? '', sorting))}
                    </strong>
                    <span className="muted">{RF.carriedNote}</span>
                  </>
                ) : confirmed ? (
                  <>
                    <span className="decide-saved">
                      {RF.decidedLine(
                        word,
                        person(row.reviewer),
                        formatTimeOfDay(row.reviewedAt),
                        row.decision === 'REVIEW'
                          ? (!rejectOnly && row.secondCheck) || 'other'
                          : null,
                        returnedCause(row),
                      )}
                      <span className="saved-mark">
                        <CheckIcon size={14} /> {RF.saved}
                      </span>
                    </span>
                    {!canUndo(row) && !rejectOnly && <span className="muted">{RF.noUndo}</span>}
                    <span className="muted">
                      {!canUndo(row) ? null : !processFailed && tellsSecondCheck(run, row, mine) ? (
                        <CurrentSecondCheck projectId={project.id} run={run} row={row} />
                      ) : (
                        !mine && RF.savedNote
                      )}
                      {mine &&
                        canUndo(row) &&
                        row.undoRecords !== 'disagreement' &&
                        row.decision !== 'REVIEW' &&
                        ` ${ST.readOnly}`}
                    </span>
                    {opinion && overturned(opinion, saidDecision(row)) && (
                      <span>
                        <Pill tone="warn">{RF.overturned}</Pill>
                      </span>
                    )}
                    {/* 방금 확정한 사진이면 아래 '방금 확정' 줄의 되돌리기 하나만 둔다. */}
                    {last?.rowId !== row.id && canUndo(row) && (
                      <>
                        <Button
                          size="sm"
                          disabled={busy || offline || locked || undoWaits}
                          aria-describedby={
                            disputeArmed === row.id ? 'dispute-armed-note' : undefined
                          }
                          {...onePress(() => pressUndo(row))}
                        >
                          {row.undoRecords === 'disagreement' ? M.undoAsDisagreement : M.undo}
                        </Button>
                        {disputeArmed === row.id && (
                          <span className="decide-armed" id="dispute-armed-note">
                            {M.undoDisagreementArmed}
                          </span>
                        )}
                      </>
                    )}
                  </>
                ) : row.handled ? (
                  <span className="muted">{M.handledStatus}</span>
                ) : claimed.has(row.id) ? (
                  <span className="muted">{M.recording}</span>
                ) : lookedAt && isPending(row) ? (
                  <span className="muted">{ST.waitsAgain}</span>
                ) : withoutPhoto ? (
                  <span className="muted">{RF.handled.note}</span>
                ) : processFailed ? (
                  <span className="muted">
                    {sorting ? RF.failedSort : RF.failedPass}
                    {rowPending && <> {RF.closure.note}</>}
                  </span>
                ) : !rowPending && !locked && !settlesHere ? (
                  <span className="muted">{RF.notDecidable}</span>
                ) : null}
              </div>
              {manager && !sorting && (
                <LastSettlement
                  state={row.settlement}
                  photo={locked ? undefined : { projectId: project.id, run, row }}
                  takes={takes}
                />
              )}
              {settling.isSuccess && settling.variables.rowId === row.id && !settlesHere && (
                <AfterSettlement projectId={project.id} />
              )}
              {settlesHere && (
                <SettlePanel
                  key={`${row.id}-${row.decisionRevision}`}
                  {...settlementSides(row)}
                  busy={settling.isPending}
                  error={settling.variables?.rowId === row.id ? settling.error : null}
                  asks={{
                    guard: checkGuard,
                    state: row.settlement,
                    held: otherClaim
                      ? { projectId: project.id, photo: `${run.id}-${row.id}` }
                      : null,
                  }}
                  onSettle={(decision, reason, visibleMs, seen) =>
                    settling.mutate(
                      {
                        rowId: row.id,
                        decision,
                        reason,
                        guard: {
                          revision: row.decisionRevision,
                          policyRevision: run.policyRevision,
                          visibleMs,
                          seen,
                        },
                      },
                      {
                        // 양품으로 정리해도 불량 의견이 남아 있으면 합격이 아니다. 서버가 답한 상태를 말한다.
                        onSuccess: (settled) =>
                          void notify(
                            settled.decision === decision
                              ? M.settle.done(decisionWord(decision))
                              : settled.reasonCode === 'second_check_pending'
                                ? M.settle.waiting
                                : (recheckReason(settled) ?? carryNotice.unknownReason),
                          ),
                      },
                    )
                  }
                />
              )}
            </div>
          )}
          {!check && (
            <div
              ref={takeBack}
              className={last ? 'review-last small' : 'review-last small no-last'}
              role="status"
            >
              {last && (
                <>
                  <span>
                    {sorting && !last.row.closureReason
                      ? M.lastSorted(M.rowNo(last.rowId), last.label)
                      : last.row.decision === 'REVIEW'
                        ? M.lastWaiting(M.rowNo(last.rowId), last.label)
                        : M.lastRecorded(M.rowNo(last.rowId), last.label)}
                  </span>
                  <span className="row">
                    {canUndo(last.row) && (
                      <Button
                        size="sm"
                        disabled={busy || lastLocked || undoWaits}
                        title={
                          lastLocked
                            ? more?.syncError
                              ? M.changedReviewFailed
                              : M.otherUndo
                            : undefined
                        }
                        aria-describedby={
                          disputeArmed === last.rowId ? 'dispute-armed-last' : undefined
                        }
                        {...onePress(() => pressUndo(last.row))}
                      >
                        {last.row.undoRecords === 'disagreement' ? M.undoAsDisagreement : M.undo}{' '}
                        <kbd aria-hidden="true">Z</kbd>
                      </Button>
                    )}
                    {disputeArmed === last.rowId && (
                      <span className="decide-armed" id="dispute-armed-last" ref={intoView}>
                        {M.undoDisagreementArmed}
                      </span>
                    )}
                    {last.rowId !== row.id && (
                      <Button size="sm" onClick={clear}>
                        {M.dismiss}
                      </Button>
                    )}
                  </span>
                </>
              )}
            </div>
          )}
          {imageReady && !independent && (
            <CarryPanel
              projectId={project.id}
              runId={run.id}
              row={row}
              sorting={sorting}
              regionMode={regionMode}
              locked={locked}
              rejectOnly={rejectOnly}
              highlighted={highlightedRegion}
              onCompare={() => setArmed(null)}
              onHighlight={(index) => setHighlight({ rowId: row.id, index })}
              takes={takes}
            />
          )}
        </Card>
      </div>
    </div>
  );
}

/** 서버가 그린 사진 주소. 표시를 끄면 겹침 없는 사진(원본 그대로, 긴 변 2048 px)이다. lines는 색 없이 테두리만 그린다. */
function shown(
  row: InspectionRow,
  overlay: boolean | 'lines',
  urls: { image: (rowId: number, overlay: boolean, size?: number) => string },
  ask: string,
): string {
  const url = (overlay ? row.overlayPreviewUrl : row.previewUrl) ?? urls.image(row.id, !!overlay);
  return photoToCheck(
    overlay === 'lines' ? url.replace('overlay=true', 'overlay=true&paint=false') : url,
    ask,
  );
}

function CandidateList({ row }: { row: InspectionRow }) {
  const found = row.candidates ?? [];
  return (
    <div className="stack">
      <h3>{M.candidateTitle}</h3>
      {found.length === 0 ? (
        <p className="small muted">{M.candidateNone}</p>
      ) : (
        <ol className="small keylist">
          {found.slice(0, 12).map((c, i) => (
            <li key={`${c.x}:${c.y}:${i}`}>
              {M.candidateLine(
                i + 1,
                Math.round(c.x),
                Math.round(c.y),
                Math.round(c.width),
                Math.round(c.height),
                c.peakScore.toFixed(3),
              )}
            </li>
          ))}
        </ol>
      )}
      <p className="small muted">{M.candidateNote}</p>
    </div>
  );
}

/**
 * 검사 사진 보기 (공통 뷰어). 서버가 사진 보기 정보를 주면 바탕(긴 변 2048 px)을 먼저 보이고, 확대하면 보이는 자리만
 * 원본 해상도 조각으로 받는다. 분할 마스크·이상 영역 분포는 서버가 바탕·조각에 그리고, 박스·영역 테두리는 화면이 그려
 * 어느 배율에서나 한 화면 픽셀 굵기로 보인다. 정보를 주지 않는 이전 서버는 서버가 그린 줄인 사진만 보인다.
 */
export function ReviewImage({
  row,
  overlay,
  paint,
  highlightedRegion = null,
  region = false,
  view,
  src,
  viewUrl,
  onLoad,
  onError,
  layer = null,
  sight,
}: {
  row: InspectionRow;
  sight?: StageSight;
  overlay: boolean;
  paint?: string;
  /** 사진 위에 겹치는 그림 (모델이 본 곳). 사진을 불러오는 것과 따로 그린다. */
  layer?: ReactNode;
  highlightedRegion?: number | null;
  /** 검사 영역의 경계를 그린다 */
  region?: boolean;
  /** undefined는 아직 묻는 중, null은 조각을 주지 않는 서버 */
  view: InspectionPhotoView | null | undefined;
  src: string;
  onLoad: () => void;
  viewUrl: (
    rowId: number,
    part: 'base' | { level: number; col: number; row: number },
    overlay: boolean,
    content?: string | null,
  ) => string;
  onError: () => void;
}) {
  const tiles = useMemo<ZoomTiles | null>(
    () =>
      view
        ? {
            grid: {
              width: view.width,
              height: view.height,
              tileSize: view.tileSize,
              maxLevel: view.maxLevel,
            },
            url: (t) =>
              viewUrl(row.id, { level: t.level, col: t.col, row: t.row }, false, view.photoContent),
          }
        : null,
    [view, viewUrl, row.id],
  );
  if (view === undefined) return <div className="review-image-wait" aria-busy="true" />;
  if (!view)
    return (
      <ZoomStage
        fill
        {...sight}
        image={null}
        src={src}
        paintSrc={paint}
        alt={row.name}
        name={row.name}
        resetKey={`${row.id}`}
        adjustScope="inspection-review"
        pixels={null}
        onImageLoad={onLoad}
        onImageError={onError}
      >
        {layer}
      </ZoomStage>
    );
  const size = { width: view.width, height: view.height };
  return (
    <ZoomStage
      fill
      {...sight}
      image={size}
      src={src}
      paintSrc={paint}
      paintTile={
        paint
          ? (t) =>
              viewUrl(row.id, { level: t.level, col: t.col, row: t.row }, true, view.photoContent)
          : undefined
      }
      baseLongSide={view.baseLongSide}
      tiles={tiles}
      pixels={pixelsFor(viewUrl(row.id, 'base', false, view.photoContent), size, {
        fullResolution: view.baseLongSide >= Math.max(view.width, view.height),
      })}
      alt={row.name}
      name={row.name}
      resetKey={`${row.id}`}
      adjustScope="inspection-review"
      onImageLoad={onLoad}
      onImageError={onError}
    >
      {overlay && <Outlines row={row} size={size} highlighted={highlightedRegion} />}
      {layer}
      {region && view.region && <RegionOutline region={view.region} size={size} />}
    </ZoomStage>
  );
}

type OutlineBox = InspectionBox & { rotated?: Rotated | null };

/** 찾은 박스·영역의 테두리 (원본 픽셀 좌표). 선 굵기는 배율과 무관하게 화면 픽셀로 고정한다. */
function Outlines({
  row,
  size,
  highlighted,
}: {
  row: InspectionRow;
  size: { width: number; height: number };
  highlighted: number | null;
}) {
  const { outlines, offset } = inspectionOutlines(row);
  if (!outlines.length) return null;
  const selected = highlighted !== null && offset !== null ? offset + highlighted : -1;
  const order = outlines.map((_, i) => i);
  // 겹친 박스도 선택한 선이 다른 선 아래에 가리지 않게 마지막에 그린다.
  if (selected >= 0 && selected < order.length) order.push(...order.splice(selected, 1));
  return (
    <>
      <svg
        className="zs-outlines"
        viewBox={`0 0 ${size.width} ${size.height}`}
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {order.map((i) => {
          const b = outlines[i] as OutlineBox;
          const shape = b.rotated ? (
            <polygon
              points={corners(b.rotated)
                .map((p) => `${p.x},${p.y}`)
                .join(' ')}
            />
          ) : (
            <rect x={b.x} y={b.y} width={b.w} height={b.h} />
          );
          return (
            <g
              key={i}
              data-highlighted={
                i === selected && highlighted !== null ? highlighted + 1 : undefined
              }
              className={i !== selected && selected >= 0 ? 'secondary' : undefined}
            >
              <g className="halo">{shape}</g>
              <g className="line">{shape}</g>
            </g>
          );
        })}
      </svg>
      {/* '찾은 영역별 확인'의 줄과 같은 번호 */}
      {offset !== null &&
        outlines.slice(offset).map((b, i) => (
          <span
            key={i}
            className="zs-region-no"
            data-highlighted={highlighted === i || undefined}
            style={{ left: `${(b.x / size.width) * 100}%`, top: `${(b.y / size.height) * 100}%` }}
            aria-hidden="true"
          >
            {i + 1}
          </span>
        ))}
    </>
  );
}

/** 지금 사진의 불량 가능성: 순서가 왜 이런지 보이게 한다 (점수는 title) */
function Suspicion({ score }: { score: number | null }) {
  const level = suspicionLevel(score);
  if (!level || score === null) return null;
  return (
    <span
      className={`suspicion ${level} small`}
      title={level === 'must' ? E.order.mustTitle : E.order.score(Math.round(score * 100))}
    >
      {E.order.column} {E.order.level[level]}
    </span>
  );
}

/**
 * 검출·영역 분할에서 서버가 "위치를 충분히 찾지 못했다"고 판단한 모델(operatingEvidence.reason =
 * insufficient_localization)이면 표시된 위치를 믿지 말고 사진 전체를 보라고 말한다. 기준값은 서버가 정하고
 * 계약에 숫자로 주지 않으므로 화면은 사유만 읽는다. 근거의 모델과 검사의 모델이 다르면 말하지 않는다.
 */
export function locationUnreliable(
  project: Pick<Project, 'task' | 'passEvidence'>,
  run: Pick<InspectionRun, 'modelId'>,
): boolean {
  const e = project.passEvidence;
  return (
    (project.task === 'location' || project.task === 'segmentation') &&
    e?.reason === 'insufficient_localization' &&
    (e.modelId === null || e.modelId === run.modelId)
  );
}
