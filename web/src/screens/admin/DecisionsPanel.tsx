import { usePersonName } from '../TeamSession';
import { useState } from 'react';
import {
  ApiError,
  useDecisions,
  useExportDecisions,
  type Decision,
  type DecisionExportFormat,
  type DecisionQuery,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { LoadingBlock } from '../../components/StateMessage';
import { useToast } from '../../components/Toast';
import { saveBlob } from '../../domain/download';
import { formatStamp, parseDay } from '../../domain/format';
import { line as L } from '../../messages.line';
import { inspection as I, verdictWord } from '../../messages';
import { ProjectPicker, useProjectPick } from './ProjectPicker';

const PAGE = 50;
const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

/**
 * "yyyy-mm-dd"(브라우저 시간대)를 UTC ISO로. 서버는 시작 이상·끝 미만이므로 종료일은 다음 날 0시로 보낸다.
 * 비어 있거나 읽을 수 없으면 undefined.
 */
const dayToUtc = (text: string, end: boolean): string | undefined => {
  const d = parseDay(text);
  if (!d) return undefined;
  if (end) d.setDate(d.getDate() + 1);
  return d.toISOString();
};

export function DecisionsPanel() {
  const { projects, loaded, projectId, setProjectId } = useProjectPick();
  return (
    <div className="stack">
      <p className="lead">{L.decisions.lead}</p>
      {loaded && projects.length === 0 && <p className="muted">{L.decisions.noProjects}</p>}
      {projects.length > 0 && (
        <ProjectPicker
          label={L.decisions.projectPick}
          projects={projects}
          value={projectId}
          onChange={setProjectId}
        />
      )}
      {projectId && <Records key={`r${projectId}`} projectId={projectId} />}
    </div>
  );
}

function Records({ projectId }: { projectId: string }) {
  const toast = useToast();
  const [startIn, setStartIn] = useState('');
  const [endIn, setEndIn] = useState('');
  const [range, setRange] = useState<{ start?: string; end?: string }>({});
  /** 쪽마다 시작 위치(이전 쪽의 nextCursor). 첫 쪽은 빈 값 */
  const [cursors, setCursors] = useState<string[]>(['']);
  const query: DecisionQuery = {
    ...range,
    ...(cursors.at(-1) ? { after: cursors.at(-1) as string } : {}),
    limit: PAGE,
  };
  const page = useDecisions(projectId, query);
  const exporter = useExportDecisions(projectId);
  const [more, setMore] = useState<{ format: DecisionExportFormat; after: string } | null>(null);

  const invalid =
    (startIn.trim() !== '' && !parseDay(startIn)) || (endIn.trim() !== '' && !parseDay(endIn));
  const apply = () => {
    if (invalid) return;
    const start = dayToUtc(startIn, false);
    const end = dayToUtc(endIn, true);
    setRange({ ...(start ? { start } : {}), ...(end ? { end } : {}) });
    setCursors(['']);
    setMore(null);
  };
  const reversed = Boolean(range.start && range.end && range.start >= range.end);
  const doExport = (format: DecisionExportFormat, after?: string) =>
    exporter.mutate(
      { query: { ...range, ...(after ? { after } : {}), limit: 1000 }, format },
      {
        onSuccess: ({ blob, filename, nextCursor }) => {
          saveBlob(blob, filename);
          toast(L.decisions.exported(filename));
          setMore(nextCursor ? { format, after: nextCursor } : null);
        },
      },
    );
  const error = page.error ?? exporter.error;

  return (
    <>
      <Card pad className="stack">
        <h2 className="h3">{L.decisions.range}</h2>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            apply();
          }}
        >
          <label className="row">
            <span className="small">{L.decisions.start}</span>
            <input
              type="text"
              inputMode="numeric"
              className="input day-input"
              placeholder={L.decisions.dayPlaceholder}
              aria-invalid={startIn.trim() !== '' && !parseDay(startIn)}
              value={startIn}
              onChange={(e) => setStartIn(e.target.value)}
            />
          </label>
          <label className="row">
            <span className="small">{L.decisions.end}</span>
            <input
              type="text"
              inputMode="numeric"
              className="input day-input"
              placeholder={L.decisions.dayPlaceholder}
              aria-invalid={endIn.trim() !== '' && !parseDay(endIn)}
              value={endIn}
              onChange={(e) => setEndIn(e.target.value)}
            />
          </label>
          <Button type="submit" size="sm">
            {L.decisions.query}
          </Button>
        </form>
        <p className="small muted">{L.decisions.rangeNote(zone())}</p>
        {invalid && (
          <p role="alert" className="form-error">
            {L.decisions.dayInvalid}
          </p>
        )}
        {reversed && (
          <p role="alert" className="form-error">
            {L.decisions.rangeReversed}
          </p>
        )}
        {!range.start && !range.end && <p className="small muted">{L.decisions.all}</p>}
      </Card>

      <Card pad className="stack">
        {page.isPending && <LoadingBlock text={L.decisions.loading} />}
        {page.isError && (
          <p role="alert">{error instanceof ApiError ? error.message : L.decisions.failed}</p>
        )}
        {page.data && page.data.items.length === 0 && <p className="muted">{L.decisions.empty}</p>}
        {page.data && page.data.items.length > 0 && (
          <div className="table-scroll">
            <table className="data-table decision-table">
              <caption className="sr">{L.decisions.title}</caption>
              <thead>
                <tr>
                  <th scope="col">{L.decisions.time}</th>
                  <th scope="col">{L.decisions.name}</th>
                  <th scope="col">{L.decisions.source}</th>
                  <th scope="col">{L.decisions.verdict}</th>
                  <th scope="col">{L.decisions.reasons}</th>
                  <th scope="col">{L.decisions.photo}</th>
                  <th scope="col">{L.decisions.history}</th>
                </tr>
              </thead>
              <tbody>
                {page.data.items.map((d) => (
                  <DecisionRow key={d.decisionId} d={d} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="row between">
          <span className="small muted" aria-live="polite">
            {L.decisions.page(cursors.length)} · {L.decisions.shown(page.data?.items.length ?? 0)}
          </span>
          <div className="row">
            <Button
              size="sm"
              disabled={cursors.length === 1 || page.isFetching}
              onClick={() => setCursors((c) => c.slice(0, -1))}
            >
              {L.decisions.prev}
            </Button>
            <Button
              size="sm"
              disabled={!page.data?.nextCursor || page.isFetching}
              onClick={() => {
                const next = page.data?.nextCursor;
                if (next) setCursors((c) => [...c, next]);
              }}
            >
              {L.decisions.next}
            </Button>
          </div>
        </div>
      </Card>

      <Card pad className="stack">
        <h2 className="h3">{L.decisions.exportTitle}</h2>
        <p className="small muted">{L.decisions.exportLead}</p>
        <div className="row">
          <Button size="sm" disabled={exporter.isPending} onClick={() => doExport('csv')}>
            {L.decisions.csv}
          </Button>
          <Button size="sm" disabled={exporter.isPending} onClick={() => doExport('jsonl')}>
            {L.decisions.jsonl}
          </Button>
        </div>
        <p className="small muted">
          {L.decisions.csvNote} {L.decisions.jsonlNote}
        </p>
        {more && (
          <div role="status" className="stack">
            <p>{L.decisions.exportMore}</p>
            <div>
              <Button
                size="sm"
                disabled={exporter.isPending}
                onClick={() => doExport(more.format, more.after)}
              >
                {L.decisions.exportContinue}
              </Button>
            </div>
          </div>
        )}
        {exporter.isError && (
          <p role="alert">
            {exporter.error instanceof ApiError ? exporter.error.message : L.decisions.exportFailed}
          </p>
        )}
      </Card>
    </>
  );
}

function DecisionRow({ d }: { d: Decision }) {
  const person = usePersonName();
  const editors = [
    ...new Set(
      d.overrideHistory
        .map((event) => event.actor)
        .filter((actor): actor is string => typeof actor === 'string'),
    ),
  ];
  return (
    <tr>
      <td className="mono">{formatStamp(d.time) ?? d.time}</td>
      <td>{d.name}</td>
      <td>{L.decisions.sourceWord[d.source] ?? d.source}</td>
      <td>{verdictLabel(d.verdict)}</td>
      <td className="small">
        {(d.reasonDetails?.length
          ? d.reasonDetails.map((r) => r.message || reasonText(r.code))
          : d.reasons.map(reasonText)
        ).join(' ')}
      </td>
      <td className="mono small">{d.photoHash ? d.photoHash.slice(0, 10) : L.decisions.noHash}</td>
      <td className="small">
        {d.overrideHistory.length ? L.decisions.editedTimes(d.overrideHistory.length) : ''}
        {editors.length > 0 && <div>{editors.map(person).join(', ')}</div>}
      </td>
    </tr>
  );
}

/** 검사 화면과 같은 문장으로 이유 코드를 옮긴다. 모르는 코드는 서버 값을 그대로 둔다. */
function reasonText(code: string): string {
  return I.reasons[code] ?? verdictLabel(code);
}

/** 서버가 한국어 판정(합격·불합격·재검)을 그대로 준다. OK/NG/REVIEW로 와도 같은 말로 바꾼다. */
function verdictLabel(v: string): string {
  return v === 'OK' || v === 'NG' || v === 'REVIEW' ? verdictWord[v] : v;
}
