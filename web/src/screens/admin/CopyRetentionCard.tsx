import { useState } from 'react';
import { ApiError } from '../../api';
import { useCopyRetention, useSetCopyRetention } from '../../api/setupHooks';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { LoadingBlock } from '../../components/StateMessage';
import { formatEventTime } from '../../domain/format';
import { care as C, copies as M } from '../../messages.serverCare';
import { ReadFailure } from '../StorageReadNotice';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';
import { CareForm, wholeNumber } from './CareForm';
import { useSettingsAnchor } from './useSettingsAnchor';

/** 저장 공간 화면의 출력 사본 보관 기한. 서비스 환경 값과 화면에서 저장한 값의 우선순위를 함께 보인다. */
export function CopyRetentionCard({ team }: { team: boolean }) {
  const setting = useCopyRetention();
  const save = useSetCopyRetention();
  const [text, setText] = useState<string | null>(null);
  useSettingsAnchor('copy-retention-title', !setting.isPending, 'start');
  const s = setting.data;
  const shown = text ?? (s?.days == null ? '' : String(s.days));
  const days = wholeNumber(shown, 0, 36500);
  const deletes = days !== null && days > 0 && (!s?.days || days < s.days);
  const changed = days !== null && (days !== s?.days || s.source === 'environment');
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
          message={setting.error instanceof ApiError ? setting.error.message : M.loadFailed}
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
          <p className="small muted">{M.precedence(s.environmentDays)}</p>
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
              disabled={!changed}
              error={save.error}
              extra={
                s.source === 'saved'
                  ? {
                      label: M.clear,
                      disabled: s.environmentDays == null,
                      onSubmit: (password) =>
                        save.mutate({ password, days: null }, { onSuccess: () => setText(null) }),
                    }
                  : undefined
              }
              onSubmit={(password) =>
                save.mutate({ password, days }, { onSuccess: () => setText(null) })
              }
            >
              <div className="field">
                <label htmlFor="copy-retention-days">{M.label}</label>
                <input
                  id="copy-retention-days"
                  className="input care-number"
                  inputMode="numeric"
                  autoComplete="off"
                  value={shown}
                  aria-invalid={days === null}
                  aria-describedby="copy-retention-hint"
                  onChange={(event) => {
                    save.reset();
                    setText(event.target.value);
                  }}
                />
                <span className="hint" id="copy-retention-hint">
                  {M.labelHint} {M.marked}
                </span>
              </div>
              {days === null && <FormError>{M.invalid}</FormError>}
              {deletes && <p className="prelabel-note warn">{M.shorter}</p>}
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
