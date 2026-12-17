import { useId, useState, type ReactNode } from 'react';
import { ActionMessage } from '../screens/StorageReadNotice';
import type { ActionProblem } from '../api/storageWarning';
import { Button } from '../components/Button';
import { ConfirmDialog } from '../components/Dialogs';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { AssistantSettings, Provider, SettingsInput } from './types';

/** 서버의 MODEL_PATTERN(backend/assistant/local_provider.py)과 같다 */
const MODEL = /^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$/;
const URL_ = /^https?:\/\/[^\s/?#@\\]+(\/[^\s?#\\]*)?$/i;

export type ProviderForm = Pick<
  SettingsInput,
  'provider' | 'local_url' | 'local_model' | 'local_ca'
>;

function addressProblem(url: string) {
  if (url.length > 600 || Array.from(url).length > 300) return L.urlTooLong;
  if (/\p{C}/u.test(url)) return L.urlHidden;
  if (!URL_.test(url)) return L.urlInvalid;
  const authority = url.slice(url.indexOf('//') + 2).split('/')[0]!;
  const separator = authority.lastIndexOf(':');
  if (separator > authority.lastIndexOf(']')) {
    const port = authority.slice(separator + 1);
    if (!/^[0-9]+$/.test(port) || Number(port) < 1 || Number(port) > 65535) return L.urlPort;
  }
  if (/\/\.\.?(\/|$)/.test(url)) return L.urlPath;
  try {
    new URL(url);
    return null;
  } catch {
    return L.urlInvalid;
  }
}

function certificateProblem(url: string, value: string | null) {
  const pem = (value ?? '').trim();
  if (!pem || !url) return null;
  if (!url.toLowerCase().startsWith('https://')) return L.caHttp;
  if (pem.includes('PRIVATE KEY-----')) return L.caPrivateKey;
  if (pem.length > 65536) return L.caTooLong;
  if (
    /[^ -~\r\n\t]/.test(pem) ||
    !pem.includes('-----BEGIN CERTIFICATE-----') ||
    !pem.includes('-----END CERTIFICATE-----')
  )
    return L.caInvalid;
  return null;
}

/** 사내 설치 모델을 고른 경우 저장 전에 화면이 막는 입력 오류. 서버가 다시 검사한다. */
export function providerProblem(form: ProviderForm): string | null {
  if (form.provider !== 'local') return null;
  const url = (form.local_url ?? '').trim();
  const model = (form.local_model ?? '').trim();
  if (!url || !model) return L.required;
  const addressError = addressProblem(url);
  if (addressError) return addressError;
  if (!MODEL.test(model)) return L.modelInvalid;
  return certificateProblem(url, form.local_ca);
}

export function keyProblem(value: string, local: boolean): string | null {
  if (value !== value.trim() || /[^ -~]/.test(value)) return L.keyFormat;
  if (local && value.length > 4096) return L.keyTooLong;
  return null;
}

/** 저장한 키를 새 주소에 보내기 전에 두 주소를 보여 준다. */
export function keyDestination(form: ProviderForm, saved: AssistantSettings, localKey: string) {
  const url = (form.local_url ?? '').trim();
  if (form.provider !== 'local' || !saved.local_key_set || localKey || addressProblem(url))
    return null;
  const address = url.replace(/\/+$/, '');
  return address === saved.local_url ? null : address;
}

function Row({
  label,
  help,
  error,
  children,
}: {
  label: string;
  help?: ReactNode;
  error?: string | null | undefined;
  children: (id: string, describedBy: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="as-field">
      <label htmlFor={id}>{label}</label>
      {children(id, `${id}-help`)}
      <div className="small muted" id={`${id}-help`}>
        {help}
        {error && (
          <p className="as-msg bad" role="alert">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}

interface Props {
  data: AssistantSettings;
  disabled: boolean;
  unconfirmed: boolean;
  form: ProviderForm;
  onChange: (patch: Partial<ProviderForm>) => void;
  localKey: string;
  moveTo: string | null;
  reuseKey: boolean;
  onReuseKey: (accepted: boolean) => void;
  onLocalKey: (key: string) => void;
  removal: { ok: boolean; text: ActionProblem } | null;
  onRemoveKey: () => void;
}

function RemoveLocalKey({ disabled, onRemoveKey }: Pick<Props, 'disabled' | 'onRemoveKey'>) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" disabled={disabled} onClick={() => setOpen(true)}>
        {L.keyRemove}
      </Button>
      <ConfirmDialog
        open={open && !disabled}
        onOpenChange={setOpen}
        title={L.keyRemoveTitle}
        body={L.keyRemoveEffect}
        keepLabel={L.keyKeep}
        confirmLabel={L.keyRemoveConfirm}
        onConfirm={onRemoveKey}
      />
    </>
  );
}

/** 공급자 고르기와 사내 설치 모델의 주소·모델·키·인증서. 외부 공급자의 키와 모델은 설정 화면이 그대로 그린다. */
export function ProviderFields({
  data,
  form,
  disabled,
  unconfirmed,
  onChange,
  localKey,
  moveTo,
  reuseKey,
  onReuseKey,
  onLocalKey,
  removal,
  onRemoveKey,
}: Props) {
  const name = useId();
  const keyError = keyProblem(localKey, true);
  const url = (form.local_url ?? '').trim();
  const urlError = url ? addressProblem(url) : null;
  const model = (form.local_model ?? '').trim();
  const modelError = model && !MODEL.test(model) ? L.modelInvalid : null;
  const caError = certificateProblem(url, form.local_ca);
  const choices: { value: Provider; label: string; help: string }[] = [
    { value: 'openai', label: L.providerExternal, help: L.providerExternalHelp },
    { value: 'local', label: L.providerLocal, help: L.providerLocalHelp },
  ];
  return (
    <>
      <fieldset className="as-provider" disabled={disabled}>
        <legend>{L.providerTitle}</legend>
        <p className="small muted">{L.providerLead}</p>
        {choices.map((c) => (
          <label key={c.value} className="as-check as-choice">
            <input
              type="radio"
              name={name}
              value={c.value}
              checked={form.provider === c.value}
              onChange={() => onChange({ provider: c.value })}
            />
            <span>
              {c.label}
              <span className="small muted as-block">{c.help}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {form.provider === 'local' && (
        <fieldset className="as-local" disabled={disabled}>
          <legend>{L.localTitle}</legend>
          <Row
            label={L.urlLabel}
            help={
              <>
                {L.urlHelp(data.local_networks)}
                {url.toLowerCase().startsWith('http://') && (
                  <span className="as-block as-warn">{L.plainHttp}</span>
                )}
              </>
            }
            error={urlError}
          >
            {(id, described) => (
              <input
                id={id}
                type="url"
                inputMode="url"
                spellCheck={false}
                autoComplete="off"
                placeholder={L.urlPlaceholder}
                value={form.local_url ?? ''}
                aria-describedby={described}
                aria-invalid={!!urlError}
                onChange={(e) => onChange({ local_url: e.target.value })}
              />
            )}
          </Row>
          <Row label={L.modelLabel} help={L.modelHelp} error={modelError}>
            {(id, described) => (
              <input
                id={id}
                type="text"
                spellCheck={false}
                autoComplete="off"
                value={form.local_model ?? ''}
                aria-describedby={described}
                aria-invalid={!!modelError}
                onChange={(e) => onChange({ local_model: e.target.value })}
              />
            )}
          </Row>
          <Row
            label={L.keyLabel}
            error={keyError}
            help={
              <>
                {L.keyHelp}{' '}
                <span className="as-block">
                  {unconfirmed ? L.keyUnknown : data.local_key_set ? L.keySet : L.keyNotSet}
                </span>
                {removal && (
                  <span
                    className={`as-block as-msg ${removal.ok ? 'ok' : 'bad'}`}
                    role={removal.ok ? 'status' : 'alert'}
                  >
                    <ActionMessage problem={removal.text} admin />
                  </span>
                )}
              </>
            }
          >
            {(id, described) => (
              <div className="as-inline">
                <input
                  id={id}
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  value={localKey}
                  aria-invalid={!!keyError}
                  aria-describedby={described}
                  onChange={(e) => onLocalKey(e.target.value)}
                />
                {data.local_key_set && (
                  <RemoveLocalKey
                    key={data.revision}
                    disabled={disabled}
                    onRemoveKey={onRemoveKey}
                  />
                )}
              </div>
            )}
          </Row>
          {moveTo && !unconfirmed && (
            <div className="warn as-key-change" role="group" aria-label={L.changedAddress}>
              <b>{L.changedAddress}</b>
              <dl className="small">
                <dt>{L.previousAddress}</dt>
                <dd>
                  {data.local_url
                    ? addressProblem(data.local_url)
                      ? L.invalidPreviousAddress
                      : data.local_url
                    : L.noPreviousAddress}
                </dd>
                <dt>{L.newAddress}</dt>
                <dd>{moveTo}</dd>
              </dl>
              <p className="small">
                {data.local_url && !addressProblem(data.local_url)
                  ? L.keyMoveHelp
                  : L.keyMoveNoPrevious}
              </p>
              <label className="as-check">
                <input
                  type="checkbox"
                  checked={reuseKey}
                  onChange={(e) => onReuseKey(e.target.checked)}
                />
                <span>{L.keyMoveConfirm}</span>
              </label>
            </div>
          )}
          <Row label={L.caLabel} help={L.caHelp} error={caError}>
            {(id, described) => (
              <textarea
                id={id}
                className="as-pem"
                rows={4}
                spellCheck={false}
                placeholder={L.caPlaceholder}
                value={form.local_ca ?? ''}
                aria-describedby={described}
                aria-invalid={!!caError}
                onChange={(e) => onChange({ local_ca: e.target.value })}
              />
            )}
          </Row>
        </fieldset>
      )}
    </>
  );
}

/** 사내 설치 모델의 도구 호출 상태 한 줄 */
export function toolsLine(tools: boolean | null | undefined): string {
  return tools === true ? L.toolsYes : tools === false ? L.toolsNo : L.toolsUnknown;
}
