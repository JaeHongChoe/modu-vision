import { PreparingRecords, preparingRecords, waitForRecords } from './recordPreparation';
import { usePersonName } from '../TeamSession';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import {
  correctionHold,
  type EditorPhoto,
  type ExpertHost,
  type RemovedMarksSeen,
} from './ExpertSlot';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { keys } from '../../api/hooks';
import { common } from '../../messages';
import { useApi, useCapabilities, useProject } from '../../api';
import type { Action } from '../../api/generated';
import { expectedClaim, type QueueItem } from '../../api/projectAccess';
import { REJECT_REASONS, type RejectReason } from '../../api/labelQuality';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { Pill } from '../../components/Tag';
import { reviewDifference, rowBelow, scoreText } from '../../domain/labelAgreement';
import { claim as M, queue as Q, expertCheck as E } from '../../messages.access';
import {
  anomalyNames,
  decide as D,
  reasons as REASONS,
  result as R,
} from '../../messages.labelQuality';
import { ask as AM, decide as RD, status as RS } from '../../messages.labelRequests';
import {
  answering as EA,
  extra as X,
  imported as IM,
  question as EQ,
  recorded as DONE,
  reduced,
  removal,
  wholePercent,
} from '../../messages.secondlabel';
import { formatDateTime } from '../../domain/format';
import { questionsKey, usePhotoQuestions } from './useQuestions';
import { useSecondPress, useSeenAtFullSize } from './useSeenAtFullSize';
import { useToast } from '../../components/Toast';
import { changeText, requestsKey } from './LabelRequest';
import { className } from './DefectBook';
import { removedMarks } from './removedMarks';
import { useLabelCheck } from './SecondLabel';
import { QUESTION_READ_MS } from '../../components/useReducedPhoto';
import { firstDecision } from './TodayQueue';
import { isInspectionCheck } from './SecondInspectionCheck';
import { ClaimEnded } from './ClaimEnded';

/** 이보다 긴 사진은 화면이 줄인 사진을 먼저 보인다. 원본을 받아야 원본 픽셀을 본 것이다. */
const PREVIEW = 2048;
const CLAIM_READ_MS = 30_000;

export async function readClaim<T>(request: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      request,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error(M.refreshFailed)), CLAIM_READ_MS);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}
const wholePage = { current: typeof document === 'undefined' ? null : document.body };

type Decision = { action: Action['action']; extraMarks?: 'add' | 'wrong' };

/** 오늘에서 맡고 연 항목: 프로젝트 화면 위에 무엇을 맡았는지와 끝내는 단추를 둔다. */
export function ReviewAssignment({
  onPhoto = false,
  asFirst = false,
  labelReady = false,
  expertHost = null,
  editorPhoto = null,
  marks = null,
}: {
  onPhoto?: boolean;
  /** 두 사람 확인으로 맡은 사진을 첫 확인처럼 확정한다 (불합격만 저장되는 사진): 맡기 해제도 여기에 둔다 */
  asFirst?: boolean;
  labelReady?: boolean;
  expertHost?: ExpertHost | null;
  editorPhoto?: EditorPhoto | null;
  /** 확정하면 지워질 표시 가운데 아직 보지 않은 것 (박스·영역 편집기가 알린다) */
  marks?: RemovedMarksSeen | null;
}) {
  const person = usePersonName();
  const { projectId = '' } = useParams();
  const item = (useLocation().state as { assignment?: QueueItem } | null)?.assignment;
  const api = useApi();
  const access = api.projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  // 첫 표시는 사진 편집기에서 저장하므로 오늘에서 받은 배정을 계속 사용하지 않는다.
  const shared = Boolean(useCapabilities().teamSettings);
  const expert = item?.kind === 'expert';
  const correction = item?.kind === 'correction' ? item.correction : null;
  const editing =
    item?.kind === 'photo' || item?.kind === 'proposal' || item?.kind === 'correction' || expert
      ? item
      : null;
  const claim = useQuery({
    ...waitForRecords,
    queryKey: [...keys.labelClaim(projectId), editing?.id],
    enabled: !!access && !!editing,
    queryFn: async () => {
      const list = await readClaim(
        access!.queue(projectId, {
          summary: true,
          kind: editing!.kind,
          focus: editing!.id,
        }),
      );
      const current = list.items.find((row) => row.id === editing!.id && row.claimedBy);
      if (expert && (current?.reason !== editing!.reason || current?.at !== editing!.at))
        return null;
      return current ?? null;
    },
    refetchInterval: CLAIM_READ_MS,
    gcTime: 0,
  });
  const noteId = useId();
  const [note, setNote] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [picked, setPicked] = useState<RejectReason[]>([]);
  const [tried, setTried] = useState(false);
  // 내 표시에만 있는 불량을 이름표에 더할지 묻는 중
  const [asking, setAsking] = useState(false);
  // 사유 없이 누른 단추 (이름표 확인 요청)
  const [unexplained, setUnexplained] = useState<'keep' | 'remove' | null>(null);
  // 표시 여럿을 지우는 확정이 기록되지 않은 까닭: 보지 않은 표시가 남았거나, 앞의 누르기에 이어 눌렀다.
  const [stopped, setStopped] = useState<'unseen' | 'soon' | null>(null);
  // 마지막으로 받은 누르기와, 받지 않은 것까지 친 마지막 누르기
  const presses = useRef({ taken: -Infinity, last: -Infinity });
  const toast = useToast();
  // 질문에 답하는 사람도 줄여 본 사진으로 답하지 않는다 (팀 서버). 메모는 자기 것이라 묻지 않는다.
  // 표시가 없는 사진은 전체를 보이며 연다. 가운데를 100%로 열면 물은 자리가 화면에 없어도 본 것이 된다.
  const answering = expert && shared;
  const project = useProject(projectId).data;
  // 한 장에 이름표가 하나인 사진을 양품으로 바꾸는 확정도 불량 표시를 지우는 일과 같다. 서버도 사유를 요구하고,
  // 줄여 본 사진으로 한 번에 확정하지 않는다.
  const toGood =
    correction?.proposal.kind === 'label' &&
    correction.proposal.label === (project?.task === 'anomaly' ? 'good' : project?.normalLabel) &&
    (correction.missed || correction.original.label !== correction.proposal.label);
  const looking = answering || toGood;
  const asked = usePhotoQuestions(projectId, looking ? item?.photoId : undefined).data;
  const showing = Boolean(looking && (editorPhoto?.shown || expertHost?.ready));
  const stage = useSeenAtFullSize(
    wholePage,
    !asked || Math.max(asked.width ?? 0, asked.height ?? 0) > PREVIEW,
    showing,
  );
  const second = useSecondPress(looking && !stage.seen);
  // 이름표의 두 사람 확인: 독립 표시를 내야 결정할 수 있고, 일치 점수를 여기서 본다.
  const labelCheck = useLabelCheck(projectId, item);
  const canInspect = Boolean(project?.access?.actions.includes('inspect'));
  const blind = Boolean(
    api.labelQuality &&
    item?.kind === 'second' &&
    item.source === 'photo' &&
    labelCheck.data?.supported !== false,
  );
  const result = labelCheck.isError ? null : (labelCheck.data?.result ?? null);
  const score = useRef<HTMLElement>(null);
  const scoredItem = result?.item;
  useEffect(() => {
    // 제출 단추가 사라져도 키보드로 점수와 다음 동작을 찾을 수 있어야 합니다.
    if (!scoredItem || !score.current) return;
    score.current.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  }, [scoredItem]);
  const source = (text: string) => (result?.imported ? IM.instead(text) : text);
  /** 오늘로 돌아갔을 때 보일 한 줄. 이름표 확인과 이름표 확인 요청만 알린다. */
  const outcome = (action: Action['action'], extraMarks?: 'add' | 'wrong') => {
    const agreed = action === 'agree';
    if (answering && action === 'resolve') {
      const text = DONE.answered(person(item.flaggedBy));
      return item.photoName ? DONE.line(item.photoName, text) : text;
    }
    if (!agreed && action !== 'disagree') return null;
    const photo = item?.photoName ?? labelCheck.data?.photo.name;
    let text: string | null = null;
    if (blind) {
      const only = result?.secondOnly?.length ?? 0;
      text = !agreed
        ? result?.imported
          ? DONE.rejectedImport
          : DONE.rejected
        : extraMarks === 'add'
          ? DONE.added(only)
          : extraMarks === 'wrong'
            ? DONE.disowned(only)
            : DONE.agreed;
      text = source(text);
    } else if (correction) {
      const { proposal } = correction;
      const marks = removedMarks(correction);
      text = !agreed
        ? DONE.kept
        : proposal.kind === 'label'
          ? DONE.changedTo(changeText(project?.task, correction))
          : proposal.kind === 'revise' || marks === 0
            ? DONE.changed
            : marks
              ? DONE.removed(marks)
              : DONE.removedAll;
    }
    return text && (photo ? DONE.line(photo, text) : text);
  };
  const save = useMutation({
    mutationFn: ({ action, extraMarks }: Decision): Promise<unknown> =>
      extraMarks
        ? api.labelQuality!.agree(projectId, { item: item!.id, extraMarks, note })
        : access!.act(projectId, {
            item: item!.id,
            action,
            note,
            ...((expert || correction) && claim.data
              ? { expectedClaim: expectedClaim(claim.data) }
              : {}),
            ...(blind && action === 'disagree' ? { reasons: picked } : {}),
            // 100%로 본 적 없이 불량을 양품으로 확정하면 그 배율을 기록에 남긴다
            ...(toGood && action === 'agree' && !stage.seen
              ? { reducedScale: Math.min(100, wholePercent(stage.scale)) }
              : {}),
          }),
    onError: () => {
      void cache.invalidateQueries({ queryKey: ['review-queue', projectId] });
      if (expert || correction) void claim.refetch();
    },
    onSuccess: async (_, { action, extraMarks }) => {
      // 답의 저장은 끝났다. 각 화면의 새 조회가 오늘 이동과 저장 안내를 늦추지 않게 한다.
      const refresh = (queryKey: readonly string[]) => cache.invalidateQueries({ queryKey });
      if (expert && action === 'resolve') {
        void refresh(['review-queue', projectId]);
        void refresh(['label-quality', projectId]);
        void refresh(questionsKey(projectId));
      } else {
        await refresh(['review-queue', projectId]);
        await refresh(['label-quality', projectId]);
        if (expert) await refresh(questionsKey(projectId));
      }
      if (correction || extraMarks === 'add') {
        // 확정하거나 내 표시를 더하면 이름표가 바뀐다. 자료와 결과의 현재 이름표를 다시 읽는다.
        for (const queryKey of [
          requestsKey(projectId),
          keys.dataset(projectId),
          keys.project(projectId),
          keys.results(projectId),
        ])
          await cache.invalidateQueries({ queryKey });
      }
      const line = outcome(action, extraMarks);
      if (line) toast(line);
      navigate('/');
    },
  });
  // 표시를 고쳐 저장하면 고치기 전의 거절 사유는 더 맞지 않는다.
  const refused = save.isError;
  const clearRefusal = save.reset;
  const revision = editorPhoto?.revision;
  const refusedAt = useRef(revision);
  useEffect(() => {
    if (!refused || revision === undefined) refusedAt.current = revision ?? refusedAt.current;
    else if (revision !== refusedAt.current) clearRefusal();
  }, [refused, revision, clearRefusal]);
  // 검사 사진의 두 사람 확인은 한 장씩 확인 화면 옆 칸이 받는다 (동의·다른 의견·위치·다음 장)
  if (
    !access ||
    !item ||
    item.kind === 'line' ||
    (isInspectionCheck(item) && canInspect && !asFirst)
  )
    return null;
  // 한 장씩 확인에서는 화면에 연 사진이 배정과 맞을 때만 제목 옆에 표시한다.
  if (
    item.kind === 'inspection' ||
    item.kind === 'blocked' ||
    (asFirst && isInspectionCheck(item))
  ) {
    if (!onPhoto) return null;
    return (
      <div className="claim-bar claim-photo small">
        <strong>{M.title}</strong>
        <Pill>{item.disputed ? Q.disputed : Q.kinds[item.kind]}</Pill>
        <LinkButton disabled={save.isPending} onClick={() => save.mutate({ action: 'release' })}>
          {M.release}
        </LinkButton>
        {save.error && <FormError>{save.error.message}</FormError>}
      </div>
    );
  }
  if (onPhoto) return null;
  const place = (card: ReactNode) => (expertHost ? createPortal(card, expertHost.node) : card);
  const assignmentName = editing?.photoName && <bdi className="mono">{editing.photoName}</bdi>;
  if (editing && preparingRecords(claim.failureReason)) return place(<PreparingRecords />);
  if (editing && (claim.isError || !claim.data)) {
    if (claim.isPending)
      return place(
        <p className="small muted" role="status">
          {common.loading}
        </p>,
      );
    if (!claim.isError)
      return place(<ClaimEnded projectId={projectId} item={editing} name={assignmentName} />);
    return place(
      <Card className="claim-bar">
        {assignmentName}
        <span role="alert">{M.refreshFailed}</span>
        <LinkButton onClick={() => void claim.refetch()}>{common.retry}</LinkButton>
        <Link className="link" to="/">
          {common.home}
        </Link>
      </Card>,
    );
  }
  const decision = firstDecision(item);
  const removing = correction?.proposal.kind === 'no_defect';
  const hold = correction
    ? (correctionHold(expertHost, editorPhoto) ??
      // 편집기가 지울 표시의 자리를 알리기 전에는 보았는지 알 수 없다
      (removing && !expertHost && (marks?.unseen ?? null) === null ? 'photo' : null))
    : null;
  const withNote = item.kind === 'expert' || item.kind === 'second' || Boolean(correction);
  const below = Boolean(result?.below);
  const difference = result && reviewDifference(result, project);
  const secondOnly = (result?.secondOnly ?? []).map(
    (index) => (result?.secondBoxes?.length ? result.secondBoxes : result?.secondRegions)?.[index],
  );
  const noteNeeded = blind && ((rejecting && picked.includes('other')) || (!rejecting && below));
  const name = (cls: string) =>
    labelCheck.data?.task === 'anomaly' ? (anomalyNames[cls] ?? cls) : cls;
  const canDecide = !!result && labelReady && !save.isPending;
  const agree = () => {
    if (!canDecide) return;
    setTried(true);
    if (noteNeeded && !note.trim()) return;
    // 나만 찾은 불량은 더하거나 틀렸다고 답해야 동의가 끝난다
    if (secondOnly.length) return setAsking(true);
    save.mutate({ action: 'agree' });
  };
  // 불량 표시를 지우는 확정은 원래 이름표 유지처럼 사유가 있어야 한다. 고치기에서 지워지는지는 서버가 세어 알린다.
  const deletes = Boolean(
    correction &&
    (correction.proposal.kind === 'no_defect'
      ? removedMarks(correction) !== 0
      : toGood || (save.error as { code?: string } | null)?.code === 'correction_reason_required'),
  );
  const shortNote = note.trim().length < AM.minReason;
  const confirmChange = ({ timeStamp }: { timeStamp: number }) => {
    if (deletes && shortNote) return setUnexplained('remove');
    if (removing && marks && marks.total > 1) {
      // 다음 표시로 넘어가는 누르기는 마지막으로 받은 누르기에서 잰다. 받지 않은 것까지 재면 조금 빠르게 누르는
      // 사람은 끝내 넘어가지 못한다. 기록하는 누르기는 모든 누르기에서 잰다. 이어 누른 끝이 확정이 되지 않는다.
      // 처리한 때가 아니라 누른 때로 잰다. 화면이 멈춘 동안 쌓인 누르기도 이어 누른 것이다.
      const { taken, last } = presses.current;
      const goesOn = Boolean(marks.unseen);
      const soon = timeStamp - (goesOn ? taken : last) < QUESTION_READ_MS;
      presses.current = { taken: soon ? taken : timeStamp, last: timeStamp };
      setStopped(goesOn ? 'unseen' : soon ? 'soon' : null);
      if (goesOn && !soon) marks.openNext();
      if (goesOn || soon) return;
    }
    if (toGood) return second.press(() => save.mutate({ action: 'agree' }));
    save.mutate({ action: 'agree' });
  };
  const reject = () => {
    if (!canDecide) return;
    setTried(true);
    if (!picked.length || (picked.includes('other') && !note.trim())) return;
    save.mutate({ action: 'disagree' });
  };
  const keepOriginal = () => {
    if (shortNote) return setUnexplained('keep');
    save.mutate({ action: 'disagree' });
  };
  const shortAnswer = answering && shortNote;
  const unseen = answering ? EA : removal.good;
  const answer = () => {
    setTried(true);
    if (shortAnswer) return;
    if (answering) return second.press(() => save.mutate({ action: 'resolve' }));
    save.mutate({ action: 'resolve' });
  };
  const rejection = item.kind === 'photo' ? claim.data?.rejection : null;
  // 오늘은 언제나 남은 요청의 첫 건을 연다. 장수는 서버가 센 이 묶음의 남은 수다.
  const remaining = shared ? (claim.data?.group?.total ?? 0) : 0;
  return place(
    <Card className="claim-bar" aria-labelledby="claim-title">
      <div className="meta">
        <p className="row">
          <strong id="claim-title">{expert && !shared ? E.localTitle : M.title}</strong>
          {(!expert || shared) && (
            <Pill>{correction ? RD.title : item.disputed ? Q.disputed : Q.kinds[item.kind]}</Pill>
          )}
          {assignmentName}
          {remaining > 1 && <span className="muted">{M.order(remaining)}</span>}
        </p>
        {item.kind === 'second' && item.firstReviewer && !blind && (
          <p className="small">{M.firstBy(person(item.firstReviewer), decision)}</p>
        )}
        {correction && (
          <>
            <p className="row">
              <strong>{changeText(project?.task, correction)}</strong>
              {correction.missed && <Pill tone="bad">{AM.missed}</Pill>}
            </p>
            {item.flaggedBy && <p className="small">{RS.asked(person(item.flaggedBy))}</p>}
          </>
        )}
        {answering && item.flaggedBy && (
          <p className="small">{EQ.asked(person(item.flaggedBy), formatDateTime(item.at) ?? '')}</p>
        )}
        {item.reason && (
          <p className={answering ? undefined : 'small'}>
            {answering ? EQ.askedText(item.reason) : M.reason(item.reason)}
          </p>
        )}
        {correction && (
          <p className="small muted">
            {hold
              ? RD.hold[hold]
              : correction.proposal.kind === 'revise'
                ? RD.reviseLead
                : correction.proposal.kind === 'no_defect' && deletes
                  ? removal.lead
                  : RD.lead}
          </p>
        )}
        {rejection && (
          <div className="small lq-rejection" role="note">
            <p>
              <strong>{D.rejected(person(rejection.by))}</strong>
            </p>
            <p>{D.rejectedReasons(rejection.reasons.map((r) => REASONS[r].name).join(', '))}</p>
            {rejection.note && <p>{rejection.note}</p>}
            {rejection.previousLabel && (
              <p>
                {D.previousLabel(
                  project?.task === 'anomaly'
                    ? (anomalyNames[rejection.previousLabel] ?? rejection.previousLabel)
                    : rejection.previousLabel,
                )}
              </p>
            )}
          </div>
        )}
        {blind &&
          (result ? (
            <div className="lq-claim-score">
              <p className="small">
                <strong ref={score} tabIndex={-1}>
                  {D.scoreLine(
                    scoreText(result.overall, result.threshold),
                    scoreText(result.threshold, result.threshold),
                  )}
                </strong>
              </p>
              <ul className="lq-chips" aria-label={R.title}>
                {result.classes.map((row) => {
                  const bad = rowBelow(row, result.threshold);
                  return (
                    <li key={row.cls}>
                      <Pill tone={bad ? 'bad' : 'ok'}>
                        {name(row.cls)} {scoreText(row.score, result.threshold)}
                        {difference === 'first' && row.missedByFirst > 0
                          ? ` · ${R.missedByFirst(row.missedByFirst)}`
                          : ''}
                      </Pill>
                    </li>
                  );
                })}
                {result.classes.length === 0 && <li className="small muted">{R.allClear}</li>}
              </ul>
              {below && !rejecting && <p className="small lq-miss">{D.belowHint}</p>}
            </div>
          ) : (
            <p className="small muted">{D.waiting}</p>
          ))}
        {blind && (
          <Link className="small" to={'/p/' + projectId + '/label-quality'}>
            {D.book}
          </Link>
        )}
      </div>
      {blind && rejecting && (
        <fieldset className="lq-reasons">
          <legend className="flabel">{D.reasonsLegend}</legend>
          {REJECT_REASONS.map((code) => (
            <label key={code} className="check" title={REASONS[code].hint}>
              <input
                type="checkbox"
                checked={picked.includes(code)}
                onChange={(e) =>
                  setPicked(e.target.checked ? [...picked, code] : picked.filter((c) => c !== code))
                }
              />
              {REASONS[code].name}
            </label>
          ))}
          <span className="hint">{D.reasonsHint}</span>
          {tried && !picked.length && <FormError>{D.needReason}</FormError>}
        </fieldset>
      )}
      {asking && (
        <fieldset className="lq-extra" aria-describedby={noteId + '-extra'}>
          <legend className="flabel">
            {source(
              X.question(
                secondOnly.length,
                [...new Set(secondOnly.map((m) => (m ? className(result?.task ?? '', m.cls) : '')))]
                  .filter(Boolean)
                  .join(', '),
              ),
            )}
          </legend>
          <span className="hint" id={noteId + '-extra'}>
            {X.hint}
          </span>
        </fieldset>
      )}
      {withNote && !asking && (!blind || result) && (
        <div className="note">
          <label className="flabel" htmlFor={noteId}>
            {blind
              ? noteNeeded
                ? D.noteRequired
                : D.noteOptional
              : correction
                ? deletes
                  ? removal.noteRequired
                  : RD.note
                : answering
                  ? EA.note
                  : M.note}
          </label>
          <input
            id={noteId}
            className="input"
            value={note}
            maxLength={1000}
            required={noteNeeded || deletes || answering}
            aria-invalid={
              (tried && ((noteNeeded && !note.trim()) || shortAnswer)) ||
              Boolean(unexplained && shortNote)
            }
            aria-describedby={noteId + '-hint'}
            onChange={(e) => setNote(e.target.value)}
          />
          <span className="hint" id={noteId + '-hint'}>
            {expert
              ? answering
                ? EA.hint(person(item.flaggedBy))
                : E.noteHint
              : correction
                ? deletes
                  ? correction.proposal.kind === 'label'
                    ? removal.goodHint
                    : removal.noteHint
                  : RD.noteHint
                : blind && noteNeeded
                  ? D.needNote
                  : M.noteHint}
          </span>
        </div>
      )}
      <div className="acts">
        {item.kind === 'expert' && (
          <Button
            variant="primary"
            disabled={save.isPending || (answering ? !showing : expertHost?.ready === false)}
            onClick={answer}
            onKeyDown={(e) => e.repeat && e.preventDefault()}
          >
            {answering ? EA.send : M.resolve}
          </Button>
        )}
        {correction && (
          <>
            {/* 모델이 찾지 못한 불량을 양품으로 바꾸거나 불량 표시를 지울 수 있는 쪽을 권하는 단추로 두지 않는다 */}
            <Button
              variant={
                correction.missed || correction.proposal.kind !== 'label' || (deletes && shortNote)
                  ? undefined
                  : 'primary'
              }
              disabled={save.isPending || Boolean(hold)}
              onClick={confirmChange}
              // Enter를 누르고 있는 동안 이어지는 누르기는 새 결정이 아니다
              onKeyDown={(e) => e.repeat && e.preventDefault()}
            >
              {RD.confirm}
            </Button>
            <Button disabled={save.isPending || Boolean(hold)} onClick={keepOriginal}>
              {RD.keep}
            </Button>
          </>
        )}
        {item.kind === 'second' && !blind && (
          <>
            <Button
              variant="primary"
              disabled={save.isPending}
              onClick={() => save.mutate({ action: 'agree' })}
            >
              {M.agree}
            </Button>
            <Button disabled={save.isPending} onClick={() => save.mutate({ action: 'disagree' })}>
              {M.disagree}
            </Button>
          </>
        )}
        {blind &&
          (asking ? (
            <>
              <Button
                disabled={!canDecide}
                onClick={() => save.mutate({ action: 'agree', extraMarks: 'add' })}
              >
                {X.add}
              </Button>
              <Button
                disabled={!canDecide}
                onClick={() => save.mutate({ action: 'agree', extraMarks: 'wrong' })}
              >
                {X.wrong}
              </Button>
              <Button
                variant="ghost"
                disabled={save.isPending}
                onClick={() => {
                  setAsking(false);
                  save.reset();
                }}
              >
                {X.cancel}
              </Button>
            </>
          ) : rejecting ? (
            <>
              <Button variant="danger" disabled={!canDecide} onClick={reject}>
                {D.reject}
              </Button>
              <Button
                disabled={save.isPending}
                onClick={() => {
                  setRejecting(false);
                  setTried(false);
                }}
              >
                {D.cancel}
              </Button>
            </>
          ) : (
            <>
              <Button
                variant={result && !below ? 'primary' : 'default'}
                disabled={!canDecide}
                onClick={agree}
              >
                {D.agree}
              </Button>
              {/* 두 표시가 다르면 어느 쪽도 권하지 않는다 */}
              <Button
                disabled={!canDecide}
                onClick={() => {
                  setRejecting(true);
                  setTried(false);
                  if (!picked.length && difference === 'first') setPicked(['missed_defect']);
                }}
              >
                {D.rejectStart}
              </Button>
            </>
          ))}
        {(!expert || shared) && (
          <LinkButton disabled={save.isPending} onClick={() => save.mutate({ action: 'release' })}>
            {M.release}
          </LinkButton>
        )}
      </div>
      {tried && noteNeeded && !note.trim() && <FormError>{D.needNote}</FormError>}
      {tried && shortAnswer && <FormError>{EA.need}</FormError>}
      {second.warned && !shortNote && (
        <div className="lq-reduced" role="alert">
          <p>{stage.scale < 1 ? unseen.small(stage.scale) : unseen.loading}</p>
          {stage.scale < 1 && (
            <Button size="sm" onClick={stage.showActual}>
              {reduced.actual}
            </Button>
          )}
        </div>
      )}
      {unexplained && shortNote && (
        <FormError>
          {unexplained !== 'remove'
            ? RD.needNote
            : correction?.proposal.kind === 'label'
              ? removal.needGoodNote
              : removal.needNote}
        </FormError>
      )}
      {stopped && marks && marks.unseen !== null && (
        <p className={marks.unseen ? 'small lq-press lq-miss' : 'small lq-press'} role="alert">
          {marks.unseen
            ? removal.unseen(marks.unseen, marks.total)
            : stopped === 'soon'
              ? removal.tooSoon
              : removal.allSeen}
        </p>
      )}
      {save.error && <FormError>{save.error.message}</FormError>}
    </Card>,
  );
}
