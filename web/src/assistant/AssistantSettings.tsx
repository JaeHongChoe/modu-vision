import { useEffect, useId, useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '../components/Button';
import { PageHeading } from '../components/PageHeading';
import { assistant as M } from '../messages';
import { useAccount, usePersonName } from '../screens/TeamSession';
import { testConnection, type TestResult } from './connectionTest';
import { useAssistantApi } from './context';
import { usageTable } from './usage';
import { useProjects } from '../api';
import { session, type User } from '../api/session';
import type { SettingsInput } from './types';
import { usePageTitle } from '../usePageTitle';

const LIMITS = {
  steps: [1, 100],
  tokens: [1, 500000],
  seconds: [1, 14400],
} as const;

function Field({
  label,
  help,
  children,
}: {
  label: string;
  help?: string | undefined;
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

/** 관리자 설정: 회사 키(쓰기 전용), 모델, 한도, 사용량, 연결 시험. */
export function AssistantSettingsScreen() {
  const person = usePersonName();
  usePageTitle(M.settings.title);
  const api = useAssistantApi();
  const user = useAccount();
  const admin = user ? !!user.administrator : (api.demoAdministrator ?? false);
  const qc = useQueryClient();
  const settings = useQuery({
    queryKey: ['assistant', 'settings'],
    queryFn: () => api.getSettings(),
    enabled: admin,
  });
  const usage = useQuery({
    queryKey: ['assistant', 'usage'],
    queryFn: () => api.usage(),
    enabled: admin,
  });
  const projects = useProjects();
  // 팀 서버에서는 사용자 ID를 이름으로 바꾼다. 로그인 없는 개발 연결에는 사용자 목록이 없다.
  const users = useQuery({
    queryKey: ['session', 'users'],
    queryFn: async () => (await session<{ users: User[] }>('users')).users,
    enabled: admin && user !== undefined && user !== null,
    retry: false,
  });
  const [form, setForm] = useState<SettingsInput | null>(null);
  const [key, setKey] = useState('');
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<TestResult | null>(null);

  const data = settings.data;
  useEffect(() => {
    if (data && !form)
      setForm({
        model: data.model,
        allow_filenames: data.allow_filenames,
        steps: data.steps,
        tokens: data.tokens,
        seconds: data.seconds,
      });
  }, [data, form]);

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
    setForm((f) => (f ? { ...f, ...patch } : f));
    setDirty(true);
    setMessage(null);
  };

  const valid =
    form !== null &&
    (['steps', 'tokens', 'seconds'] as const).every((k) => {
      const [min, max] = LIMITS[k];
      const v = form[k];
      return Number.isInteger(v) && v >= min && v <= max;
    });

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!form || !valid) return;
    setSaving(true);
    try {
      await api.saveSettings({ ...form, ...(key ? { key } : {}) });
      setMessage({ ok: true, text: key ? M.settings.keySaved : M.settings.saved });
      setKey('');
      setDirty(false);
      await qc.invalidateQueries({ queryKey: ['assistant', 'settings'] });
      // 머리글의 도우미 단추는 연결 상태를 따른다.
      await qc.invalidateQueries({ queryKey: ['assistant', 'status'] });
    } catch {
      setMessage({ ok: false, text: M.settings.saveFailed });
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    setTesting(true);
    setResult(null);
    setResult(await testConnection(api));
    setTesting(false);
  };

  const table = usage.data
    ? usageTable(usage.data, {
        user: (id) =>
          person(
            users.data?.find((u) => u.id === id)?.username ??
              (user?.id === id ? user.username : id),
          ),
        project: (id) =>
          id === null
            ? M.settings.usageNoProject
            : (projects.data?.find((p) => p.id === id)?.name ?? M.settings.usageDeletedProject),
      })
    : null;

  return (
    <section className="screen as-screen">
      <div>
        <PageHeading>{M.settings.title}</PageHeading>
        <p className="lead">{M.settings.lead}</p>
      </div>

      {settings.isError && (
        <p role="alert" className="as-msg bad">
          {M.settings.loadFailed}
        </p>
      )}

      <div className="as-status card pad">
        <h2>{M.settings.status}</h2>
        <p className={`as-msg ${data?.configured ? 'ok' : 'bad'}`} role="status">
          {data === undefined
            ? M.loadingRun
            : data.configured
              ? M.settings.configuredModel(data.model)
              : M.settings.notConfigured}
        </p>
        <p className="small muted">{M.settings.perUser}</p>
      </div>

      {form && data && (
        <form className="as-form card pad" onSubmit={save}>
          <fieldset>
            <legend>{M.settings.keyTitle}</legend>
            <Field
              label={M.settings.keyLabel}
              help={`${M.settings.keyHelp} ${M.settings.keyEnvNote}`}
            >
              {(id, described) => (
                <input
                  id={id}
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  value={key}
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

          <fieldset>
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

          <fieldset>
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

          <fieldset>
            <legend>{M.settings.privacyTitle}</legend>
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
            <Button type="submit" variant="primary" disabled={!dirty || !valid || saving}>
              {saving ? M.settings.saving : M.settings.save}
            </Button>
            {message && (
              <p
                role={message.ok ? 'status' : 'alert'}
                className={`as-msg ${message.ok ? 'ok' : 'bad'}`}
              >
                {message.text}
              </p>
            )}
          </div>
        </form>
      )}

      <div className="as-test card pad">
        <h2>{M.settings.testTitle}</h2>
        <p className="small muted">{M.settings.testLead}</p>
        <div className="as-acts">
          <Button disabled={testing || dirty || !data} onClick={() => void runTest()}>
            {testing ? M.settings.testing : M.settings.testButton}
          </Button>
          {dirty && <span className="small muted">{M.settings.testDirty}</span>}
        </div>
        <div role="status" aria-live="polite" className="as-result">
          {result && <TestMessage result={result} />}
        </div>
      </div>

      <div className="as-usage card pad">
        <h2>{M.settings.usageTitle}</h2>
        <p className="small muted">{M.settings.usageLead}</p>
        {usage.isLoading && <p className="small">{M.settings.usageLoading}</p>}
        {usage.isError && <p className="as-msg bad">{M.settings.usageFailed}</p>}
        {table && table.runs === 0 && <p className="small">{M.settings.usageEmpty}</p>}
        {table && table.runs > 0 && (
          <>
            <p>
              <strong>{M.settings.usageTotal(table.runs, table.tokens)}</strong>
            </p>
            <div className="as-usage-tables">
              <UsageList
                title={M.settings.usageByUser}
                column={M.settings.usageColUser}
                rows={table.users}
              />
              <UsageList
                title={M.settings.usageByProject}
                column={M.settings.usageColProject}
                rows={table.projects}
              />
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function UsageList({
  title,
  column,
  rows,
}: {
  title: string;
  column: string;
  rows: { key: string; name: string; runs: number; tokens: number }[];
}) {
  return (
    <table className="data-table">
      <caption>{title}</caption>
      <thead>
        <tr>
          <th scope="col">{column}</th>
          <th scope="col" className="num">
            {M.settings.usageColRuns}
          </th>
          <th scope="col" className="num">
            {M.settings.usageColTokens}
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key || '-'}>
            <th scope="row">{r.name}</th>
            <td className="num">{r.runs.toLocaleString('ko-KR')}</td>
            <td className="num">{r.tokens.toLocaleString('ko-KR')}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function TestMessage({ result }: { result: TestResult }) {
  const text =
    result.kind === 'ok'
      ? M.settings.testOk(result.model, result.answer, result.tokens)
      : result.kind === 'no-key'
        ? M.settings.testNoKey
        : M.settings.testFail;
  const ok = result.kind === 'ok';
  return <p className={`as-msg ${ok ? 'ok' : 'bad'}`}>{text}</p>;
}
