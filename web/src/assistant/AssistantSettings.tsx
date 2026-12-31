import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useQuery } from '../api/cacheWrite';
import { Button } from '../components/Button';
import { PageHeading } from '../components/PageHeading';
import { LoadingBlock } from '../components/StateMessage';
import { ReadFailure, ActionMessage } from '../screens/StorageReadNotice';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { admin as A } from '../messages.admin';
import {
  ProviderFields,
  providerProblem,
  toolsLine,
  keyDestination,
  keyProblem,
} from './ProviderFields';
import { useAccount } from '../screens/TeamSession';
import { testConnection, unconfirmedSettings, type TestResult } from './connectionTest';
import { actionProblem, type ActionProblem, spaceWarning } from '../api/storageWarning';
import { ApiError } from '../api/types';
import { useAssistantApi } from './context';
import { AssistantUsagePanel } from './AssistantUsagePanel';
import type { AssistantSettings, SettingsInput } from './types';
import { usePageTitle } from '../usePageTitle';
import { LIMITS, validLimits } from './settingsState';

function Field({
  label,
  help,
  children,
}: {
  label: string;
  help?: ReactNode;
  children: (id: string, describedBy: string | undefined) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="as-field">
      <label htmlFor={id}>{label}</label>
      {children(id, help ? `${id}-help` : undefined)}
      {help && (
        <p className="small muted" id={`${id}-help`}>
          {help}
        </p>
      )}
    </div>
  );
}

type VisibleResult = Extract<TestResult, { kind: 'ok' | 'no-key' | 'fail' }>;

type Confirmation = 'local' | 'openai' | Extract<TestResult, { kind: 'ok' }>;
function confirmed(data: AssistantSettings, receipt: Confirmation) {
  if (receipt === 'local') return !data.local_key_set;
  if (receipt === 'openai') return data.stored_key_status === 'missing';
  return (
    data.configured &&
    receipt.provider === data.provider &&
    (receipt.provider === 'local'
      ? data.local_model === receipt.model && data.local_tools === receipt.toolCalling
      : data.model === receipt.model)
  );
}

function savedFields(data: AssistantSettings): SettingsInput {
  return {
    revision: data.revision,
    model: data.model,
    allow_filenames: data.allow_filenames,
    steps: data.steps,
    tokens: data.tokens,
    seconds: data.seconds,
    provider: data.provider,
    local_url: data.local_url,
    local_model: data.local_model,
    local_ca: data.local_ca,
  };
}

/** 관리자 설정: 회사 키(쓰기 전용), 모델, 한도, 사용량, 연결 시험. */
export function AssistantSettingsScreen() {
  usePageTitle(M.settings.title, A.title);
  const api = useAssistantApi();
  const user = useAccount();
  const admin = user ? !!user.administrator : (api.demoAdministrator ?? false);
  const qc = useQueryClient();
  const settings = useQuery({
    queryKey: ['assistant', 'settings', user?.id],
    queryFn: () => api.getSettings(),
    enabled: admin,
  });
  const [form, setForm] = useState<SettingsInput | null>(null);
  const [key, setKey] = useState('');
  const [localKey, setLocalKey] = useState('');
  const [approvedAddress, setApprovedAddress] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: ActionProblem } | null>(null);
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<VisibleResult | null>(null);

  const [conflict, setConflict] = useState<string | null>(null);
  const [reloading, setReloading] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [removal, setRemoval] = useState<{ ok: boolean; text: ActionProblem } | null>(null);
  const reloadButton = useRef<HTMLButtonElement>(null);
  const busy = saving || testing || removing || reloading;
  const data = settings.data;
  // 처음 연 창에 남아 있던 캐시와 새로 읽은 값을 섞지 않는다.
  useEffect(() => {
    if (data && !form && !settings.isFetching && !settings.isError) setForm(savedFields(data));
  }, [data, form, settings.isFetching, settings.isError]);
  const outdated = form && data && form.revision !== data.revision;
  const warning = conflict ?? (!busy && outdated ? L.settingsChanged : null);
  const disabled = busy || !!warning;
  useEffect(() => {
    if (!warning || busy || settings.isFetching) return;
    reloadButton.current?.focus({ preventScroll: true });
    reloadButton.current?.scrollIntoView({ block: 'center' });
  }, [warning, busy, settings.isFetching]);

  if (!admin)
    return (
      <section className="screen as-screen">
        <PageHeading>{M.settings.title}</PageHeading>
        <p className="lead">{M.settings.forbidden}</p>
        <div>
          <Link className="btn" to="/">
            {M.settings.back}
          </Link>
        </div>
      </section>
    );

  const update = (patch: Partial<SettingsInput>) => {
    if ('provider' in patch || 'local_url' in patch) setApprovedAddress(null);
    setForm((f) => (f ? { ...f, ...patch } : f));
    setDirty(true);
    setMessage(null);
    setRemoval(null);
  };

  const moveTo = form && data ? keyDestination(form, data, localKey) : null;
  const reuseKey = moveTo !== null && approvedAddress === moveTo;
  const keyError = form?.provider === 'local' ? keyProblem(localKey, true) : keyProblem(key, false);
  const problem =
    (form ? providerProblem(form) : null) ??
    keyError ??
    (moveTo && !reuseKey ? L.keyMoveRequired : null);
  const valid = form !== null && problem === null && validLimits(form);

  const resetForm = (current: AssistantSettings) => {
    setForm(savedFields(current));
    setKey('');
    setLocalKey('');
    setApprovedAddress(null);
    setDirty(false);
    setRemoval(null);
    setMessage(null);
    setResult(null);
    setConflict(null);
  };

  const reload = async () => {
    if (busy) return;
    setReloading(true);
    const latest = await settings.refetch();
    if (latest.isSuccess) {
      resetForm(latest.data);
      await qc.invalidateQueries({ queryKey: ['assistant', 'status'] });
    }
    setReloading(false);
  };

  // 저장 직후에 다른 관리자가 다시 변경했으면 이전 작업의 성공 안내를 붙이지 않는다.
  const verify = async (revision: string | void, receipt?: Confirmation) => {
    const latest = await settings.refetch();
    await qc.invalidateQueries({ queryKey: ['assistant', 'status'] });
    if (!latest.isSuccess || latest.data.revision !== revision) {
      setConflict(latest.isSuccess ? L.settingsChanged : L.settingsUnconfirmed);
      return false;
    }
    if (receipt && !confirmed(latest.data, receipt)) {
      setConflict(L.settingsUnconfirmed);
      return false;
    }
    if (typeof receipt === 'string') setForm((f) => f && { ...f, revision: latest.data.revision });
    else resetForm(latest.data);
    return true;
  };

  const interrupted = (error: unknown) => {
    if (error instanceof ApiError && error.code === 'http-412') setConflict(L.settingsChanged);
    else if (unconfirmedSettings(error)) setConflict(L.settingsUnconfirmed);
    else return false;
    return true;
  };

  const removeKey = async () => {
    if (disabled || !form) return;
    setRemoving(true);
    setMessage(null);
    setResult(null);
    setRemoval(null);
    try {
      const receipt = await api.removeLocalKey(form.revision);
      if (await verify(receipt, 'local')) setRemoval({ ok: true, text: L.keyRemoved });
    } catch (error) {
      if (!interrupted(error))
        setRemoval({ ok: false, text: actionProblem(error, L.keyRemoveFailed) });
    } finally {
      setRemoving(false);
    }
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!form || !data || !valid || !dirty || disabled) return;
    setSaving(true);
    try {
      const local = form.provider === 'local';
      const receipt = await api.saveSettings({
        ...form,
        model: local ? data.model : form.model,
        local_url: local ? form.local_url?.trim() || null : data.local_url,
        local_model: local ? form.local_model?.trim() || null : data.local_model,
        local_ca: (local ? form.local_ca : data.local_ca)?.trim() || null,
        ...(reuseKey ? { reuse_local_key: true } : {}),
        ...(key && !local ? { key } : {}),
        ...(localKey && local ? { local_key: localKey } : {}),
      });
      if (await verify(receipt)) {
        const keySaved = local ? !!localKey : !!key;
        setMessage({ ok: true, text: keySaved ? M.settings.keySaved : M.settings.saved });
      }
    } catch (e) {
      if (interrupted(e)) return;
      const known = e instanceof ApiError ? L.errors[e.code] : undefined;
      setMessage({ ok: false, text: actionProblem(e, known ?? M.settings.saveFailed) });
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    if (!form || disabled || dirty) return;
    setTesting(true);
    setResult(null);
    try {
      const outcome = await testConnection(api, form.revision, form);
      if (outcome.kind === 'outdated') setConflict(L.settingsChanged);
      else if (outcome.kind === 'changed') setConflict(L.testChanged);
      else if (outcome.kind === 'unconfirmed') setConflict(L.settingsUnconfirmed);
      else if (outcome.kind !== 'ok' || (await verify(outcome.revision, outcome)))
        setResult(outcome);
    } finally {
      setTesting(false);
    }
  };

  return (
    <section className="stack admin-page as-screen">
      <div>
        <p className="eyebrow">{A.title}</p>
        <PageHeading>{M.settings.title}</PageHeading>
      </div>
      <p className="lead">{L.lead}</p>

      {settings.isPending && <LoadingBlock text={L.loading} />}
      {settings.isError && !warning && (
        <ReadFailure
          standalone
          error={settings.error}
          message={M.settings.loadFailed}
          onRetry={() => void settings.refetch()}
        />
      )}

      {warning && (
        <div className="warn" role="alert">
          <b>{warning}</b>
          {settings.isError && (
            <p>
              <ActionMessage admin problem={actionProblem(settings.error, M.settings.loadFailed)} />
            </p>
          )}
          {dirty && <p>{L.settingsDiscard}</p>}
          <div className="acts">
            <Button
              ref={reloadButton}
              disabled={busy || settings.isFetching}
              onClick={() => void reload()}
            >
              {L.settingsReload}
            </Button>
          </div>
        </div>
      )}
      {data && !settings.isError && !warning && (
        <div className="as-status card pad">
          <h2>{M.settings.status}</h2>
          <p className={`as-msg ${data?.configured ? 'ok' : 'bad'}`} role="status">
            {data.provider === 'local'
              ? data.configured && data.local_model
                ? L.statusLocal(data.local_model)
                : data.local_url && data.local_model
                  ? L.statusLocalInvalid
                  : L.statusLocalMissing
              : data.configured
                ? M.settings.configuredModel(data.model)
                : M.settings.notConfigured}
          </p>
          {data?.provider === 'local' && data.configured && (
            <p className={`small as-tools ${data.local_tools === false ? 'as-warn' : ''}`}>
              {toolsLine(data.local_tools)}
            </p>
          )}
          <p className="small muted">
            {data?.provider === 'local' ? L.panelLocalNote : M.settings.perUser}
          </p>
        </div>
      )}
      {form && data && !settings.isError && (
        <form className="as-form card pad" onSubmit={save}>
          <ProviderFields
            disabled={disabled}
            unconfirmed={!!warning}
            data={data}
            form={form}
            onChange={update}
            localKey={localKey}
            moveTo={moveTo}
            reuseKey={reuseKey}
            onReuseKey={(accepted) => {
              setApprovedAddress(accepted ? moveTo : null);
              setMessage(null);
            }}
            onLocalKey={(v) => {
              setApprovedAddress(null);
              setLocalKey(v);
              setDirty(true);
              setMessage(null);
              setRemoval(null);
            }}
            removal={warning ? null : removal}
            onRemoveKey={() => void removeKey()}
          />
          {form.provider === 'openai' && (
            <>
              <fieldset disabled={disabled}>
                <legend>{M.settings.keyTitle}</legend>
                <Field
                  label={M.settings.keyLabel}
                  help={
                    <>
                      {M.settings.keyHelp} {M.settings.keyEnvNote}
                      {keyError && (
                        <span role="alert" className="as-block as-msg bad">
                          {keyError}
                        </span>
                      )}
                    </>
                  }
                >
                  {(id, described) => (
                    <input
                      id={id}
                      type="password"
                      autoComplete="new-password"
                      spellCheck={false}
                      value={key}
                      aria-invalid={!!keyError}
                      placeholder={M.settings.keyPlaceholder}
                      aria-describedby={described}
                      onChange={(e) => {
                        setKey(e.target.value);
                        setDirty(true);
                        setMessage(null);
                      }}
                    />
                  )}
                </Field>
              </fieldset>

              <fieldset disabled={disabled}>
                <legend>{M.settings.modelTitle}</legend>
                <Field label={M.settings.modelLabel} help={M.settings.modelHelp}>
                  {(id, described) => (
                    <select
                      className="select"
                      id={id}
                      value={form.model}
                      aria-describedby={described}
                      onChange={(e) => update({ model: e.target.value })}
                    >
                      {data.models.map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  )}
                </Field>
              </fieldset>
            </>
          )}

          <fieldset disabled={disabled}>
            <legend>{M.settings.budgetTitle}</legend>
            <p className="small muted">{M.settings.budgetHelp}</p>
            {(
              [
                ['steps', M.settings.steps],
                ['tokens', M.settings.tokens],
                ['seconds', M.settings.seconds],
              ] as const
            ).map(([name, label]) => (
              <Field
                key={name}
                label={label}
                help={M.settings.range(LIMITS[name][0], LIMITS[name][1])}
              >
                {(id, described) => (
                  <input
                    id={id}
                    type="number"
                    inputMode="numeric"
                    min={LIMITS[name][0]}
                    max={LIMITS[name][1]}
                    value={Number.isNaN(form[name]) ? '' : form[name]}
                    aria-describedby={described}
                    aria-invalid={
                      !Number.isInteger(form[name]) ||
                      form[name] < LIMITS[name][0] ||
                      form[name] > LIMITS[name][1]
                    }
                    onChange={(e) => update({ [name]: e.target.valueAsNumber })}
                  />
                )}
              </Field>
            ))}
          </fieldset>

          <fieldset disabled={disabled}>
            <legend>{L.privacyTitle}</legend>
            <label className="as-check">
              <input
                type="checkbox"
                checked={form.allow_filenames}
                onChange={(e) => update({ allow_filenames: e.target.checked })}
              />
              <span>
                {M.settings.filenames}
                <span className="small muted as-block">{M.settings.filenamesHelp}</span>
              </span>
            </label>
          </fieldset>

          <div className="as-acts">
            <Button type="submit" variant="primary" disabled={!dirty || !valid || disabled}>
              {saving ? M.settings.saving : M.settings.save}
            </Button>
            {dirty && !warning && problem && <p className="small muted">{problem}</p>}
            {message && !warning && (
              <p
                role={message.ok ? 'status' : 'alert'}
                className={`as-msg ${message.ok ? 'ok' : 'bad'}`}
              >
                <ActionMessage problem={message.text} admin />
              </p>
            )}
          </div>
        </form>
      )}

      {data && !settings.isError && (
        <div className="as-test card pad">
          <h2>{M.settings.testTitle}</h2>
          <p className="small muted">
            {data?.provider === 'local' ? L.testLeadLocal : M.settings.testLead}
          </p>
          <div className="as-acts">
            <Button disabled={disabled || dirty || !form} onClick={() => void runTest()}>
              {testing ? M.settings.testing : M.settings.testButton}
            </Button>
            {data.provider === 'local' && <span className="small muted">{L.testDuration}</span>}
            {dirty && !warning && <span className="small muted">{M.settings.testDirty}</span>}
          </div>
          <div role="status" aria-live="polite" className="as-result">
            {result && !dirty && !disabled && <TestMessage result={result} />}
          </div>
        </div>
      )}

      <AssistantUsagePanel />
    </section>
  );
}

function ModelList({ result }: { result: Extract<TestResult, { kind: 'ok' }> }) {
  const { models, modelsTotal, model } = result;
  if (!models) return <p className="small as-warn">{L.modelsUnavailable}</p>;
  if (!models.length) return <p className="small as-warn">{L.modelsEmpty}</p>;
  const found = models.includes(model);
  return (
    <>
      {models.length > 5 || models.join(', ').length > 110 ? (
        <details className="as-count-note">
          <summary>{L.modelSummary(models.length, modelsTotal, found)}</summary>
          <div className="as-model-list" role="region" aria-label={L.modelNames} tabIndex={0}>
            <ul>
              {models.map((item) => (
                <li key={item}>{item === model ? <strong>{item}</strong> : item}</li>
              ))}
            </ul>
          </div>
        </details>
      ) : (
        <p className="small muted">{L.testModels(models)}</p>
      )}
      {!found && <p className="small as-warn">{L.testModelMissing(model)}</p>}
    </>
  );
}

function TestMessage({ result }: { result: VisibleResult }) {
  if (result.kind === 'ok' && result.provider === 'local')
    return (
      <>
        <p className="as-msg ok">{L.testOk(result.model, result.answer)}</p>
        <p className="small muted">{L.testTokens(result.tokens, result.tokensEstimated)}</p>
        <p className={`small ${result.toolCalling === false ? 'as-warn' : ''}`}>
          {toolsLine(result.toolCalling)}
        </p>
        <ModelList result={result} />
      </>
    );
  const text =
    result.kind === 'ok' ? (
      M.settings.testOk(result.model, result.answer, result.tokens)
    ) : result.kind === 'no-key' ? (
      M.settings.testNoKey
    ) : result.code === 'disk_nearly_full' ? (
      <ActionMessage admin problem={{ storage: spaceWarning() }} />
    ) : (
      ((result.code && L.errors[result.code]) ?? M.settings.testFail)
    );
  const ok = result.kind === 'ok';
  return <p className={`as-msg ${ok ? 'ok' : 'bad'}`}>{text}</p>;
}
