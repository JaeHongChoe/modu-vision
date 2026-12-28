import { useState } from 'react';
import { ApiError, useCanAdminister } from '../../api';
import { fullSettings, type LineOriginalStatus } from '../../api/lineOriginals';
import { useLineOriginalStatus, useSaveLineOriginals } from '../../api/lineOriginalsHooks';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { ProgressBar } from '../../components/ProgressBar';
import { LoadingBlock } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import { formatUnix } from '../../domain/format';
import { diskRate, diskSize } from '../../messages.lifecycle';
import { lineLimitBody, lineOriginals as M } from '../../messages.lineOriginals';
import { ReadFailure } from '../StorageReadNotice';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';
import { useSettingsAnchor } from './useSettingsAnchor';

type Fields = { days: string; limit: string; passes: boolean; passDays: string; passLimit: string };
type Draft = Fields & { seen: LineOriginalStatus['settings'] };

/** 입력한 값을 서버에 보낼 설정으로 바꾼다. 한도를 비우면 기본 한도이다. */
export function readDraft({ days, limit, passes, passDays, passLimit }: Fields) {
  const whole = (text: string, most: number) =>
    /^\d+$/.test(text.trim()) && Number(text) >= 1 && Number(text) <= most ? Number(text) : null;
  const size = (text: string) => (text.trim() === '' ? null : whole(text, 100_000));
  const period = { days: whole(days, 3650), passDays: whole(passDays, 3650) };
  return {
    next: {
      days: period.days ?? 0,
      gigabytes: size(limit),
      passes,
      passDays: period.passDays ?? 0,
      passGigabytes: size(passLimit),
    },
    daysValid: period.days !== null,
    passDaysValid: period.passDays !== null,
    limitValid: limit.trim() === '' || size(limit) !== null,
    passLimitValid: passLimit.trim() === '' || size(passLimit) !== null,
  };
}

/**
 * 저장하면 이미 보관한 사진이 지워질 수 있는지.
 * 기본 한도는 디스크 크기에 따라 달라 화면이 알 수 없으므로, 기본값으로 되돌리는 것은 줄이는 것으로 본다.
 */
export function keepsLess(
  change: LineOriginalStatus['settings'],
  s: Pick<LineOriginalStatus, 'settings' | 'limitBytes'> & { passes: { limitBytes: number } },
) {
  const next = fullSettings(change);
  const now = fullSettings(s.settings);
  const smaller = (to: number | null, from: number | null, applied: number) =>
    to === null ? from !== null : to * 1024 ** 3 < applied;
  if (next.days < now.days || smaller(next.gigabytes, now.gigabytes, s.limitBytes)) return true;
  if (!now.passes) return false;
  return (
    !next.passes ||
    next.passDays < now.passDays ||
    smaller(next.passGigabytes, now.passGigabytes, s.passes.limitBytes)
  );
}

export function LineOriginalsCard({
  projectId,
  targetKnown,
}: {
  projectId: string;
  targetKnown: boolean;
}) {
  const status = useLineOriginalStatus(projectId);
  const admin = useCanAdminister();
  useSettingsAnchor('line-photos-title', !status.isPending);
  const s = status.data;
  return (
    <Card
      pad
      className="stack"
      aria-labelledby="line-photos-title"
      {...cardHelpProps('linePhotos')}
    >
      <div className="row between">
        <h3 id="line-photos-title" tabIndex={-1}>
          {M.title}
        </h3>
        <CardHelpLink card="linePhotos" />
      </div>
      <p className="small muted">{M.lead}</p>
      {status.isPending && <LoadingBlock text={M.loading} />}
      {status.isError && (
        <ReadFailure
          error={status.error}
          message={M.failed}
          onRetry={() => void status.refetch()}
        />
      )}
      {s && !status.isError && (
        <>
          {s.level !== 'ok' && (
            <WarningBox
              tone="warn"
              title={M.levels[s.level].title}
              body={lineLimitBody(s.level, s.daysToLimit)}
            />
          )}
          {s.check && !s.check.ledgerRead && (
            <WarningBox
              tone="warn"
              title={s.check.off ? M.cleanupOff.title(s.check.off.project) : M.ledgerUnread.title}
              body={
                s.check.off
                  ? M.cleanupOff.body(formatUnix(s.check.at) ?? M.notMeasured, s.check.off.message)
                  : M.ledgerUnread.body(formatUnix(s.check.at) ?? M.notMeasured)
              }
            />
          )}
          <Usage s={s} />
          {admin && <Settings projectId={projectId} s={s} targetKnown={targetKnown} />}
        </>
      )}
    </Card>
  );
}

type Kept = Pick<
  LineOriginalStatus,
  | 'usedBytes'
  | 'photos'
  | 'oldestAt'
  | 'recentWanted'
  | 'recentNotKept'
  | 'recentRemovedForSpace'
  | 'missingPhotos'
>;

export function Usage({ s }: { s: LineOriginalStatus }) {
  const used = s.usedBytes + s.passes.usedBytes;
  const share = s.limitBytes > 0 ? Math.min(1, used / s.limitBytes) : null;
  const total = M.usageOf(diskSize(used), diskSize(s.limitBytes));
  return (
    <>
      <p className="small">
        {M.total} · {total}
      </p>
      {share !== null && <ProgressBar value={share} label={M.total} valueText={diskRate(share)} />}
      <section className="stack-sm" aria-label={M.reviewTitle}>
        <h4>{M.reviewTitle}</h4>
        <dl className="facts-list small">
          <KeptFacts kept={s} />
          <dt>{M.waiting}</dt>
          <dd>
            {s.waitingPhotos == null || s.waitingBytes == null
              ? M.notMeasured
              : M.waitingCount(s.waitingPhotos, diskSize(s.waitingBytes))}
          </dd>
          <UndecidedFacts s={s} />
          <CheckFacts check={s.check} />
        </dl>
      </section>
      <section className="stack-sm" aria-label={M.passTitle}>
        <h4>{M.passTitle}</h4>
        <p className="small muted">{M.passNote}</p>
        {fullSettings(s.settings).passes ? (
          <dl className="facts-list small">
            <KeptFacts kept={s.passes} limit={s.passes.limitBytes} />
          </dl>
        ) : (
          <>
            <p className="small">{M.passOff}</p>
            {s.passes.photos > 0 && (
              <p className="small">
                {M.passLeft(diskSize(s.passes.usedBytes), s.passes.photos)}{' '}
                {s.check && !s.check.ledgerRead ? M.passLeftHeld : M.passLeftSoon}
              </p>
            )}
            {(s.passes.recentNotKept.length > 0 || (s.passes.missingPhotos ?? 0) > 0) && (
              <dl className="facts-list small">
                <RecentFacts kept={s.passes} />
              </dl>
            )}
          </>
        )}
      </section>
    </>
  );
}

/** 사람이 확정하지 않은 채 기간이나 공간 때문에 지워지는 사진. 지우기 전에 볼 수 있도록 미리 센다. */
function UndecidedFacts({ s }: { s: LineOriginalStatus }) {
  const soon = s.undecidedSoon;
  return (
    <>
      <dt>{M.undecided}</dt>
      <dd>
        {!soon
          ? M.notMeasured
          : soon.rejected + soon.unscored === 0
            ? M.undecidedNone(soon.days)
            : M.undecidedSoon(soon.days, soon.rejected, soon.unscored)}
        {(s.undecidedRemoved ?? []).map((row) => (
          <p key={row.kind + row.cause}>{M.undecidedRemoved(row.kind, row.cause, row.count)}</p>
        ))}
      </dd>
    </>
  );
}

/** 마지막 정리가 폴더, 색인, 판정 기록을 대조한 결과. 판정 기록을 읽지 못한 경우는 카드 위의 경고로 알린다. */
function CheckFacts({ check }: { check: LineOriginalStatus['check'] }) {
  return (
    <>
      <dt>{M.check}</dt>
      <dd>
        {!check
          ? M.checkNever
          : check.ledgerRead
            ? M.checkDone(formatUnix(check.at) ?? M.notMeasured)
            : M.notMeasured}
        {check && check.heldPhotos > 0 && <p>{M.held(check.heldPhotos)}</p>}
        {check && check.unknownPhotos > 0 && (
          <p>{M.unknown(check.unknownPhotos, diskSize(check.unknownBytes))}</p>
        )}
      </dd>
    </>
  );
}

function KeptFacts({ kept, limit }: { kept: Kept; limit?: number }) {
  return (
    <>
      <dt>{M.used}</dt>
      <dd>
        {limit === undefined
          ? M.usage(diskSize(kept.usedBytes), kept.photos)
          : M.usage(M.usageOf(diskSize(kept.usedBytes), diskSize(limit)), kept.photos)}
      </dd>
      <dt>{M.oldest}</dt>
      <dd>{(kept.oldestAt != null && formatUnix(kept.oldestAt)) || M.none}</dd>
      <RecentFacts kept={kept} />
    </>
  );
}

function RecentFacts({ kept }: { kept: Kept }) {
  const missed = kept.recentNotKept.reduce((sum, row) => sum + row.count, 0);
  return (
    <>
      {(kept.missingPhotos ?? 0) > 0 && (
        <>
          <dt>{M.missing}</dt>
          <dd>{M.missingCount(kept.missingPhotos ?? 0)}</dd>
        </>
      )}
      <dt>{M.recent}</dt>
      <dd>
        {kept.recentWanted === 0
          ? M.recentNone
          : missed === 0
            ? M.recentAll(kept.recentWanted)
            : M.recentMissed(missed, kept.recentWanted)}
        {kept.recentNotKept.map((row) => (
          <p key={row.reason}>{M.reason(row.message, row.count)}</p>
        ))}
        {kept.recentRemovedForSpace > 0 && <p>{M.recentRemoved(kept.recentRemovedForSpace)}</p>}
      </dd>
    </>
  );
}

const sizeText = (gigabytes: number | null) => (gigabytes === null ? '' : String(gigabytes));

function Settings({
  projectId,
  s,
  targetKnown,
}: {
  projectId: string;
  s: LineOriginalStatus;
  targetKnown: boolean;
}) {
  const save = useSaveLineOriginals(projectId);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [confirming, setConfirming] = useState(false);
  const now = fullSettings(s.settings);
  const stored: Fields = {
    days: String(now.days),
    limit: sizeText(now.gigabytes),
    passes: now.passes,
    passDays: String(now.passDays),
    passLimit: sizeText(now.passGigabytes),
  };
  const current = draft ?? { ...stored, seen: s.settings };
  const read = readDraft(current);
  const { next } = read;
  const stale =
    (draft !== null && JSON.stringify(fullSettings(draft.seen)) !== JSON.stringify(now)) ||
    (save.error instanceof ApiError && save.error.code === 'retention_changed');
  const edited =
    draft !== null &&
    (Object.keys(stored) as (keyof Fields)[]).some((key) => current[key] !== stored[key]);
  const valid = read.daysValid && read.limitValid && read.passDaysValid && read.passLimitValid;
  const busy = save.isPending || !targetKnown;
  const ready = edited && valid && !stale && !busy;
  const edit = (change: Partial<Fields>) => {
    save.reset();
    setDraft({ ...current, ...change });
  };
  const submit = () =>
    save.mutate({ next, expected: current.seen }, { onSuccess: () => setDraft(null) });
  const field = (
    name: 'days' | 'limit' | 'passDays' | 'passLimit',
    label: string,
    ok: boolean,
    off = false,
  ) => (
    <label className="row">
      <span className="small">{label}</span>
      <input
        className="input num"
        inputMode="numeric"
        value={current[name]}
        disabled={busy || off}
        aria-invalid={!ok}
        aria-describedby="line-photos-limit"
        onChange={(e) => edit({ [name]: e.target.value })}
      />
    </label>
  );
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ready) return;
        if (keepsLess(next, s)) setConfirming(true);
        else submit();
      }}
    >
      <div className="row">
        {field('days', M.days, read.daysValid)}
        {field('limit', M.limit, read.limitValid)}
      </div>
      <label className="radio-line">
        <input
          type="checkbox"
          checked={current.passes}
          disabled={busy}
          onChange={(e) => edit({ passes: e.target.checked })}
        />{' '}
        {M.passes}
      </label>
      <div className="row">
        {field('passDays', M.passDays, read.passDaysValid, !current.passes)}
        {field('passLimit', M.passLimit, read.passLimitValid, !current.passes)}
      </div>
      <p className="small muted" id="line-photos-limit">
        {M.limitDefault} {M.passDefault} {M.rule}
      </p>
      {!(read.daysValid && read.passDaysValid) && <p role="alert">{M.invalidDays}</p>}
      {!(read.limitValid && read.passLimitValid) && <p role="alert">{M.invalidLimit}</p>}
      {stale && (
        <div className="row warn" role="alert">
          <span>{M.stale}</span>
          <Button
            size="sm"
            onClick={() => {
              save.reset();
              setDraft(null);
            }}
          >
            {M.reload}
          </Button>
        </div>
      )}
      <div className="row">
        <Button type="submit" size="sm" variant="primary" disabled={!ready}>
          {M.save}
        </Button>
        {!stale && (
          <p className="small muted" role="status">
            {save.isPending ? M.saving : edited ? M.edited : save.isSuccess ? M.saved : ''}
          </p>
        )}
      </div>
      {save.error && !stale && <FormError>{save.error.message}</FormError>}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={M.confirmTitle}
        body={M.shorter}
        keepLabel={M.keep}
        confirmLabel={M.confirm}
        onConfirm={submit}
      />
    </form>
  );
}
