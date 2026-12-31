import { countWaiting } from '../../domain/waitingCount';
import { isOver, useKeptBounds } from '../../api/keptFigures';
import { PreparingRecords, notInTime, preparingRecords } from './recordPreparation';
import { todayQuery } from '../../api/todayQuery';
import { usePersonName } from '../TeamSession';
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useQueries, useWaitingQuery } from '../../api/cacheWrite';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  useApi,
  useCapabilities,
  type HomeState,
  type ProjectSummary,
  type ReviewEntry,
} from '../../api';
import type { Action, ModelStop } from '../../api/generated';
import { useSaveMutation } from '../../api/saveMutation';
import { expectedClaim, forgetVerdicts, type QueueItem } from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Segmented } from '../../components/Segmented';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { common, inspection } from '../../messages';
import { formatSecondOfDay, formatShortId, formatTimeOfDay } from '../../domain/format';
import { claim as C, queue as M, modelHold as S } from '../../messages.access';
import { operation as O } from '../../messages.operation';
import { home as H } from '../../messages.home';
import { passHold, type PassHolds } from '../../api/homeHooks';
import { keys } from '../../api/hooks';
import { evidence as E } from '../../messages.evidence';
import { queue as LQ, reasons as REASONS } from '../../messages.labelQuality';
import { imported as IM } from '../../messages.secondlabel';
import { operatePath } from '../operation/paths';
import { evidencePath, isHeld } from '../result/PassEvidence';
import { limitedHome as LH } from '../../messages.team';
import { askedQuestion, useArrival, useAskedQuestion } from './askedQuestion';

type Kind = QueueItem['kind'];
/** 먼저 할 일부터: 두 사람 확인 → 이름표 확인 요청 → 전문가 확인 → 재검 → 다시 확인 → 이름표 확인 → 제안 확인 */
const ORDER: Kind[] = [
  'second',
  'correction',
  'expert',
  'inspection',
  'line',
  'blocked',
  'photo',
  'proposal',
];
const SHOWN = 5;

interface Group {
  key: string;
  project: ProjectSummary;
  kind: Kind;
  /** 사진을 보관하지 않은 라인 기록의 묶음 */
  noPhoto: boolean;
  /** 사람들의 의견이 갈린 사진의 묶음 */
  disputed: boolean;
  items: QueueItem[];
  mine: QueueItem[];
}

const rowCount = (rows: QueueRows['rows']) => countWaiting(rows.map(({ item }) => item)).total;
const groupCount = (g: Group) => countWaiting(g.items).total;

/** 의견이 갈린 사진은 그 프로젝트의 다른 재검보다 먼저 둔다. */
const place = (g: Group) =>
  g.disputed ? ORDER.indexOf('inspection') - 0.5 : ORDER.indexOf(g.kind);

/** 프로젝트와 할 일 종류로 묶는다. 한 줄이 "어느 프로젝트에서 무엇을 몇 건"이다. */
export function groupRows(rows: { project: ProjectSummary; item: QueueItem }[]): Group[] {
  const map = new Map<string, Group>();
  for (const { project, item } of rows) {
    const noPhoto = item.kind === 'line' && item.photoAvailable === false;
    const disputed = item.disputed === true;
    const key =
      project.id +
      '/' +
      item.kind +
      (item.trial ? '/trial' : '') +
      (noPhoto ? '/no-photo' : '') +
      (disputed ? '/disputed' : '');
    const g = map.get(key) ?? {
      key,
      project,
      kind: item.kind,
      noPhoto,
      disputed,
      items: [],
      mine: [],
    };
    g.items.push(item);
    if (item.claimedBy) g.mine.push(item);
    map.set(key, g);
  }
  // 반려되어 다시 확인할 사진을 그 묶음의 앞에 둔다 (맡기는 묶음의 첫 항목부터)
  for (const g of map.values()) g.items.sort((a, b) => Number(!a.rejection) - Number(!b.rejection));
  return [...map.values()].sort(
    (a, b) =>
      Number(!!a.items[0]?.trial) - Number(!!b.items[0]?.trial) ||
      Number(!a.mine.length) - Number(!b.mine.length) ||
      place(a) - place(b) ||
      Number(a.noPhoto) - Number(b.noPhoto) ||
      groupCount(b) - groupCount(a),
  );
}

/** 목록과 단추는 맡은 사진을 먼저 여는 실제 순서를 함께 따른다. */
export function openingRun(items: readonly QueueItem[], first: QueueItem | undefined): string {
  if (!first?.run) return '';
  const { total, runCount: count } = countWaiting(items, first.run);
  return count && count < total ? H.review.openingRun(formatShortId(first.run), count) : '';
}

/** 맡은 항목이 열 화면과 그 화면이 처음 보일 사진 */
export function target(id: string, item: QueueItem) {
  if (item.kind === 'line') {
    const decision = /^line\/([\w-]{1,128})$/.exec(item.id)?.[1];
    if (!decision) return null;
    return {
      path: '/p/' + id + '/operate/inspect/line/' + decision,
      state: { review: true, photoId: decision, assignment: item },
    };
  }
  let photo = item.photoId;
  let run = item.run;
  if (item.kind === 'second') {
    const t = item.id.split('/')[2];
    if (item.source === 'inspection' && t) {
      const cut = t.lastIndexOf('-');
      run = t.slice(0, cut);
      photo = t.slice(cut + 1);
    } else photo = t;
  }
  if (!photo) return null;
  return {
    path: run ? '/p/' + id + '/operate/inspect/' + run : '/p/' + id + '/data',
    state: { review: true, photoId: photo, assignment: item },
  };
}

/** 이름표와 종류명은 판정 코드와 철자가 같아도 원문 그대로 보여 준다. */
export function firstDecision(item: Pick<QueueItem, 'decision' | 'source' | 'sorting'>): string {
  const value = item.decision;
  if (!value) return '';
  if (item.sorting) return inspection.sortedKind(value);
  if (item.source === 'photo' && value !== 'confirmed') return value;
  return Object.hasOwn(C.decisions, value) ? C.decisions[value]! : value;
}

/** 서버가 이유를 아는 사진은 검사 목록과 같은 말을 한다. 묶음의 이유가 섞였으면 첫 사진의 이유라고 밝힌다. */
export function blockedReason(first: QueueItem, count: number): string {
  if (!first.reasonText) return M.blockedWhy;
  return count === 1 || first.group?.sameReason ? first.reasonText : M.firstPhoto(first.reasonText);
}

export function detail(
  g: Group,
  first: QueueItem,
  person: ReturnType<typeof usePersonName>,
): string {
  const opening = (text: string) => (groupCount(g) > 1 ? M.firstPhoto(text) : text);
  if (g.kind === 'second' && first.firstReviewer) {
    // 이전 서버의 응답에 첫 이름표가 있어도 독립 표시를 내기 전에는 가린다.
    const decision = first.source === 'photo' ? M.independent : firstDecision(first);
    const by = first.imported ? IM.by : M.firstBy;
    return opening(by(person(first.firstReviewer)) + (decision ? ` · ${decision}` : ''));
  }
  if ((g.kind === 'expert' || g.kind === 'correction') && first.reason)
    return opening(M.because(first.reason));
  // 여는 사진이 어느 것인지 말한다. 까닭은 줄의 이름이 말한다.
  if (g.disputed) {
    const opens = M.opens(first.photoId ?? null, first.photoName ?? null);
    return first.nobodyElse ? `${opens} · ${first.reasonText}` : opens;
  }
  if (g.kind === 'blocked') return blockedReason(first, groupCount(g));
  if (g.noPhoto) return M.lineNoPhotoWhy;
  const r =
    g.items.find((i) => i.group?.firstRejection)?.group?.firstRejection ??
    g.items.find((i) => i.rejection)?.rejection;
  if (g.kind === 'photo' && r) {
    return LQ.rejected(
      countWaiting(g.items).rejected,
      person(r.by),
      r.reasons.map((code) => REASONS[code].name).join(', '),
    );
  }
  return '';
}

/** 재검에 해당하는 검사 사진. 이전 판정을 적용하지 못한 사진과 두 사람 확인을 포함한다. */
const isInspection = (item: QueueItem) =>
  item.kind === 'inspection' ||
  item.kind === 'line' ||
  item.kind === 'blocked' ||
  (item.kind === 'second' && item.source === 'inspection');

export interface QueueRows {
  total: number;
  loaded: number;
  retry: () => void;
  rows: { project: ProjectSummary; item: QueueItem }[];
  failed: boolean;
  missing: { project: ProjectSummary; noPhoto: boolean; checking: boolean }[];
  /** 지금 읽을 수 없어 목록에서 뺀 검사와 사진 */
  leftOut: { project: ProjectSummary; inspections: number; photos: number }[];
  modelStops?: { project: ProjectSummary; stop: ModelStop }[];
  preparingProjects?: ProjectSummary[];
  lateProjects?: ReadonlySet<string>;
  fileWarnings?: ProjectSummary[];
  /** 검사가 파일을 쓰고 있어 조금 전에 읽은 항목을 표시하는 프로젝트 */
  earlier?: { project: ProjectSummary; time: string }[];
  /** 조금 전에 읽은 항목의 기한이 지나 표시하지 않는 프로젝트 */
  overdue?: ProjectSummary[];
  preparing?: boolean;
  /** 기다리는 까닭이 기록 정리가 아니라 모자란 시간이다 */
  late?: boolean;
  pending: boolean;
}

/** 거절된 맡기·해제와 그 단추가 있던 구역 */
interface Failure {
  block: string;
  message: string;
}

/** 오늘의 확인 목록. 이어하기가 같은 프로젝트를 다시 그리지 않도록 오늘 화면에서 한 번 읽는다. */
export function useQueueRows(projects: ProjectSummary[]): QueueRows {
  const api = useApi().projectAccess;
  const targets = api ? projects.filter((p) => p.access?.actions.includes('review')) : [];
  const ids = targets.map((p) => p.id);
  const query = useWaitingQuery(todayQuery(api, ids));
  // 다른 화면에서 마친 확인을 다시 누르지 않도록 새 조회가 끝나야 목록을 엽니다.
  const preparing = preparingRecords(query.failureReason);
  const pending = ids.length > 0 && query.isPending;
  const data = !pending && !preparing && query.isSuccess ? query.data : undefined;
  const times = data ? ids.map((id) => data.readAt?.[id]) : [];
  useKeptBounds(times, query.dataUpdatedAt);
  const past = new Set(ids.filter((_, i) => isOver(times[i], query.dataUpdatedAt)));
  const overdue: ProjectSummary[] = [];
  const rows: QueueRows['rows'] = [];
  const missing: QueueRows['missing'] = [];
  const modelStops: NonNullable<QueueRows['modelStops']> = [];
  const preparingProjects: ProjectSummary[] = [];
  const lateProjects = new Set<string>();
  const fileWarnings: ProjectSummary[] = [];
  const earlier: NonNullable<QueueRows['earlier']> = [];
  const named = new Map(targets.map((p) => [p.id, p]));
  if (data) {
    for (const stop of data.modelStops ?? []) {
      const project = named.get(stop.projectId);
      if (
        project &&
        Array.isArray(data.groups[project.id]) &&
        !data.unavailable[project.id] &&
        !past.has(project.id)
      )
        modelStops.push({ project, stop });
    }
  }
  if (!pending && !preparing) {
    for (const project of targets) {
      const items = data?.groups[project.id];
      const error = data?.unavailable[project.id];
      // 권한 변경·조회 실패로 빠진 프로젝트를 남은 일 0건으로 표시하지 않습니다.
      if (error === 'records_preparing' || error === 'page_not_in_time') {
        if (error === 'page_not_in_time') lateProjects.add(project.id);
        preparingProjects.push(project);
      } else if (!Array.isArray(items) || error) {
        missing.push({
          project,
          noPhoto: error === 'review_origin_missing',
          checking: error === 'upgrade_check_running',
        });
      } else if (past.has(project.id)) {
        overdue.push(project);
      } else {
        if (data?.modelWarnings?.[project.id] === 'model_files_unconfirmed')
          fileWarnings.push(project);
        const time = formatSecondOfDay(data?.readAt?.[project.id]);
        if (time) earlier.push({ project, time });
        for (const item of items) rows.push({ project, item });
      }
    }
  }
  return {
    preparing,
    modelStops,
    total: ids.length,
    preparingProjects,
    lateProjects,
    fileWarnings,
    earlier,
    overdue,
    late: notInTime(query.failureReason),
    loaded:
      pending || preparing
        ? 0
        : ids.length - missing.length - preparingProjects.length - overdue.length,
    retry: () => void query.refetch(),
    rows,
    failed: missing.length > 0,
    missing,
    leftOut: targets.flatMap((project) => {
      const out = data?.leftOut?.[project.id];
      return out && !past.has(project.id) ? [{ project, ...out }] : [];
    }),
    pending,
  };
}

// 사유별로 한 번만 센 서버의 장수다. 사진 묶음이나 맡기 대상으로 만들지 않는다.
export function ModelHoldLine({ stop, name }: { stop: ModelStop; name?: string }) {
  const { projectId: id, reason, count, page } = stop;
  const known = Object.hasOwn(S.reason, reason);
  const destination =
    page === 'settings' && (reason === 'normal_label_required' || reason === 'normal_label_changed')
      ? 'normal'
      : page;
  const paths = {
    model: operatePath(id, 'model'),
    settings: `/p/${id}/settings#pass-targets`,
    region: `/p/${id}/settings/region`,
    evidence: evidencePath(id),
    normal: `/p/${id}/data#normal-label`,
  };
  return (
    <p className="held-note small" role="status">
      {name && (
        <strong>
          <bdi>{name}</bdi>
        </strong>
      )}
      <Pill tone="warn">{S.count(count)}</Pill>
      <span>{known ? S.reason[reason] : S.unknown}</span>
      {known && Object.hasOwn(paths, destination) && (
        <Link className="link" to={paths[destination]}>
          {S.link[destination]}
        </Link>
      )}
    </p>
  );
}

/** 읽을 수 없어 목록에서 뺀 검사: 몇 건인지 한 줄로 말하고, 그 이름이 있는 운영 현황의 안내로 보낸다. */
export function LeftOutNote({ leftOut }: Pick<QueueRows, 'leftOut'>) {
  if (!leftOut.length) return null;
  return (
    <div className="stack-sm">
      {leftOut.map(({ project, inspections, photos }) => (
        <p className="held-note" key={project.id} role="status">
          {M.leftOut(project.name, inspections, photos)}{' '}
          <Link to={`${operatePath(project.id)}#op-notices`}>{M.leftOutLink}</Link>
        </p>
      ))}
    </div>
  );
}

const HELD_SHOWN = 3;

/** 재검을 확인하는 프로젝트. 비운영 검사와 이름표의 줄은 자동 합격과 관계가 없다. */
const passProjects = (rows: readonly { project: ProjectSummary; item?: QueueItem }[]) => [
  ...new Map(
    rows
      .filter(({ item }) => !item || (item.kind === 'inspection' && !item.trial))
      .map(({ project }) => [project.id, project]),
  ).values(),
];

/** 재검 목록 위에 보류로 적은 프로젝트의 번호 */
export const heldNamed = (
  rows: readonly { project: ProjectSummary; item?: QueueItem }[],
  held: PassHolds,
): ReadonlySet<string> =>
  new Set(
    passProjects(rows)
      .filter((p) => held.get(p.id) === true)
      .map((p) => p.id),
  );

/**
 * 재검 목록에 있는 프로젝트의 자동 합격 상태. 줄마다 되풀이하지 않고 목록 위에 한 번 적으며,
 * 조건은 이름을 누르면 여는 결과 확인에 있다.
 */
export function HeldLine({
  projects,
  held,
  uncounted,
}: {
  projects: readonly ProjectSummary[];
  /** 없으면(이전 서버) 프로젝트의 상세에서 읽는다. null이면 요약을 읽지 못해 모두 모른다. */
  held?: PassHolds | null;
  uncounted?: HomeState['uncounted'];
}) {
  const api = useApi();
  const details = useQueries({
    queries: (held === undefined ? projects : []).map((p) => ({
      queryKey: keys.project(p.id),
      queryFn: () => api.getProject(p.id),
    })),
  });
  const state = (p: ProjectSummary, index: number) => {
    if (held === null || uncounted?.some((u) => u.projectId === p.id)) return null;
    if (held) return passHold(held, p.id);
    const detail = details[index]?.data;
    return detail ? isHeld(detail) : false;
  };
  const list = (rows: readonly ProjectSummary[]) =>
    rows.map((p) => (
      <Link
        key={p.id}
        className="link"
        aria-label={H.pass.resultAria(p.name)}
        to={evidencePath(p.id)}
      >
        {p.name}
      </Link>
    ));
  const line = (rows: readonly ProjectSummary[], known: boolean) => {
    if (!rows.length) return null;
    const label = known ? (
      <Pill tone="warn">{E.flag.held}</Pill>
    ) : (
      <span className="pass-flag unknown">{H.passUnknown}</span>
    );
    return rows.length > HELD_SHOWN ? (
      <details className="queue-held">
        <summary>
          {label} {H.pass.projects(rows.length)}
        </summary>
        <p className="held-note">{list(rows)}</p>
      </details>
    ) : (
      <p className="held-note queue-held">
        {label}
        {list(rows)}
      </p>
    );
  };
  return (
    <>
      {line(
        projects.filter((p, index) => state(p, index) === true),
        true,
      )}
      {line(
        projects.filter((p, index) => state(p, index) === null),
        false,
      )}
    </>
  );
}

/**
 * 오늘의 확인할 일. 역할이 할 수 있는 일로 나눈다: 재검 확인(검사 사진)이 먼저, 그다음 이름표 확인.
 * 두 목록을 한 줄로 섞지 않는다. 권하는 단추(주 단추)는 맨 위 목록의 첫 줄 하나다.
 */
interface TodayQueueProps {
  queue: QueueRows;
  /** 단일 사용자의 이번 화면에서 다시 읽은 검사별 합계. 사진과 맡기는 확인 목록에서만 받습니다. */
  inspectionTotals: ReviewEntry[];
  /** 이 목록이 화면의 권하는 일이다. 담당자의 자동 합격 줄이 위에 있으면 false */
  primary?: boolean;
  /** 요약 조회가 실패한 경우(null)에는 마지막으로 본 프로젝트 상세를 현재 상태로 쓰지 않는다. */
  held?: PassHolds | null;
  /** 이번 요약에서 세지 못한 프로젝트. 보류가 아니라고 읽지 않는다 */
  uncounted?: HomeState['uncounted'];
  /** 오늘 전체의 읽기 실패 안내가 이 목록의 실패까지 말한다. 목록은 그리지 않아도 사람이 고른 것은 지킨다 */
  covered?: boolean;
}

/** 한 목록에서 사람이 고른 종류와 펼친 상태 */
interface Chosen {
  kind: Kind | '';
  all: boolean;
}
const NOTHING_CHOSEN: Chosen = { kind: '', all: false };

/**
 * 고른 종류와 `모두 보기`는 받은 답이 아니라 사람의 것이다 (LG10). 목록이 사라지는 읽기 실패와 다시 시도를 지나도 남도록
 * 목록이 아니라 화면이 가진다.
 */
export function TodayQueue({ covered = false, ...props }: TodayQueueProps) {
  const [chosen, setChosen] = useState<Readonly<Record<string, Chosen>>>({});
  if (covered) return null;
  const choice = (list: string) => ({
    chosen: chosen[list] ?? NOTHING_CHOSEN,
    onChoose: (next: Chosen) => setChosen((before) => ({ ...before, [list]: next })),
  });
  return (
    <>
      {props.queue.preparingProjects?.map((project) => (
        <p key={project.id} className="small muted" role="status">
          <bdi>{project.name}</bdi> · {formatShortId(project.id)} ·{' '}
          {props.queue.lateProjects?.has(project.id) ? M.notInTime : M.preparing}
        </p>
      ))}
      {props.queue.fileWarnings?.map((project) => (
        <p key={project.id} className="small" role="status">
          <strong>
            <bdi>{project.name}</bdi>
          </strong>{' '}
          · {S.fileWarning}
        </p>
      ))}
      {/* 몇 초마다 바뀌는 시각이므로 화면 낭독기가 매번 읽는 상태 알림으로 두지 않는다. */}
      {props.queue.earlier?.map(({ project, time }) => (
        <p key={project.id} className="small muted" data-read-at={project.id}>
          <bdi>{project.name}</bdi> · {H.readAtWhy(time)}
        </p>
      ))}
      {props.queue.overdue?.map((project) => (
        <p key={project.id} className="small muted">
          <bdi>{project.name}</bdi> · {formatShortId(project.id)} · {M.overdue}
        </p>
      ))}
      {props.queue.modelStops?.map(({ project, stop }) => (
        <ModelHoldLine key={project.id + '/' + stop.reason} name={project.name} stop={stop} />
      ))}
      <PhotoQueues {...props} choice={choice} />
    </>
  );
}

function PhotoQueues({
  queue,
  inspectionTotals,
  held,
  uncounted,
  primary = true,
  choice,
}: Omit<TodayQueueProps, 'covered'> & {
  choice: (list: string) => { chosen: Chosen; onChoose: (next: Chosen) => void };
}) {
  const { rows, failed, pending } = queue;
  const { key, state } = useLocation();
  // 맡기·해제가 거절되면 새 목록에서 그 줄이 사라질 수 있다. 까닭은 줄이 아니라 이 화면이 가지고 있다.
  const [failure, setFailure] = useState<Failure | null>(null);
  const orphan = (shown: readonly string[]) =>
    failure && !shown.includes(failure.block) && <FormError>{failure.message}</FormError>;
  if (!rows.length) {
    if (queue.preparing) return <PreparingRecords late={queue.late} />;
    if (!failed && !pending) return orphan([]);
    const excluded = new Set([
      ...queue.missing.map(({ project }) => project.id),
      ...(queue.preparingProjects ?? []).map((project) => project.id),
      ...(uncounted ?? []).map((p) => p.projectId),
    ]);
    const known = inspectionTotals.filter(({ project }) => !excluded.has(project.id));
    if (!inspectionTotals.length || queue.modelStops?.length)
      return (
        <>
          <QueueNotice queue={queue} />
          {orphan([])}
        </>
      );
    // 목록을 기다리는 동안에도 이번에 확인한 재검 수는 남깁니다.
    // 첫 사진을 확인하기 전에는 이전 목록이나 확인 시작 단추를 표시하지 않습니다.
    const { total, trialCount: trial } = countWaiting(known);
    return (
      <section className="home-block" aria-labelledby="home-review" aria-busy={pending}>
        <div className="home-head">
          <h2 id="home-review">{M.titleReview}</h2>
          <QueueNotice queue={queue} />
          {known.length > 0 && (
            <p className="small muted">
              {M.totalsOnly} {H.review.count(total)}
              {trial > 0 && ` · ${O.trial.count(trial)}`}
              <ReadAt entries={known} />
            </p>
          )}
        </div>
        {orphan([])}
      </section>
    );
  }
  const review = rows.filter((r) => isInspection(r.item) && !r.item.confirmsReject);
  const rejects = rows.filter((r) => r.item.confirmsReject);
  const labels = rows.filter((r) => !isInspection(r.item));
  // 도우미가 질문을 가리켜 온 이동마다 거르기를 풀고 그 줄을 다시 보인다.
  const labelList = askedQuestion(state) ? key : 'labels';
  return (
    <>
      {queue.preparing && <PreparingRecords late={queue.late} />}
      {orphan(
        [
          review.length > 0 && 'home-review',
          rejects.length > 0 && 'home-rejects',
          labels.length > 0 && 'home-labels',
        ].filter((id) => id !== false),
      )}
      {review.length > 0 && (
        <QueueBlock
          {...choice('home-review')}
          id="home-review"
          title={M.titleReview}
          queue={queue}
          failure={failure}
          onFailure={setFailure}
          rows={review}
          primary={primary}
          inspection
          {...(held !== undefined ? { held } : {})}
          {...(uncounted ? { uncounted } : {})}
        />
      )}
      {rejects.length > 0 && (
        <QueueBlock
          {...choice('home-rejects')}
          id="home-rejects"
          title={M.titleRejects}
          queue={queue}
          failure={failure}
          onFailure={setFailure}
          rows={rejects}
          primary={primary && review.length === 0}
          inspection
          note={M.rejectsNote}
        />
      )}
      {labels.length > 0 && (
        <QueueBlock
          {...choice(labelList)}
          key={labelList}
          id="home-labels"
          title={M.titleLabels}
          queue={queue}
          failure={failure}
          onFailure={setFailure}
          rows={labels}
          primary={primary && review.length === 0 && rejects.length === 0}
          inspection={false}
        />
      )}
    </>
  );
}

/** 장수 옆에 적는 읽은 시각. 여러 곳의 합이면 가장 먼저 읽은 때이고, 모두 지금의 수이면 없다. */
export function ReadAt({ entries }: { entries: readonly ReviewEntry[] }) {
  const time = formatSecondOfDay(
    entries
      .map((entry) => entry.readAt)
      .filter((at) => !!at)
      .sort()[0],
  );
  return time ? <> · {H.readAt(time)}</> : null;
}

function QueueNotice({ queue }: { queue: QueueRows }) {
  if (queue.preparing) return null;
  if (!queue.failed && !queue.pending) return null;
  const failedNames = queue.missing.map(({ project, noPhoto, checking }) => (
    <span className="queue-missing" key={project.id}>
      <bdi>{project.name}</bdi> · {formatShortId(project.id)}
      {noPhoto && <span className="form-error"> {M.missingPhoto}</span>}
      {checking && <span> {M.missingChecking}</span>}
    </span>
  ));
  return (
    <div className="row small" role={queue.failed ? 'alert' : 'status'}>
      {queue.failed ? (
        <span className="form-error">{queue.loaded === 0 ? M.allFailed : M.failed}</span>
      ) : (
        <span className="muted">{M.loading}</span>
      )}
      {queue.loaded > 0 && <span>{M.progress(queue.loaded, queue.total)}</span>}
      {queue.failed && <LinkButton onClick={queue.retry}>{common.retry}</LinkButton>}
      {failedNames.length === 1 && (
        <span className="queue-missing">
          {M.missing} · {failedNames}
        </span>
      )}
      {failedNames.length > 1 && (
        <details className="queue-missing">
          <summary>{M.missingCount(failedNames.length)}</summary>
          <div className="stack-sm">{failedNames}</div>
        </details>
      )}
    </div>
  );
}

function QueueBlock({
  queue,
  failure,
  onFailure,
  id,
  title,
  rows,
  primary,
  inspection,
  note = M.scope,
  held,
  uncounted,
  chosen,
  onChoose,
}: {
  chosen: Chosen;
  onChoose: (next: Chosen) => void;
  queue: QueueRows;
  failure: Failure | null;
  onFailure: (failure: Failure | null) => void;
  id: string;
  title: string;
  rows: { project: ProjectSummary; item: QueueItem }[];
  /** 이 목록의 첫 줄이 오늘 화면의 권하는 일이다 */
  primary: boolean;
  inspection: boolean;
  /** 제목 아래의 설명 (검사 사진의 목록에만) */
  note?: string;
  held?: PassHolds | null;
  /** 이번 요약에서 세지 못한 프로젝트. 보류가 아니라고 읽지 않는다 */
  uncounted?: HomeState['uncounted'];
}) {
  const person = usePersonName();
  const api = useApi().projectAccess!;
  const navigate = useNavigate();
  const cache = useQueryClient();
  const toast = useToast();
  // 로그인 없는 단일 사용자 설치에는 나눠 맡을 사람이 없다: 맡기·맡은 사람·해제 없이 바로 확인한다.
  const shared = Boolean(useCapabilities().teamSettings);
  const { kind, all } = chosen;
  const mutation = useSaveMutation({
    mutationFn: ({ id, action }: { id: string; action: Action }) => api.act(id, action),
    // 맡기를 마친 사진은 바로 엽니다. 오늘로 돌아오면 새 집계를 읽습니다.
    onSuccess: (_data, { id, action }) => {
      if (action.action === 'claim' && action.item.startsWith('second/')) forgetVerdicts(cache, id);
      return cache.invalidateQueries({
        queryKey: ['review-queue'],
        refetchType: action.action === 'claim' ? 'none' : 'active',
      });
    },
    onError: () => cache.invalidateQueries({ queryKey: ['review-queue'] }),
  });
  const send = (input: { id: string; action: Action }, onSuccess: () => void) => {
    onFailure(null);
    mutation.mutate(input, {
      onSuccess,
      onError: (error) => onFailure({ block: id, message: error.message }),
    });
  };

  const kinds = ORDER.filter((k) => rows.some((r) => r.item.kind === k));
  const active = kind && kinds.includes(kind) ? kind : '';
  const groups = groupRows(active ? rows.filter((r) => r.item.kind === active) : rows);
  const { asked, preparing, failureReason } = useAskedQuestion(
    rows.some((r) => r.item.kind === 'expert'),
  );
  const busy = mutation.isPending || queue.preparing || preparing;
  const isAsked = (g: Group) => g.kind === 'expert' && g.project.id === asked?.project;
  const askedAt = groups.findIndex(isAsked);
  const row = useArrival(askedAt >= 0);
  const shown = all ? groups : groups.filter((_, i) => i < SHOWN || i === askedAt);
  const go = (id: string, item: QueueItem) => {
    const t = target(id, item);
    if (!t) return;
    // 맡지 않은 확인은 맡은 사진 화면(맡기 막대)이 아니라 그 검사의 한 장씩 확인으로 연다.
    const state =
      shared || item.kind === 'expert'
        ? t.state
        : { review: true as const, photoId: t.state.photoId };
    navigate(t.path, { state });
  };
  const unit = inspection ? M.countPhotos : M.count;

  return (
    <section className="home-block" aria-labelledby={id} aria-busy={queue.pending}>
      <div className="home-head">
        <h2 id={id}>{title}</h2>
        <QueueNotice queue={queue} />
        {preparing && !queue.preparing && <PreparingRecords error={failureReason} />}
        {inspection && shared && <p className="small muted">{note}</p>}
        <HeldLine
          projects={passProjects(rows)}
          {...(held !== undefined ? { held } : {})}
          {...(uncounted ? { uncounted } : {})}
        />
      </div>
      {kinds.length > 1 && (
        <div className="seg-fit">
          <Segmented<Kind | ''>
            label={M.filter}
            value={active}
            onChange={(v) => {
              onChoose({ kind: v, all: false });
            }}
            options={[
              {
                value: '' as const,
                label: `${queue.pending || queue.failed || queue.preparingProjects?.length ? M.partial : M.all} ${unit(rowCount(rows))}`,
              },
              ...kinds.map((k) => ({
                value: k,
                label: `${M.kinds[k]} ${unit(rowCount(rows.filter((r) => r.item.kind === k)))}`,
              })),
            ]}
          />
        </div>
      )}
      {groups.length > 0 && (
        <div className="card">
          <ul className="queue-list">
            {shown.map((g, index) => {
              const trial = g.items[0]?.trial;
              const label = g.disputed ? M.disputed : g.noPhoto ? M.lineNoPhoto : M.kinds[g.kind];
              const name = trial ? `${label} · ${O.trial.tag}` : label;
              // 도우미가 가리킨 질문이면 묶음의 첫 질문이 아니라 그 질문을 보이고 연다.
              const question = index === askedAt ? asked!.item : null;
              const mine = question ? (question.claimedBy ? [question] : []) : g.mine;
              const held = countWaiting(question ? [question] : g.items).mine;
              const start = question ?? ((shared && mine[0]) || g.items[0]!);
              const extra = question
                ? [
                    M.opens(null, question.photoName ?? null),
                    question.reason && M.because(question.reason),
                  ]
                    .filter(Boolean)
                    .join(' · ')
                : detail(g, start, person);
              const part = inspection ? openingRun(g.items, start) : '';
              const main = primary && index === 0;
              return (
                <li
                  key={g.key}
                  className="queue-row"
                  {...(question ? { ref: row, tabIndex: -1, 'aria-current': true } : {})}
                >
                  <span className="kind">
                    <Pill>{label}</Pill>
                  </span>
                  <span className="meta">
                    <span className="nm">
                      {g.project.name}
                      {trial && (
                        <>
                          {' '}
                          <Pill tone="warn">{O.trial.tag}</Pill>
                        </>
                      )}
                      {g.project.sample && (
                        <>
                          {' '}
                          <Pill title={H.sampleTagTitle}>{H.sampleTag}</Pill>
                        </>
                      )}
                    </span>
                    <span className="st">
                      {(g.noPhoto ? M.count : unit)(groupCount(g))}
                      {part && ` · ${part}`}
                      {shared && ' · '}
                      {!shared ? null : mine.length ? (
                        <span title={M.claimRule}>
                          {mine[0]!.claimedAt && formatTimeOfDay(mine[0]!.claimedAt)
                            ? M.mineSince(held, formatTimeOfDay(mine[0]!.claimedAt)!)
                            : M.mine(held)}
                        </span>
                      ) : (
                        M.open
                      )}
                      {extra ? ` · ${extra}` : ''}
                    </span>
                  </span>
                  <span className="acts">
                    {!shared ? (
                      <Button
                        variant={main ? 'primary' : 'default'}
                        aria-label={LH.startAria(name, g.project.name)}
                        disabled={busy}
                        onClick={() => {
                          if (start.kind !== 'expert') return go(g.project.id, start);
                          // 단일 사용자의 메모도 서버에서 이 요청만 맡아야 완료할 수 있다.
                          send(
                            { id: g.project.id, action: { item: start.id, action: 'claim' } },
                            () => go(g.project.id, start),
                          );
                        }}
                      >
                        {LH.start}
                      </Button>
                    ) : null}
                    {shared && mine.length > 0 && (
                      <LinkButton
                        disabled={busy}
                        aria-label={M.releaseAria(name, g.project.name)}
                        onClick={() =>
                          send(
                            {
                              id: g.project.id,
                              action: {
                                item: mine[0]!.id,
                                action: 'release',
                                expectedClaim: expectedClaim(mine[0]!),
                              },
                            },
                            () => toast(M.released),
                          )
                        }
                      >
                        {M.release}
                      </LinkButton>
                    )}
                    {!shared ? null : mine.length ? (
                      <Button
                        variant={main ? 'primary' : 'default'}
                        disabled={busy}
                        aria-label={M.resumeAria(name, g.project.name)}
                        onClick={() => go(g.project.id, start)}
                      >
                        {M.resume}
                      </Button>
                    ) : (
                      <Button
                        variant={main ? 'primary' : 'default'}
                        disabled={busy}
                        aria-label={M.claimAria(name, g.project.name)}
                        onClick={() => {
                          const item = start;
                          send(
                            { id: g.project.id, action: { item: item.id, action: 'claim' } },
                            () => go(g.project.id, item),
                          );
                        }}
                      >
                        {M.claim}
                      </Button>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
          {groups.length > SHOWN && (
            <div className="queue-foot">
              <LinkButton aria-expanded={all} onClick={() => onChoose({ kind, all: !all })}>
                {all ? M.showFewer(title) : M.showAll(title, groups.length)}
              </LinkButton>
            </div>
          )}
        </div>
      )}
      {failure?.block === id && <FormError>{failure.message}</FormError>}
    </section>
  );
}
