import { PassNote } from '../../components/ReleaseNote';
import { useId, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, useApi, type Project } from '../../api';
import {
  useConfirmRestore,
  useCreateSheet,
  useEvaluationSheet,
  useEvaluationSheets,
  useSetReviewCapacity,
  useSetUnnumberedParts,
  useSheetPreview,
  type EvaluationSheetList,
  type Restore,
  type ReviewCapacity,
  type SheetFigures,
  type SheetPeriod,
  type UnnumberedParts,
} from '../../api/evaluationSheets';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { operatingModel as OM } from '../../messages.operation';
import { PageHead } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { capacityInput } from '../../domain/reviewCapacity';
import { formatDateTime, formatStampSeconds, parseDay } from '../../domain/format';
import { evaluation as M } from '../../messages.evaluation';
import { usePageTitle } from '../../usePageTitle';
import { helpPath } from '../help/manual';
import { ReportButton } from '../result/ReportButton';
import { usePersonName } from '../TeamSession';
import { operatePath } from './paths';
import { ConclusionPill, SheetConclusion, SheetDetails } from './SheetFigures';
import './evaluation.css';

const errorText = (error: unknown) => (error instanceof ApiError ? error.message : M.failed);
const HOME = 'model/evaluation';
type Notice = { text: string; failed?: boolean };

/**
 * 운영 → 모델 → 품목 평가표. 지금 기록으로 본 결론과 사유를 먼저 보이고, 담당자가 평가표로 남긴다.
 * 결론은 서버가 정한다(backend/api/v2/evaluation_sheets.py). 화면은 다시 계산하지 않는다.
 */
export function EvaluationSheets({ project, sheetId }: { project: Project; sheetId?: string }) {
  usePageTitle(M.title, project.name);
  const available = Boolean(useApi().evaluationSheets);
  return (
    <section className="screen sheet-screen">
      <PageHead
        back={
          sheetId
            ? { to: operatePath(project.id, HOME), label: M.back }
            : { to: operatePath(project.id, 'model'), label: OM.title }
        }
        above={project.name}
        title={M.title}
        lead={!sheetId && M.lead}
      />
      {!sheetId && <PassNote />}
      {!available ? (
        <p className="muted">{M.noServer}</p>
      ) : sheetId ? (
        <Stored project={project} sheetId={sheetId} />
      ) : (
        <Current project={project} />
      )}
    </section>
  );
}

function Stored({ project, sheetId }: { project: Project; sheetId: string }) {
  const query = useEvaluationSheet(project.id, sheetId);
  const person = usePersonName(true);
  if (query.isLoading) return <LoadingBlock text={M.loading} />;
  // 다시 읽기를 거절당했으면 앞서 받은 결론을 남겨 두지 않는다 (프로젝트를 볼 권한이 없어진 경우).
  if (query.isError || !query.data)
    return <ErrorBlock message={errorText(query.error)} onRetry={() => void query.refetch()} />;
  const sheet = query.data;
  return (
    <div className="stack sheet-body">
      <div>
        <p>
          <strong>{sheet.number}</strong>{' '}
          <span className="muted">
            {M.made(formatDateTime(sheet.createdAt) ?? sheet.createdAt, person(sheet.createdBy))}
          </span>
        </p>
        <p className="small muted">{M.frozen}</p>
      </div>
      <SheetConclusion
        projectId={project.id}
        sheet={sheet}
        stored
        outdated={sheet.outdated ?? null}
      />
      <ReportButton projectId={project.id} target={{ kind: 'evaluation', sheetId: sheet.id }} />
      <SheetDetails anomaly={project.task === 'anomaly'} sheet={sheet} person={person} />
    </div>
  );
}

function Current({ project }: { project: Project }) {
  const list = useEvaluationSheets(project.id);
  const [period, setPeriod] = useState<SheetPeriod | null>(null);
  const person = usePersonName(true);
  // 저장한 값으로 입력이 다시 그려진 뒤에도 결과 문장을 남긴다.
  const [limitNotice, setLimitNotice] = useState<Notice | null>(null);
  const why = list.data?.unavailable;
  const preview = useSheetPreview(project.id, period, Boolean(list.data && !why));
  if (list.isLoading) return <LoadingBlock text={M.loading} />;
  if (list.isError || !list.data)
    return <ErrorBlock message={errorText(list.error)} onRetry={() => void list.refetch()} />;
  const { canManage, capacity, unnumberedParts, restore } = list.data;
  // 고른 기간이 맞지 않는 것은 읽기 실패가 아니다. 기간을 고르는 자리에서 알린다.
  const refused =
    preview.error instanceof ApiError &&
    ['invalid_range', 'before_fixed'].includes(preview.error.code)
      ? preview.error.message
      : null;
  return (
    <div className="stack sheet-body">
      {why ? (
        <div className="stack" role="status">
          <p>{M.unavailable[why]}</p>
          <Link to={operatePath(project.id, 'model')}>{M.modelLink}</Link>
        </div>
      ) : (
        <>
          {/* 기간을 바꾸거나 다시 세는 동안 이전 결론을 남겨 두지 않는다. */}
          {refused ? null : preview.isError ? (
            <ErrorBlock message={errorText(preview.error)} onRetry={() => void preview.refetch()} />
          ) : !preview.data ? (
            <LoadingBlock text={preview.read === null ? M.loading : M.reading(preview.read)} />
          ) : (
            <SheetConclusion projectId={project.id} sheet={preview.data} />
          )}
          <Make
            project={project}
            sheet={preview.data}
            period={period}
            onPeriod={setPeriod}
            refused={refused}
            canManage={canManage}
          />
          {restore && <Restored project={project} restore={restore} canManage={canManage} />}
          <Limit
            key={JSON.stringify(capacity)}
            project={project}
            capacity={capacity}
            canManage={canManage}
            notice={limitNotice}
            onNotice={setLimitNotice}
          />
          <Unnumbered project={project} setting={unnumberedParts} canManage={canManage} />
          {!preview.isError && preview.data && (
            <SheetDetails
              anomaly={project.task === 'anomaly'}
              sheet={preview.data}
              person={person}
            />
          )}
        </>
      )}
      <Made project={project} list={list.data} />
      <p className="small">
        <Link to={helpPath('evaluation-sheet')} target="_blank" rel="noopener">
          {M.guide}
        </Link>
      </p>
    </div>
  );
}

function Make({
  project,
  sheet,
  period,
  onPeriod,
  refused,
  canManage,
}: {
  project: Project;
  /** 지금 화면에 보이는 결론의 근거. 다시 세는 동안에는 없다. */
  sheet: SheetFigures | undefined;
  period: SheetPeriod | null;
  onPeriod: (period: SheetPeriod | null) => void;
  /** 서버가 고른 기간을 받지 않은 이유 */
  refused: string | null;
  canManage: boolean;
}) {
  const id = useId();
  const navigate = useNavigate();
  const create = useCreateSheet(project.id);
  const [days, setDays] = useState<SheetPeriod>(period ?? { firstDay: '', lastDay: '' });
  const [problem, setProblem] = useState<string | null>(null);
  const change = (next: SheetPeriod | null) => {
    create.reset();
    setProblem(null);
    onPeriod(next);
  };
  const choose = (event: FormEvent) => {
    event.preventDefault();
    if (!days.firstDay || !days.lastDay) return setProblem(M.bothDays);
    if (!parseDay(days.firstDay) || !parseDay(days.lastDay)) return setProblem(M.invalidDay);
    if (days.firstDay > days.lastDay) return setProblem(M.dayOrder);
    change({ ...days });
  };
  const make = () => {
    if (!sheet?.inputs) return;
    // 결론을 계산한 조건을 그대로 돌려보낸다. 그사이 하나라도 바뀌었으면 서버가 거절한다.
    create.mutate(
      { ...(period ?? {}), expected: sheet.inputs },
      {
        onSuccess: (made) => void navigate(operatePath(project.id, `${HOME}/${made.id}`)),
      },
    );
  };
  return (
    <Card pad className="stack" role="region" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} className="h3">
        {M.makeTitle}
      </h2>
      <p className="small">{M.makeLead}</p>
      <form className="row sheet-form" noValidate onSubmit={choose}>
        {(['firstDay', 'lastDay'] as const).map((key) => (
          <label key={key} className="field-inline small">
            {M[key]}
            <input
              type="text"
              placeholder="yyyy-mm-dd"
              size={12}
              className="input"
              value={days[key]}
              aria-invalid={Boolean(problem ?? refused)}
              onChange={(e) => {
                setProblem(null);
                setDays({ ...days, [key]: e.target.value.trim() });
              }}
            />
          </label>
        ))}
        <Button type="submit" size="sm">
          {M.usePeriod}
        </Button>
        {period && (
          <Button
            size="sm"
            onClick={() => {
              setDays({ firstDay: '', lastDay: '' });
              change(null);
            }}
          >
            {M.useAll}
          </Button>
        )}
      </form>
      {(problem ?? refused) && <FormError>{problem ?? refused}</FormError>}
      {canManage ? (
        <>
          <p className="small muted">{M.createNote}</p>
          <div className="row">
            <Button
              variant="primary"
              disabled={!sheet || !!problem || create.isPending}
              onClick={make}
            >
              {create.isPending ? M.creating : M.create}
            </Button>
          </div>
          {create.isError && <FormError>{errorText(create.error)}</FormError>}
        </>
      ) : (
        <p className="small muted">{M.readOnly}</p>
      )}
    </Card>
  );
}

function Limit({
  project,
  capacity,
  canManage,
  notice,
  onNotice,
}: {
  project: Project;
  capacity: ReviewCapacity;
  canManage: boolean;
  notice: Notice | null;
  onNotice: (notice: Notice | null) => void;
}) {
  const id = useId();
  const save = useSetReviewCapacity(project.id);
  const [hours, setHours] = useState(capacity.shiftHours?.toString() ?? '');
  const [reviews, setReviews] = useState(capacity.reviewsPerShift?.toString() ?? '');
  const [invalid, setInvalid] = useState(false);
  const now =
    capacity.shiftHours && capacity.reviewsPerShift
      ? M.limitNow(capacity.shiftHours, capacity.reviewsPerShift)
      : M.limitUnset;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const value = capacityInput(hours, reviews);
    setInvalid(!value);
    onNotice(null);
    if (!value) return;
    // 저장한 값을 다시 읽으면 이 입력이 새로 그려진다. 그 뒤에도 결과가 남도록 화면 쪽에 알린다.
    save
      .mutateAsync({ ...value, expected: capacity })
      .then((saved) => onNotice({ text: saved.shiftHours ? M.limitSaved : M.limitCleared }))
      .catch((error: unknown) => onNotice({ text: errorText(error), failed: true }));
  };
  return (
    <Card pad className="stack" role="region" aria-labelledby="sheet-limit">
      <div className="row">
        <h2 id="sheet-limit" className="h3" tabIndex={-1}>
          {M.limitTitle}
        </h2>
        <span className="muted" data-testid="sheet-limit-now">
          {now}
        </span>
      </div>
      <p className="small">{M.limitLead}</p>
      {canManage && (
        <form className="row sheet-form" noValidate onSubmit={submit}>
          <label className="field-inline small">
            {M.shiftHours}
            <input
              className="input sheet-number"
              inputMode="numeric"
              autoComplete="off"
              value={hours}
              aria-invalid={invalid}
              aria-describedby={invalid ? `${id}-error` : undefined}
              onChange={(e) => setHours(e.target.value)}
            />
          </label>
          <label className="field-inline small">
            {M.reviewsPerShift}
            <input
              className="input sheet-number"
              inputMode="numeric"
              autoComplete="off"
              value={reviews}
              aria-invalid={invalid}
              aria-describedby={invalid ? `${id}-error` : undefined}
              onChange={(e) => setReviews(e.target.value)}
            />
          </label>
          <Button type="submit" size="sm" disabled={save.isPending}>
            {save.isPending ? M.limitSaving : M.limitSave}
          </Button>
        </form>
      )}
      {invalid && (
        <p id={`${id}-error`} role="alert" className="form-error">
          {M.limitInvalid}
        </p>
      )}
      <Outcome notice={notice} />
    </Card>
  );
}

/** 저장한 결과 한 줄. 거절은 오류로, 저장은 상태로 읽힌다. */
function Outcome({ notice }: { notice: Notice | null }) {
  if (!notice) return null;
  if (notice.failed) return <FormError>{notice.text}</FormError>;
  return (
    <p className="small" role="status">
      {notice.text}
    </p>
  );
}

/** 백업에서 복원한 상태의 확인. 복원한 설치에서만 보인다. */
function Restored({
  project,
  restore,
  canManage,
}: {
  project: Project;
  restore: Restore;
  canManage: boolean;
}) {
  const person = usePersonName(true);
  const save = useConfirmRestore(project.id);
  const [agreed, setAgreed] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const stamp = (iso: string | null | undefined) => (iso ? (formatStampSeconds(iso) ?? iso) : null);
  const { confirmedAt, confirmedBy } = restore;
  const submit = () => {
    setNotice(null);
    save
      .mutateAsync({ restoreId: restore.id })
      .then(() => setNotice({ text: M.restoreSaved }))
      .catch((error: unknown) => setNotice({ text: errorText(error), failed: true }))
      .finally(() => setAgreed(false));
  };
  return (
    <Card pad className="stack" role="region" aria-labelledby="sheet-restore">
      <div className="row">
        <h2 id="sheet-restore" className="h3" tabIndex={-1}>
          {M.restoreTitle}
        </h2>
        <span className="muted" data-testid="sheet-restore-now">
          {confirmedAt
            ? M.restoreDone(person(confirmedBy ?? ''), stamp(confirmedAt) ?? '')
            : M.restoreOpen}
        </span>
      </div>
      <p className="small">{M.restoreNow(stamp(restore.backupAt), stamp(restore.restoredAt))}</p>
      {!confirmedAt && <p className="small">{M.restoreLead}</p>}
      {!confirmedAt && canManage && (
        <div className="stack sheet-loose">
          <label className="check small">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            {M.restoreAgree}
          </label>
          <div className="row">
            <Button size="sm" disabled={!agreed || save.isPending} onClick={submit}>
              {save.isPending ? M.restoreSaving : M.restoreSave}
            </Button>
          </div>
        </div>
      )}
      <Outcome notice={notice} />
    </Card>
  );
}

/** 번호 없이 찍은 사진이 부품 하나에 한 장인지. 평가표마다 묻지 않고 프로젝트에 한 번 정한다. */
function Unnumbered({
  project,
  setting,
  canManage,
}: {
  project: Project;
  setting: UnnumberedParts;
  canManage: boolean;
}) {
  const id = useId();
  const person = usePersonName(true);
  const save = useSetUnnumberedParts(project.id);
  const [agreed, setAgreed] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const { onePhotoPerPart: stands, by, at } = setting;
  const said = (stands ? M.looseStated : M.looseWithdrawn)(
    person(by ?? ''),
    (at && formatStampSeconds(at)) ?? '',
  );
  const submit = (onePhotoPerPart: boolean) => {
    setNotice(null);
    save
      .mutateAsync({ onePhotoPerPart, expectedAt: at ?? null })
      .then((saved) => setNotice({ text: saved.onePhotoPerPart ? M.looseSaved : M.looseCleared }))
      .catch((error: unknown) => setNotice({ text: errorText(error), failed: true }))
      .finally(() => setAgreed(false));
  };
  return (
    <Card pad className="stack" role="region" aria-labelledby={`${id}-title`}>
      <div className="row">
        <h2 id={`${id}-title`} className="h3">
          {M.looseTitle}
        </h2>
        <span className="muted" data-testid="sheet-loose-now">
          {at && !setting.beforeRestore ? said : M.looseUnset}
        </span>
      </div>
      {setting.beforeRestore && <p className="small">{M.looseBeforeRestore}</p>}
      <p className="small">{M.looseLead}</p>
      {canManage &&
        (stands ? (
          <div className="row">
            <Button size="sm" disabled={save.isPending} onClick={() => submit(false)}>
              {save.isPending ? M.looseSaving : M.looseWithdraw}
            </Button>
          </div>
        ) : (
          <div className="stack sheet-loose">
            <label className="check small">
              <input
                type="checkbox"
                checked={agreed}
                aria-describedby={`${id}-note`}
                onChange={(e) => setAgreed(e.target.checked)}
              />
              {M.looseAgree}
            </label>
            <p id={`${id}-note`} className="small muted">
              {M.looseNote}
            </p>
            <div className="row">
              <Button size="sm" disabled={!agreed || save.isPending} onClick={() => submit(true)}>
                {save.isPending ? M.looseSaving : M.looseSave}
              </Button>
            </div>
          </div>
        ))}
      <Outcome notice={notice} />
    </Card>
  );
}

function Made({ project, list }: { project: Project; list: EvaluationSheetList }) {
  const person = usePersonName(true);
  return (
    <section className="stack" aria-labelledby="sheet-list">
      <h2 id="sheet-list" className="h3">
        {M.listTitle}
      </h2>
      {!list.items.length ? (
        <p className="muted">{M.listEmpty}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table min-wide">
            <caption className="small muted">{M.listCaption}</caption>
            <thead>
              <tr>
                <th scope="col">{M.colNumber}</th>
                <th scope="col">{M.colConclusion}</th>
                <th scope="col" className="num">
                  {M.colMissed}
                </th>
                <th scope="col">{M.colModel}</th>
                <th scope="col">{M.colAt}</th>
                <th scope="col">{M.colBy}</th>
              </tr>
            </thead>
            <tbody>
              {list.items.map((item) => (
                <tr key={item.id}>
                  <th scope="row">
                    <Link to={operatePath(project.id, `${HOME}/${item.id}`)}>{item.number}</Link>
                  </th>
                  <td>
                    <ConclusionPill conclusion={item.conclusion} outdated={item.outdated ?? null} />
                  </td>
                  <td className="num">{M.missedOf(item.missedParts, item.defectiveParts)}</td>
                  <td>{item.modelName}</td>
                  <td>{formatDateTime(item.createdAt)}</td>
                  <td>{person(item.createdBy)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
