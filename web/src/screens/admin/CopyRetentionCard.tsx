import { useContext, useState } from 'react';
import { ApiError } from '../../api';
import { useCopyRetention, useSetCopyRetention } from '../../api/setupHooks';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { FormError } from '../../components/FormError';
import { LoadingBlock } from '../../components/StateMessage';
import { formatEventTime } from '../../domain/format';
import { care as C, copies as M } from '../../messages.serverCare';
import { ReadFailure } from '../StorageReadNotice';
import { SharedReadCode } from '../sharedReadCode';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';
import { afterConflict, editSetting, type SettingDraft } from './settingDraft';
import { CareForm, wholeNumber } from './CareForm';
import { useSettingsAnchor } from './useSettingsAnchor';

/** 저장 공간 화면의 출력 사본 보관 기한. 서비스 환경 값과 화면에서 저장한 값의 우선순위를 함께 보인다. */
export function CopyRetentionCard({ team }: { team: boolean }) {
  const setting = useCopyRetention();
  const shared = useContext(SharedReadCode);
  const [draft, setDraft] = useState<SettingDraft>(null);
  const save = useSetCopyRetention((current) => setDraft((d) => afterConflict(d, current)));
  const [include, setInclude] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  useSettingsAnchor('copy-retention-title', !setting.isPending, 'start');
  const s = setting.data;
  const shown = draft?.text ?? (s?.days == null ? '' : String(s.days));
  const days = wholeNumber(shown, 0, 36500);
  // 기간을 그대로 두면 이미 적용 중인 사본은 그대로 적용한다. 바꾸면 있는 사본 모두에 대해 다시 묻는다.
  const known = s?.appliesAfter != null || s?.includedCopies != null;
  const earlier = days === s?.days && known ? s?.uncoveredCopies : s?.existingCopies;
  const asks = Boolean(days) && earlier !== 0;
  const includes = asks && include && earlier != null;
  const changed =
    days !== null &&
    (days !== s?.days || s.source === 'environment' || (days > 0 && !known) || includes);
  const edit = () => {
    save.reset();
    setInclude(false);
    setConfirmed(false);
  };
  const saved = {
    onSuccess: () => {
      setDraft(null);
      setInclude(false);
      setConfirmed(false);
    },
    // 그사이 사본 수가 달라졌으면 새로 센 수를 다시 확인하게 한다.
    onError: () => setConfirmed(false),
  };
  return (
    <section
      aria-labelledby="copy-retention-title"
      className="stack"
      {...cardHelpProps('copyRetention')}
    >
      <div className="row between">
        <h2 id="copy-retention-title" className="h3" tabIndex={-1}>
          {M.title}
        </h2>
        <CardHelpLink card="copyRetention" />
      </div>
      {setting.isPending && <LoadingBlock text={M.loading} />}
      {setting.isError && (
        <ReadFailure
          block
          standalone
          error={setting.error}
          message={
            setting.error instanceof ApiError && !shared?.(setting.error)
              ? setting.error.message
              : M.loadFailed
          }
          onRetry={() => void setting.refetch()}
        />
      )}
      {s && (
        <Card pad className="stack">
          <p className="small muted">{M.lead}</p>
          {s.days != null && (
            <p>
              <strong>{M.current(s.days)}</strong>{' '}
              <span className="small muted">
                {s.source === 'saved'
                  ? M.saved(C.by(s.savedBy, formatEventTime(s.savedAt)))
                  : M.environment}
              </span>
            </p>
          )}
          {Boolean(s.days) && (
            <p className={known ? 'small' : 'prelabel-note warn'}>
              {s.includedCopies != null
                ? M.coversAll(s.includedCopies)
                : s.appliesAfter
                  ? M.covers(formatEventTime(s.appliesAfter) ?? s.appliesAfter)
                  : M.coversUnknown}{' '}
              {known && Boolean(s.uncoveredCopies) && M.left(s.uncoveredCopies!)}
            </p>
          )}
          {s.countError && <p className="prelabel-note warn">{s.countError}</p>}
          <p className="small muted">{M.precedence(s.environmentDays)}</p>
          <Fold summary={M.installer}>
            <p className="small">{M.installerNote}</p>
          </Fold>
          {s.error && s.days == null && (
            <p role="alert" className="prelabel-note warn">
              {M.broken} {s.error}
            </p>
          )}
          {team && (
            <CareForm
              label={M.title}
              submit={M.submit}
              busy={save.isPending}
              disabled={!changed || (includes && !confirmed)}
              error={save.error}
              extra={
                s.source === 'saved'
                  ? {
                      label: M.clear,
                      disabled: s.environmentDays == null,
                      onSubmit: (password) =>
                        save.mutate(
                          {
                            password,
                            days: null,
                            earlier: { includeEarlier: false },
                            seen: { value: s.days ?? null, source: s.source },
                          },
                          saved,
                        ),
                    }
                  : undefined
              }
              onSubmit={(password) =>
                save.mutate(
                  {
                    password,
                    days,
                    seen: draft?.seen ?? { value: s.days ?? null, source: s.source },
                    earlier: includes
                      ? { includeEarlier: true, earlierCopies: earlier, countedAt: s.countedAt }
                      : { includeEarlier: false },
                  },
                  saved,
                )
              }
            >
              <div className="field">
                <label htmlFor="copy-retention-days">{M.label}</label>
                <input
                  id="copy-retention-days"
                  disabled={save.isPending}
                  className="input care-number"
                  inputMode="numeric"
                  autoComplete="off"
                  value={shown}
                  aria-invalid={days === null}
                  aria-describedby="copy-retention-hint"
                  onChange={(event) => {
                    edit();
                    setDraft(
                      editSetting(draft, event.target.value, {
                        value: s.days ?? null,
                        source: s.source,
                      }),
                    );
                  }}
                />
                <span className="hint" id="copy-retention-hint">
                  {M.labelHint} {M.marked}
                </span>
              </div>
              {days === null && <FormError>{M.invalid}</FormError>}
              {asks && (
                <fieldset>
                  <legend>{M.earlier}</legend>
                  <div className="stack-sm">
                    <p className="small muted">{M.earlierLead(earlier)}</p>
                    <label className="radio-line">
                      <input
                        type="radio"
                        name="copy-retention-earlier"
                        checked={!includes}
                        onChange={edit}
                      />
                      <span>{M.earlierKeep}</span>
                    </label>
                    <label className="radio-line">
                      <input
                        type="radio"
                        name="copy-retention-earlier"
                        checked={includes}
                        disabled={earlier == null}
                        onChange={() => {
                          edit();
                          setInclude(true);
                        }}
                      />
                      <span>{M.earlierInclude}</span>
                    </label>
                    {includes && (
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={confirmed}
                          onChange={(event) => setConfirmed(event.target.checked)}
                        />
                        <span>{M.earlierConfirm(earlier)}</span>
                      </label>
                    )}
                  </div>
                </fieldset>
              )}
              {s.source === 'saved' && Boolean(s.environmentDays) && (
                <p className="hint">{M.clearNote(s.environmentDays!)}</p>
              )}
              {save.isSuccess && (
                <p className="small form-ok" role="status">
                  {M.done}
                </p>
              )}
            </CareForm>
          )}
        </Card>
      )}
    </section>
  );
}
