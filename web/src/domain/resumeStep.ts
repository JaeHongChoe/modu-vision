import type { HomeState, ProjectSummary } from '../api';
import { server } from '../messages';
import { home as H } from '../messages.home';

/** 학습을 다시 시작할 수 있는 사람에게만 그 작업을 안내합니다. */
export function canTrain(p: Pick<ProjectSummary, 'access'>): boolean {
  return !p.access || p.access.actions.includes('operate');
}

/** 학습을 할 수 있는 역할의 오늘 화면에는 최근 실패 하나를 먼저 보입니다. */
export function orderTrainingAlerts<T extends Pick<ProjectSummary, 'lastTraining'>>(
  rows: readonly T[],
) {
  const time = (row: T) => {
    const value = row.lastTraining?.finishedAt ?? row.lastTraining?.createdAt;
    const at = value ? Date.parse(value) : NaN;
    return Number.isFinite(at) ? at : -Infinity;
  };
  const ordered = [...rows].sort(
    (a, b) =>
      Number(b.lastTraining?.state === 'failed') - Number(a.lastTraining?.state === 'failed') ||
      time(b) - time(a),
  );
  const rest = ordered.slice(1);
  const failed = rest.filter((row) => row.lastTraining?.state === 'failed').length;
  return { ordered, rest, failed, stopped: rest.length - failed };
}

const DAY = 24 * 60 * 60 * 1000;

/** 하루가 지난 실패와 중지를 가른다. 시각을 모르면 새것으로 본다. */
export function splitByAge<T extends Pick<ProjectSummary, 'lastTraining'>>(
  rows: readonly T[],
  now: number,
): { fresh: T[]; old: T[] } {
  const past = (row: T) => {
    const at = Date.parse(row.lastTraining?.finishedAt ?? row.lastTraining?.createdAt ?? '');
    return now - at > DAY;
  };
  return { fresh: rows.filter((row) => !past(row)), old: rows.filter(past) };
}

/** 프로젝트가 어디까지 왔는지에 따른 다음 할 일과 여는 곳. 서버 요약이 있으면 그것을 따른다. */
export function nextStep(
  p: Pick<
    ProjectSummary,
    | 'id'
    | 'task'
    | 'access'
    | 'badge'
    | 'resumeAt'
    | 'normalLabelRequired'
    | 'latestModelId'
    | 'activeModelId'
  >,
  next: HomeState['next'],
): { text: string; path: string } {
  const base = `/p/${p.id}`;
  const entry = next.get(p.id);
  // 권한이 없는 역할에 프로젝트 공통 다음 행동(학습·검사 시작)을 주면 권한 안내에서 막힌다.
  // 완료된 검사는 누구나 읽을 수 있지만 재검 판정은 inspect 권한을 받은 사람만 한다.
  const operate = canTrain(p);
  const label = !p.access || p.access.actions.includes('label');
  const inspect = !p.access || p.access.actions.includes('inspect');
  const photos = { text: H.resume.next.view, path: `${base}/data` };
  if (p.badge.text === server.status.trainingBadge && operate)
    return { text: H.resume.next.training, path: `${base}/train` };
  if (entry?.action === 'start_inspection' && p.normalLabelRequired)
    return operate && (!p.access || p.access.actions.includes('manage'))
      ? { text: H.resume.next.normal, path: `${base}/data#normal-label` }
      : { text: H.resume.next.result, path: `${base}/result` };
  switch (entry?.action) {
    case 'add_photos':
    case 'label_photos':
      return label ? { text: H.resume.action[entry.action], path: photos.path } : photos;
    case 'train_model':
      return operate ? { text: H.resume.action.train_model, path: `${base}/train` } : photos;
    case 'review_model':
      if (!operate) return { text: H.resume.next.result, path: `${base}/result` };
      return {
        text: H.resume.action.review_model,
        path:
          p.activeModelId && p.latestModelId
            ? `${base}/operate/model?compare=${p.activeModelId},${p.latestModelId}`
            : `${base}/result`,
      };
    case 'start_inspection':
    case 'retrain_model':
      if (entry.latestRunId && operate && p.task !== 'enhancement')
        return entry.action === 'start_inspection'
          ? { text: H.resume.startInspection, path: `${base}/operate/inspect` }
          : { text: H.resume.retrainModel, path: `${base}/train` };
      return {
        text:
          operate && p.task !== 'enhancement'
            ? H.resume.action[entry.action]
            : H.resume.next.result,
        path: `${base}/result`,
      };
    case 'open_inspection':
    case 'review_inspection':
      return {
        text: H.resume.action[inspect ? entry.action : 'open_inspection'],
        path: entry.latestRunId
          ? `${base}/operate/inspect/${entry.latestRunId}`
          : `${base}/operate/inspect`,
      };
    default:
      if (!operate && p.resumeAt !== 'result') return photos;
      return { text: H.resume.next[p.resumeAt], path: `${base}/${p.resumeAt}` };
  }
}

/**
 * 이어하기 줄의 다음 할 일. 위 확인 목록이 그 프로젝트의 첫 검사를 이미 권했으면 다른 검사를 또 권하지 않고
 * 프로젝트만 연다.
 */
export function resumeStep(
  p: Parameters<typeof nextStep>[0],
  next: HomeState['next'],
  listed: boolean,
): { text: string; path: string } {
  return listed && next.get(p.id)?.action === 'review_inspection'
    ? { text: H.resume.openProject, path: `/p/${p.id}/operate` }
    : nextStep(p, next);
}

/**
 * 다음 할 일이 비운영 검사를 여는지. 표시는 그 검사에 관한 것이므로 검사를 여는 줄에만 붙이고,
 * 운영 모델을 지정한 뒤에는 프로젝트의 상태로 읽히므로 붙이지 않는다.
 */
export function opensTrial(
  p: Parameters<typeof nextStep>[0] & Pick<ProjectSummary, 'activeModelId'>,
  next: HomeState['next'],
): boolean {
  const entry = next.get(p.id);
  return (
    !!entry?.trial &&
    !!entry.latestRunId &&
    !p.activeModelId &&
    nextStep(p, next).path.endsWith(`/operate/inspect/${entry.latestRunId}`)
  );
}
