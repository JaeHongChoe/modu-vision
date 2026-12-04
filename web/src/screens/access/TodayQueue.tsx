import { usePersonName } from '../TeamSession';
import { useState } from 'react';
import { useQueries, useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { useApi, type ProjectSummary } from '../../api';
import type { Action } from '../../api/generated';
import type { QueueItem } from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Segmented } from '../../components/Segmented';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { common } from '../../messages';
import { formatTimeOfDay } from '../../domain/format';
import { claim as C, queue as M } from '../../messages.access';
import { home as H } from '../../messages.home';
import { ProjectHeldNote } from '../result/PassEvidence';

type Kind = QueueItem['kind'];
/** 먼저 할 일부터: 두 사람 확인 → 전문가 확인 → 재검 → 다시 확인 → 이름표 확인 → 제안 확인 */
const ORDER: Kind[] = ['second', 'expert', 'inspection', 'blocked', 'photo', 'proposal'];
const SHOWN = 5;

interface Group {
  key: string;
  project: ProjectSummary;
  kind: Kind;
  items: QueueItem[];
  mine: QueueItem[];
}

/** 프로젝트와 할 일 종류로 묶는다. 한 줄이 "어느 프로젝트에서 무엇을 몇 건"이다. */
function groupRows(rows: { project: ProjectSummary; item: QueueItem }[]): Group[] {
  const map = new Map<string, Group>();
  for (const { project, item } of rows) {
    const key = project.id + '/' + item.kind;
    const g = map.get(key) ?? { key, project, kind: item.kind, items: [], mine: [] };
    g.items.push(item);
    if (item.claimedBy) g.mine.push(item);
    map.set(key, g);
  }
  return [...map.values()].sort(
    (a, b) =>
      Number(!a.mine.length) - Number(!b.mine.length) ||
      ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind) ||
      b.items.length - a.items.length,
  );
}

/** 맡은 항목이 열 화면과 그 화면이 처음 보일 사진 */
export function target(id: string, item: QueueItem) {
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
    path: run ? '/p/' + id + '/result/inspect/' + run : '/p/' + id + '/data',
    state: { review: true, photoId: photo, assignment: item },
  };
}

function detail(g: Group, person: ReturnType<typeof usePersonName>): string {
  const first = g.items[0]!;
  if (g.kind === 'second' && first.firstReviewer) {
    const decision = first.decision ? (C.decisions[first.decision] ?? first.decision) : '';
    return M.firstBy(person(first.firstReviewer)) + (decision ? ` · ${decision}` : '');
  }
  if (g.kind === 'expert' && first.reason) return M.because(first.reason);
  if (g.kind === 'blocked') return M.blockedWhy;
  return '';
}

/** 재검(검사 사진)인가: 재검, 기준이 바뀌어 다시 볼 사진, 검사 사진의 두 사람 확인 */
const isInspection = (item: QueueItem) =>
  item.kind === 'inspection' ||
  item.kind === 'blocked' ||
  (item.kind === 'second' && item.source === 'inspection');

export interface QueueRows {
  rows: { project: ProjectSummary; item: QueueItem }[];
  failed: boolean;
  pending: boolean;
}

/** 오늘의 확인 목록. 이어하기가 같은 프로젝트를 다시 그리지 않도록 오늘 화면에서 한 번 읽는다. */
export function useQueueRows(projects: ProjectSummary[]): QueueRows {
  const api = useApi().projectAccess;
  const targets = api ? projects.filter((p) => p.access?.actions.includes('review')) : [];
  const queries = useQueries({
    queries: targets.map((p) => ({
      queryKey: ['review-queue', p.id],
      queryFn: () => api!.queue(p.id),
      refetchInterval: 30000,
    })),
  });
  return {
    rows: queries.flatMap((q, i) =>
      (q.data?.items ?? []).map((item) => ({ project: targets[i]!, item })),
    ),
    failed: queries.some((q) => q.error),
    pending: queries.some((q) => q.isPending),
  };
}

/**
 * 오늘의 확인할 일. 역할이 할 수 있는 일로 나눈다: 재검 확인(검사 사진)이 먼저, 그다음 이름표 확인.
 * 두 목록을 한 줄로 섞지 않는다. 권하는 단추(주 단추)는 맨 위 목록의 첫 줄 하나다.
 */
export function TodayQueue({
  queue,
  held,
}: {
  queue: QueueRows;
  /** 프로젝트 요약의 자동 합격 보류 여부. 요약이 있으면 넘기고(없는 프로젝트는 보류 아님), 없으면 프로젝트 상세로 정한다 */
  held?: ReadonlyMap<string, boolean>;
}) {
  const { rows, failed, pending } = queue;
  if (!rows.length && !failed) return null;
  const review = rows.filter((r) => isInspection(r.item));
  const labels = rows.filter((r) => !isInspection(r.item));
  return (
    <>
      {review.length > 0 && (
        <QueueBlock
          id="home-review"
          title={M.titleReview}
          rows={review}
          primary
          inspection
          {...(held ? { held } : {})}
        />
      )}
      {labels.length > 0 && (
        <QueueBlock
          id="home-labels"
          title={M.titleLabels}
          rows={labels}
          primary={review.length === 0}
          inspection={false}
        />
      )}
      {pending && !rows.length && (
        <p className="muted small" role="status">
          {common.loading}
        </p>
      )}
      {failed && <p className="small form-error">{M.failed}</p>}
    </>
  );
}

function QueueBlock({
  id,
  title,
  rows,
  primary,
  inspection,
  held,
}: {
  id: string;
  title: string;
  rows: { project: ProjectSummary; item: QueueItem }[];
  /** 이 목록의 첫 줄이 오늘 화면의 권하는 일이다 */
  primary: boolean;
  inspection: boolean;
  held?: ReadonlyMap<string, boolean>;
}) {
  const person = usePersonName();
  const api = useApi().projectAccess!;
  const navigate = useNavigate();
  const cache = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState<Kind | ''>('');
  const [all, setAll] = useState(false);
  const mutation = useMutation({
    mutationFn: ({ id, action }: { id: string; action: Action }) => api.act(id, action),
    onSettled: () => cache.invalidateQueries({ queryKey: ['review-queue'] }),
  });

  const kinds = ORDER.filter((k) => rows.some((r) => r.item.kind === k));
  const active = kind && kinds.includes(kind) ? kind : '';
  const groups = groupRows(active ? rows.filter((r) => r.item.kind === active) : rows);
  const shown = all ? groups : groups.slice(0, SHOWN);
  const go = (id: string, item: QueueItem) => {
    const t = target(id, item);
    if (t) navigate(t.path, { state: t.state });
  };
  const unit = inspection ? M.countPhotos : M.count;

  return (
    <section className="home-block" aria-labelledby={id}>
      <div className="home-head">
        <h2 id={id}>{title}</h2>
      </div>
      {kinds.length > 1 && (
        <div className="seg-fit">
          <Segmented<Kind | ''>
            label={M.filter}
            value={active}
            onChange={(v) => {
              setKind(v);
              setAll(false);
            }}
            options={[
              { value: '' as const, label: `${M.all} ${rows.length}` },
              ...kinds.map((k) => ({
                value: k,
                label: `${M.kinds[k]} ${rows.filter((r) => r.item.kind === k).length}`,
              })),
            ]}
          />
        </div>
      )}
      {groups.length > 0 && (
        <div className="card">
          <ul className="queue-list">
            {shown.map((g, index) => {
              const name = M.kinds[g.kind];
              const extra = detail(g, person);
              const main = primary && index === 0;
              return (
                <li key={g.key} className="queue-row">
                  <span className="kind">
                    <Pill>{name}</Pill>
                  </span>
                  <span className="meta">
                    <span className="nm">
                      {g.project.name}
                      {g.project.sample && (
                        <>
                          {' '}
                          <Pill title={H.sampleTagTitle}>{H.sampleTag}</Pill>
                        </>
                      )}
                    </span>
                    <span className="st">
                      {unit(g.items.length)} ·{' '}
                      {g.mine.length ? (
                        <span title={M.claimRule}>
                          {g.mine[0]!.claimedAt && formatTimeOfDay(g.mine[0]!.claimedAt)
                            ? M.mineSince(g.mine.length, formatTimeOfDay(g.mine[0]!.claimedAt)!)
                            : M.mine(g.mine.length)}
                        </span>
                      ) : (
                        M.open
                      )}
                      {extra ? ` · ${extra}` : ''}
                    </span>
                    {g.kind === 'inspection' && (
                      <ProjectHeldNote
                        projectId={g.project.id}
                        held={held ? (held.get(g.project.id) ?? false) : undefined}
                        className="queue-held"
                      />
                    )}
                  </span>
                  <span className="acts">
                    {g.mine.length > 0 && (
                      <LinkButton
                        disabled={mutation.isPending}
                        aria-label={M.releaseAria(name, g.project.name)}
                        onClick={() =>
                          mutation.mutate(
                            {
                              id: g.project.id,
                              action: { item: g.mine[0]!.id, action: 'release' },
                            },
                            { onSuccess: () => toast(M.released) },
                          )
                        }
                      >
                        {M.release}
                      </LinkButton>
                    )}
                    {g.mine.length ? (
                      <Button
                        variant={main ? 'primary' : 'default'}
                        disabled={mutation.isPending}
                        aria-label={M.resumeAria(name, g.project.name)}
                        onClick={() => go(g.project.id, g.mine[0]!)}
                      >
                        {M.resume}
                      </Button>
                    ) : (
                      <Button
                        variant={main ? 'primary' : 'default'}
                        disabled={mutation.isPending}
                        aria-label={M.claimAria(name, g.project.name)}
                        onClick={() => {
                          const item = g.items[0]!;
                          mutation.mutate(
                            { id: g.project.id, action: { item: item.id, action: 'claim' } },
                            { onSuccess: () => go(g.project.id, item) },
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
              <LinkButton onClick={() => setAll(!all)}>
                {all ? M.showFewer : M.showAll(groups.length)}
              </LinkButton>
            </div>
          )}
        </div>
      )}
      {mutation.error && <FormError>{mutation.error.message}</FormError>}
    </section>
  );
}
