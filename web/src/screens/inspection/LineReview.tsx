import { useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useLocation, useNavigate } from 'react-router-dom';
import { useApi, type Project } from '../../api';
import { isRevisionConflict } from '../../api/errors';
import type { LineConfirmation } from '../../api/generated';
import { expectedClaim, type QueueItem } from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { useShortcuts } from '../../components/ShortcutSheet';
import { LoadingBlock } from '../../components/StateMessage';
import { ZoomStage } from '../../components/ZoomStage';
import { common, inspection as I } from '../../messages';
import { queue as Q } from '../../messages.access';
import { lineReview as M, reviewFlow as R } from '../../messages.review';
import { shortcuts } from '../../messages.workscreen';
import { usePageTitle } from '../../usePageTitle';
import { useFitHeight } from '../data/useFitHeight';
import { LineIdentity, LinePending } from './LinePending';
import { useLineQueue } from './useLineQueue';

type Verdict = LineConfirmation['verdict'];
type Change = { item: QueueItem; body: LineConfirmation };

/** 라인 사진은 검사 묶음의 행 번호가 없다. 배정과 판정은 같은 결정 번호로 다시 대조한다. */
export function LineReview({ project, decisionId }: { project: Project; decisionId: string }) {
  const id = project.id;
  const api = useApi().projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  usePageTitle(Q.kinds.line, project.name);
  const { query, canInspect, enabled, first, current, total, open, shared } = useLineQueue(
    project,
    'line/' + decisionId,
  );
  const [image, setImage] = useState<'loading' | 'failed' | 'ready'>('loading');
  const [armed, setArmed] = useState<number | null>(null);
  const [saved, setSaved] = useState<Change | null>(null);
  const [pendingList, setPendingList] = useState(false);
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: 16, min: 300 });
  const leave = () => navigate('/');
  const release = useMutation({
    mutationFn: () =>
      api!.act(id, {
        item: 'line/' + decisionId,
        action: 'release',
        expectedClaim: current && expectedClaim(current),
      }),
    onSuccess: leave,
    onSettled: () => void cache.invalidateQueries({ queryKey: ['review-queue', id] }),
  });
  const save = useMutation({
    mutationFn: ({ body, item }: Change) =>
      api!.confirmLine!(
        id,
        decisionId,
        shared ? { ...body, expectedClaim: expectedClaim(item) } : body,
      ),
    onSuccess: (result, { item, body }) => {
      // 방금 확정한 사진은 대기 목록에서 사라진다. 되돌릴 때에는 저장된 판정의 번호를 쓴다.
      setSaved(
        body.verdict ? { item, body: { ...body, revision: result.overrideHistory.length } } : null,
      );
    },
    onSettled: async () => {
      await Promise.all(
        ['review-queue', 'decisions', 'project', 'projects', 'operations-status', 'results'].map(
          (key) => cache.invalidateQueries({ queryKey: key === 'projects' ? [key] : [key, id] }),
        ),
      );
    },
  });

  const failed = save.error || release.error;
  const busy = save.isPending || open.isPending || release.isPending;
  const item = saved?.item ?? (save.error || save.isPending ? save.variables?.item : current);
  const valid = enabled && /^[\w-]{1,128}$/.test(decisionId);
  const ready = valid && query.isFetchedAfterMount && !!item && item.id === 'line/' + decisionId;
  const revision = item?.revision;
  const mine = !shared || Boolean(current?.claimedBy);
  const canDecide =
    ready &&
    mine &&
    !saved &&
    !busy &&
    !failed &&
    !query.error &&
    image === 'ready' &&
    typeof revision === 'number' &&
    Number.isSafeInteger(revision) &&
    revision >= 0;
  const confirm = canDecide && armed === revision;
  const canUndo = ready && !!saved && !busy && !failed;
  const decide = (verdict: Verdict) => {
    if (!item) return;
    if (verdict === null) {
      if (canUndo && saved) save.mutate({ item, body: { verdict, revision: saved.body.revision } });
      return;
    }
    if (!canDecide) return;
    if (verdict === 'OK' && !confirm) {
      setArmed(revision);
      return;
    }
    setArmed(null);
    save.mutate({ item, body: { revision, verdict } });
  };
  useShortcuts(Q.kinds.line, shortcuts.lineReview, ready && image === 'ready' ? 'view' : null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.defaultPrevented ||
        e.altKey ||
        e.isComposing ||
        e.repeat ||
        busy ||
        (e.target instanceof HTMLElement &&
          (e.target.isContentEditable || e.target.closest('input,select,textarea'))) ||
        document.querySelector('[role="dialog"],[role="alertdialog"]')
      )
        return;
      const key = e.key.toLowerCase();
      if ((e.metaKey || e.ctrlKey) && (key !== 'z' || e.shiftKey)) return;
      if (key === 'escape') leave();
      else if (key === 'p') decide('OK');
      else if (key === 'f') decide('NG');
      else if (key === 'z') decide(null);
      else return;
      e.preventDefault();
    };
    const clearPass = () => setArmed(null);
    window.addEventListener('keydown', onKey);
    window.addEventListener('blur', clearPass);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('blur', clearPass);
    };
  });

  const { pathname } = useLocation();
  const reload = () => navigate(pathname, { replace: true });
  const photoName = item?.photoName || M.image;
  const error = failed ?? query.error ?? open.error;
  const header = (
    <div className="row between">
      <div className="row">
        <h1 className="h3">{Q.kinds.line}</h1>
        {enabled && !query.error && query.isFetchedAfterMount && !busy && total > 0 && (
          <span className="small muted">{M.more(total)}</span>
        )}
      </div>
      <div className="row">
        {ready && !saved && (
          <LinkButton
            disabled={busy}
            onClick={() => {
              setArmed(null);
              open.reset();
              setPendingList(true);
            }}
          >
            {M.list}
          </LinkButton>
        )}
        {shared && ready && current?.claimedBy && !saved && !failed && (
          <LinkButton disabled={busy} onClick={() => release.mutate()}>
            {Q.release}
          </LinkButton>
        )}
        <Button disabled={busy} onClick={leave}>
          {I.reviewToday}
        </Button>
      </div>
    </div>
  );
  return (
    <section className="screen inspection">
      <div className="review">
        {header}
        {pendingList && valid && (
          <LinePending
            id={id}
            current={'line/' + decisionId}
            claimed={shared && !!current?.claimedBy}
            busy={busy}
            error={open.error}
            select={(item) => open.mutate(item)}
            close={() => setPendingList(false)}
          />
        )}
        {!valid ? (
          <FormError>{canInspect ? M.unavailable : M.readOnly}</FormError>
        ) : !ready || !item ? (
          query.isFetching ? (
            <LoadingBlock />
          ) : (
            <Card pad className="stack">
              <FormError>{error?.message || M.unavailable}</FormError>
              {query.error && <Button onClick={() => void query.refetch()}>{common.retry}</Button>}
            </Card>
          )
        ) : (
          <div className="review-grid" ref={fit}>
            <div className="review-image" aria-busy={image === 'loading'}>
              {image === 'failed' ? (
                <div className="stack review-image-failed">
                  <p role="alert" className="small">
                    {I.photoLoadFailed} {I.photoDecisionBlocked} {M.missing}
                  </p>
                  <Button size="sm" onClick={() => setImage('loading')}>
                    {common.retry}
                  </Button>
                </div>
              ) : (
                <ZoomStage
                  fill
                  image={null}
                  losslessSource
                  src={api!.linePhotoUrl!(id, decisionId)}
                  name={photoName}
                  alt={photoName}
                  resetKey={decisionId}
                  adjustScope="inspection-review"
                  onImageLoad={() => setImage('ready')}
                  onImageError={() => {
                    setImage('failed');
                    setArmed(null);
                  }}
                />
              )}
              {image === 'loading' && (
                <span className="review-loading small" role="status">
                  {I.photoLoading}
                </span>
              )}
            </div>
            <Card pad className="stack review-side">
              <p className="mono name" title={photoName}>
                {photoName}
              </p>
              <div className="small">
                <LineIdentity item={item} />
                {item.partId && <p className="line-part">{M.part(item.partId)}</p>}
              </div>
              <p>{M.independent}</p>
              <div className="review-decide">
                <div className="row decide-buttons">
                  {(['OK', 'NG'] as const).map((v) => {
                    const pass = v === 'OK';
                    const key = pass ? R.keyHint.pass : R.keyHint.fail;
                    const label = pass ? I.decideOk : I.decideNg;
                    return (
                      <button
                        key={v}
                        type="button"
                        className={
                          'btn decide-btn ' + (pass ? (confirm ? 'pass armed' : 'pass') : 'fail')
                        }
                        disabled={!canDecide}
                        aria-label={label}
                        aria-keyshortcuts={key}
                        aria-describedby={pass && confirm ? 'line-pass-note' : undefined}
                        onKeyDown={(e) => {
                          if (e.repeat && (e.key === 'Enter' || e.key === ' ')) e.preventDefault();
                        }}
                        onClick={(e) => {
                          if (e.detail <= 1) decide(v);
                        }}
                      >
                        <span>{label}</span>
                        <kbd aria-hidden="true">{key}</kbd>
                      </button>
                    );
                  })}
                </div>
                <div className="decide-status small" role="status">
                  {save.isPending ? (
                    save.variables.body.verdict ? (
                      M.waiting
                    ) : (
                      R.undoing
                    )
                  ) : confirm ? (
                    <span className="decide-armed" id="line-pass-note">
                      {R.passArmedIndependent(R.keyHint.pass)}
                    </span>
                  ) : saved && !failed ? (
                    <strong>{M.saved(saved.body.verdict === 'OK')}</strong>
                  ) : null}
                </div>
              </div>
              {error && (
                <div className="stack">
                  <FormError>{isRevisionConflict(error) ? M.stale : error.message}</FormError>
                  <Button disabled={busy} onClick={reload}>
                    {M.reload}
                  </Button>
                </div>
              )}
              {saved && !failed ? (
                <>
                  <div className="row">
                    {first && first.id !== item.id && !query.error && (
                      <Button variant="primary" disabled={busy} onClick={() => open.mutate(first)}>
                        {M.next}
                      </Button>
                    )}
                    <Button disabled={!canUndo} aria-keyshortcuts="Z" onClick={() => decide(null)}>
                      {I.undo} <kbd>Z</kbd>
                    </Button>
                  </div>
                  {!busy && !error && total === 0 && <p role="status">{M.done}</p>}
                </>
              ) : (
                !mine &&
                !failed &&
                current && (
                  <Button disabled={busy} onClick={() => open.mutate(current)}>
                    {Q.claim}
                  </Button>
                )
              )}
              <p className="small muted">{M.notice}</p>
            </Card>
          </div>
        )}
      </div>
    </section>
  );
}
