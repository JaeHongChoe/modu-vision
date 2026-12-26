import { usePersonName } from '../TeamSession';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import type { ExpertHost } from './ExpertSlot';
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
import { useLabelCheck } from './SecondLabel';
import { firstDecision } from './TodayQueue';
import { isInspectionCheck } from './SecondInspectionCheck';

/** 오늘에서 맡고 연 항목: 프로젝트 화면 위에 무엇을 맡았는지와 끝내는 단추를 둔다. */
export function ReviewAssignment({
  onPhoto = false,
  asFirst = false,
  labelReady = false,
  expertHost = null,
}: {
  onPhoto?: boolean;
  /** 두 사람 확인으로 맡은 사진을 첫 확인처럼 확정한다 (불합격만 저장되는 사진): 맡기 해제도 여기에 둔다 */
  asFirst?: boolean;
  labelReady?: boolean;
  expertHost?: ExpertHost | null;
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
  const editing = item?.kind === 'photo' || item?.kind === 'proposal' || expert ? item : null;
  const claim = useQuery({
    queryKey: [...keys.labelClaim(projectId), editing?.id],
    enabled: !!access && !!editing,
    queryFn: async () => {
      const list = await access!.queue(projectId, {
        summary: true,
        kind: editing!.kind,
        focus: editing!.id,
      });
      const current = list.items.find((row) => row.id === editing!.id && row.claimedBy);
      if (expert && (current?.reason !== editing!.reason || current?.at !== editing!.at))
        return null;
      return current ?? null;
    },
    refetchInterval: 30_000,
    gcTime: 0,
  });
  const noteId = useId();
  const [note, setNote] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [picked, setPicked] = useState<RejectReason[]>([]);
  const [tried, setTried] = useState(false);
  // 이름표의 두 사람 확인: 독립 표시를 내야 결정할 수 있고, 일치 점수를 여기서 본다.
  const labelCheck = useLabelCheck(projectId, item);
  const project = useProject(projectId).data;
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
  const save = useMutation({
    mutationFn: (action: Action['action']) =>
      access!.act(projectId, {
        item: item!.id,
        action,
        note,
        ...(expert && claim.data ? { expectedClaim: expectedClaim(claim.data) } : {}),
        ...(blind && action === 'disagree' ? { reasons: picked } : {}),
      }),
    onError: () => {
      void cache.invalidateQueries({ queryKey: ['review-queue', projectId] });
      if (expert) void claim.refetch();
    },
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ['review-queue', projectId] });
      await cache.invalidateQueries({ queryKey: ['label-quality', projectId] });
      navigate('/');
    },
  });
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
        <Pill>{Q.kinds[item.kind]}</Pill>
        <LinkButton disabled={save.isPending} onClick={() => save.mutate('release')}>
          {M.release}
        </LinkButton>
        {save.error && <FormError>{save.error.message}</FormError>}
      </div>
    );
  }
  if (onPhoto) return null;
  const place = (card: ReactNode) => (expertHost ? createPortal(card, expertHost.node) : card);
  const assignmentName = editing?.photoName && <bdi className="mono">{editing.photoName}</bdi>;
  if (editing && (claim.isError || !claim.data)) {
    if (claim.isPending)
      return place(
        <p className="small muted" role="status">
          {common.loading}
        </p>,
      );
    return place(
      <Card className="claim-bar">
        {assignmentName}
        {claim.isError ? (
          <>
            <span role="alert">{M.refreshFailed}</span>
            <LinkButton onClick={() => void claim.refetch()}>{common.retry}</LinkButton>
          </>
        ) : (
          <span role="status">{M.noLongerMine}</span>
        )}
        <Link className="link" to="/">
          {common.home}
        </Link>
      </Card>,
    );
  }
  const decision = firstDecision(item);
  const withNote = item.kind === 'expert' || item.kind === 'second';
  const below = Boolean(result?.below);
  const difference = result && reviewDifference(result, project);
  const noteNeeded = blind && ((rejecting && picked.includes('other')) || (!rejecting && below));
  const name = (cls: string) =>
    labelCheck.data?.task === 'anomaly' ? (anomalyNames[cls] ?? cls) : cls;
  const canDecide = !!result && labelReady && !save.isPending;
  const agree = () => {
    if (!canDecide) return;
    setTried(true);
    if (noteNeeded && !note.trim()) return;
    save.mutate('agree');
  };
  const reject = () => {
    if (!canDecide) return;
    setTried(true);
    if (!picked.length || (picked.includes('other') && !note.trim())) return;
    save.mutate('disagree');
  };
  const rejection = item.kind === 'photo' ? claim.data?.rejection : null;
  return place(
    <Card className="claim-bar" aria-labelledby="claim-title">
      <div className="meta">
        <p className="row">
          <strong id="claim-title">{expert && !shared ? E.localTitle : M.title}</strong>
          {(!expert || shared) && <Pill>{Q.kinds[item.kind]}</Pill>}
          {assignmentName}
        </p>
        {item.kind === 'second' && item.firstReviewer && !blind && (
          <p className="small">{M.firstBy(person(item.firstReviewer), decision)}</p>
        )}
        {item.reason && <p className="small">{M.reason(item.reason)}</p>}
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
      {withNote && (
        <div className="note">
          <label className="flabel" htmlFor={noteId}>
            {blind ? (noteNeeded ? D.noteRequired : D.noteOptional) : M.note}
          </label>
          <input
            id={noteId}
            className="input"
            value={note}
            maxLength={1000}
            required={noteNeeded}
            aria-invalid={tried && noteNeeded && !note.trim()}
            aria-describedby={noteId + '-hint'}
            onChange={(e) => setNote(e.target.value)}
          />
          <span className="hint" id={noteId + '-hint'}>
            {expert ? E.noteHint : blind && noteNeeded ? D.needNote : M.noteHint}
          </span>
        </div>
      )}
      <div className="acts">
        {item.kind === 'expert' && (
          <Button
            variant="primary"
            disabled={save.isPending || expertHost?.ready === false}
            onClick={() => save.mutate('resolve')}
          >
            {M.resolve}
          </Button>
        )}
        {item.kind === 'second' && !blind && (
          <>
            <Button
              variant="primary"
              disabled={save.isPending}
              onClick={() => save.mutate('agree')}
            >
              {M.agree}
            </Button>
            <Button disabled={save.isPending} onClick={() => save.mutate('disagree')}>
              {M.disagree}
            </Button>
          </>
        )}
        {blind &&
          (rejecting ? (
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
              <Button variant={below ? 'default' : 'primary'} disabled={!canDecide} onClick={agree}>
                {D.agree}
              </Button>
              <Button
                variant={below ? 'primary' : 'default'}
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
          <LinkButton disabled={save.isPending} onClick={() => save.mutate('release')}>
            {M.release}
          </LinkButton>
        )}
      </div>
      {tried && noteNeeded && !note.trim() && <FormError>{D.needNote}</FormError>}
      {save.error && <FormError>{save.error.message}</FormError>}
    </Card>,
  );
}
