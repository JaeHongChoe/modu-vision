import type { InspectionRow } from '../api/inspection';
import { modelOpinion } from '../domain/reviewOpinion';
import { scorePercentText } from '../domain/thresholdText';
import { formatEventTime } from '../domain/format';
import { modelNumber } from '../domain/modelNames';
import { cardName, unnamedModel } from './cardNames';
import { num } from '../domain/num';
import { inspection as I } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { carry } from '../messages.line';
import { lineReview, reviewFlow as RF } from '../messages.review';
import type { ApprovalItem } from './timeline';

const D = L.decision;
const identifier = (v: unknown): v is string =>
  typeof v === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(v);
const hash = (v: unknown): v is string => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const runId = (v: unknown): v is string => typeof v === 'string' && /^[0-9a-f]{32}$/.test(v);
const integer = (v: unknown, min = 0): v is number =>
  typeof v === 'number' && Number.isSafeInteger(v) && v >= min;
const readable = (v: unknown): v is string =>
  typeof v === 'string' && !!v.trim() && !/[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(v);
const recordedAs = (v: unknown) => v === 'undo' || v === 'disagreement';
/** 되돌리면 앞선 합격이 두 번째 사람을 다시 기다리면 true. 서버는 해당할 때만 이 값을 보낸다. */
const validWait = (v: unknown) => v === undefined || v === true;
const asVerdict = (v: unknown) => (v === 'OK' ? '합격' : v === 'NG' ? '불합격' : null);
/** 지금의 판정. 합격이 지금은 재검이면 서버가 REVIEW와 당시 판정(recordedVerdict)을 함께 보낸다. */
const asCurrent = (v: unknown) => (v === 'REVIEW' ? '재검' : asVerdict(v));
const label = (v: unknown) => (readable(v) ? '이름표 ‘' + v + '’' : null);
const regionState = (v: unknown) =>
  v === 'confirm' ? carry.stateConfirm : v === 'dismiss' ? carry.stateDismiss : null;

export type RegionMark = {
  width: number;
  height: number;
  points: string;
  title: string;
  zoom: string;
};
function opinionLine(raw: unknown, sorting: boolean) {
  if (!raw || typeof raw !== 'object') return undefined;
  const facts = raw as Record<string, unknown>;
  const prediction = readable(facts.prediction) ? facts.prediction : null;
  const confidence =
    typeof facts.confidence === 'number' ? scorePercentText(facts.confidence) : null;
  if (sorting && prediction) return I.sortingPrediction(I.sortedKind(prediction), confidence);
  if (facts.task === 'detection' && integer(facts.boxes))
    return RF.opinion.found(false, facts.boxes);
  if (facts.task === 'segmentation' && integer(facts.regions))
    return RF.opinion.found(true, facts.regions);
  if (facts.task === 'anomaly' || (prediction && readable(facts.normal))) {
    return modelOpinion(
      facts as unknown as InspectionRow,
      facts.task === 'anomaly' ? 'anomaly' : 'goodbad',
      readable(facts.normal) ? facts.normal : null,
    ).line;
  }
  return (
    [prediction ?? asCurrent(facts.verdict), confidence].filter(Boolean).join(' · ') || undefined
  );
}

export type Verification = {
  /** 사진을 부르는 말. 없으면 ‘판정할 사진’이다. */
  title?: string;
  opinion?: string;
  url: string | null;
  photo: string;
  confirm: string;
  mark?: RegionMark;
};

/** 기록한 뒤 남는 판정. 서버가 제품의 판정 규칙으로 계산해 보낸다. 없거나 읽을 수 없으면 승인하지 않는다. */
function outcomeOf(review: Record<string, unknown>, verdictLabel: (v: unknown) => string | null) {
  const value = review.outcome;
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const { verdict, secondCheck } = value as Record<string, unknown>;
  const after = verdict === 'REVIEW' ? '재검' : verdictLabel(verdict);
  return after && secondCheck === null ? after : null;
}

/**
 * 두 사람 확인을 켠 동안 낸 합격. 서버는 기록한 뒤의 판정을 보내지 않고, 카드도 말하지 않는다.
 * 다른 값과 함께 오면 어느 쪽도 믿지 않는다(null).
 */
function twoPeople(review: Record<string, unknown>, pass: boolean) {
  if (review.needsTwoPeople === undefined) return false;
  return review.needsTwoPeople === true &&
    pass &&
    review.outcome === undefined &&
    review.waitsForSecond === undefined
    ? true
    : null;
}
/** 앞선 의견을 볼 수 없는 사람의 불합격 카드에 언제나 붙는 안내. 불합격이 아닌 판정과 함께 오면 믿지 않는다(null). */
function passMayWait(review: Record<string, unknown>, reject: boolean) {
  if (review.reviewIfPassWaits === undefined) return false;
  return review.reviewIfPassWaits === true && reject ? true : null;
}
const passForTwo = (current: string, disputed: boolean) => [
  D.opinion('합격'),
  D.recorded(current),
  ...(disputed ? [D.disagreementRecorded] : []),
  D.twoPeople,
];

/**
 * 두 사람의 의견이 다른 사진과 라인 기록. 검토 화면의 문장을 그대로 쓴다: 되돌아온 사진이라는 사실은 누구에게나,
 * 두 의견은 이견을 정리할 담당자에게만 서버가 보낸다. 읽을 수 없으면 카드를 믿지 않는다(null).
 */
function twoOpinions(review: Record<string, unknown>) {
  const { returnedForDisagreement: returned, opinions } = review;
  if (returned !== undefined && returned !== true) return null;
  const lines: string[] = returned ? [RF.returned] : [];
  if (opinions === undefined) return lines;
  if (!opinions || typeof opinions !== 'object') return null;
  const { standing, opinion } = opinions as Record<string, unknown>;
  const kept = asVerdict(standing);
  const other = asVerdict(opinion);
  if (!kept || (opinion !== null && !other)) return null;
  return [...lines, other ? I.settle.both(kept, other) : I.settle.one(kept)];
}

/** 되돌리기가 두 번째 사람 본인의 답만 되돌리면 그 답. 다른 값이거나 기록될 말과 맞지 않으면 null이다. */
function ownAnswer(review: Record<string, unknown>) {
  const { takesBack, recordedAs, previous, waitsForSecond } = review;
  if (takesBack === undefined) return undefined;
  if (recordedAs !== 'undo' || waitsForSecond !== undefined) return null;
  if (takesBack === 'agreement') return previous === null ? null : takesBack;
  return takesBack === 'opinion' && previous === null ? takesBack : null;
}

function regionChange(target: ApprovalItem['target'], review: Record<string, unknown>) {
  const value = review.region;
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const { imageSize, points, count, inherited, previous, evidenceHash, endsPass } = value as Record<
    string,
    unknown
  >;
  const index = target.index;
  const before = previous === null ? carry.stateNone : regionState(previous);
  const after = regionState(target.decision);
  if (
    !integer(index) ||
    !integer(count, 1) ||
    index >= count ||
    !before ||
    !after ||
    before === after ||
    typeof inherited !== 'boolean' ||
    typeof endsPass !== 'boolean' ||
    (endsPass && target.decision !== 'confirm') ||
    !hash(evidenceHash) ||
    evidenceHash !== target.evidenceHash ||
    !Array.isArray(imageSize) ||
    imageSize.length !== 2 ||
    !imageSize.every((n) => integer(n, 1)) ||
    !Array.isArray(points) ||
    points.length !== 4 ||
    !points.every(
      (point) =>
        Array.isArray(point) &&
        point.length === 2 &&
        point.every((n) => typeof n === 'number' && Number.isFinite(n)),
    )
  )
    return null;
  const [width, height] = imageSize as [number, number];
  const corners = points as [number, number][];
  const xs = corners.map((point) => point[0]);
  const ys = corners.map((point) => point[1]);
  const x = Math.max(0, Math.min(...xs)),
    y = Math.max(0, Math.min(...ys));
  const w = Math.min(width, Math.max(...xs)) - x,
    h = Math.min(height, Math.max(...ys)) - y;
  const area = corners.reduce((a, [x0, y0], i) => {
    const [x1, y1] = corners[(i + 1) % 4]!;
    return a + x0 * y1 - y0 * x1;
  }, 0);
  if (!(w > 0 && h > 0) || !Number.isFinite(area) || area === 0) return null;
  const title = carry.regionLine(index + 1) + ' / ' + num(count);
  const padding = Math.max(w, h) * 0.2;
  return {
    lines: [
      title + ' · ' + before + ' → ' + after,
      ...(inherited ? [D.inherited] : []),
      endsPass ? D.regionEndsPass : D.regionOnly,
    ],
    mark: {
      width,
      height,
      title,
      points: corners.map((point) => point.join(',')).join(' '),
      zoom: [x - padding, y - padding, w + padding * 2, h + padding * 2].join(' '),
    },
  };
}

function fromLine(target: ApprovalItem['target'], review: Record<string, unknown>, base: string) {
  const { decision_id: id, verdict, revision } = target;
  const { previous, initial, imageAvailable, recordedAt } = review;
  const machine = initial === 'REVIEW' ? '재검' : asVerdict(initial);
  // 지금 기록의 판정이다. 앞서 낸 사람의 의견(previous)과 다를 수 있다.
  const current = review.standing === 'REVIEW' ? '재검' : asVerdict(review.standing);
  const opinion = asVerdict(verdict);
  const forTwo = twoPeople(review, verdict === 'OK');
  const { partId, lineAnswer } = review;
  const told = lineAnswer === null ? lineReview.noPhoto.unknown : asCurrent(lineAnswer);
  const differ = twoOpinions(review);
  const after = verdict === null || forTwo ? machine : opinion && outcomeOf(review, asVerdict);
  const stamp = typeof recordedAt === 'string' ? formatEventTime(recordedAt, true) : null;
  if (
    !runId(id) ||
    !integer(revision) ||
    revision !== review.revision ||
    !stamp ||
    !machine ||
    !current ||
    (previous !== null && !asVerdict(previous)) ||
    !after ||
    !told ||
    !differ ||
    (partId !== null && !readable(partId)) ||
    forTwo === null ||
    previous === verdict ||
    (previous !== null && revision === 0) ||
    review.mode !== 'line' ||
    !readable(review.photoName)
  )
    return null;
  // 다른 사람의 판정은 되돌리지 않는다: 그 판정에 대한 다른 의견으로 기록되며 재검이 된다.
  // 다른 사람의 불합격이 있는데 합격을 누른 경우도 같다.
  const disputed = review.recordedAs === 'disagreement';
  const waits = review.waitsForSecond === true;
  if (
    !validWait(review.waitsForSecond) ||
    (opinion !== null && waits) ||
    (review.recordedAs !== undefined &&
      (verdict === 'NG' ||
        !recordedAs(review.recordedAs) ||
        (verdict === 'OK' && review.recordedAs === 'undo')))
  )
    return null;
  const lines = [
    '라인 검사',
    lineReview.part(partId ?? lineReview.noPhoto.unknown),
    stamp,
    ...differ,
    ...(forTwo
      ? passForTwo(current, disputed)
      : disputed
        ? [D.disagreement(current, '재검')]
        : opinion
          ? [D.opinion(opinion), D.outcome(current, after)]
          : [
              waits
                ? D.undo(current, D.waiting)
                : current === after
                  ? D.sameUndo(machine)
                  : D.undo(current, after),
            ]),
  ];
  if (disputed && !forTwo) lines.push(verdict === null ? D.disagreementNote : D.disagreementPass);
  if (waits) lines.push(D.undoWaits);
  if (previous !== null && verdict !== null) lines.push('최초 판정 · ' + machine);
  if (verdict === null && initial === 'OK' && !disputed && !waits) lines.push(D.undoPass);
  if (verdict === 'OK') lines.push(D.pass);
  if (review.recordedVerdict === 'OK') lines.push(I.recordedVerdict('합격'));
  lines.push(lineReview.noPhoto.automatic + ' · ' + told, lineReview.notice);
  if (!imageAvailable) lines.push(D.noImage);
  const verification: Verification = {
    photo: review.photoName,
    url: imageAvailable ? base + '/line-decisions/' + id + '/photo' : null,
    confirm: imageAvailable ? D.verify : D.verifyOriginal,
  };
  return { lines, verification };
}

/** 사람이 확인할 결정은 서버에서 읽은 기록과 실행 요청이 일치할 때만 제시한다. */
export function decisionChange(item: ApprovalItem) {
  const { tool, target } = item;
  const {
    project_id: project,
    review,
    jid,
    pid,
    decision,
    closureReason,
    revision,
    policyRevision,
  } = target;
  if (
    !identifier(project) ||
    !review ||
    !readable(review.photoName) ||
    !identifier(review.modelId) ||
    !modelNumber(review.modelId) ||
    typeof review.imageAvailable !== 'boolean' ||
    !integer(review.revision) ||
    !(
      hash(target.recordDigest) ||
      (target.recordDigest === null && review.processingFailed === true && !review.imageAvailable)
    )
  )
    return null;
  const base = '/api/v2/projects/' + encodeURIComponent(project);
  const name = review.photoName;
  if (tool === 'confirm_line') {
    const line = fromLine(target, review, base);
    return line ? { ...line, lines: [name, ...line.lines, ...unnamedModel(target)] } : null;
  }
  const {
    mode,
    previous,
    initial,
    initialClass,
    trial,
    watch,
    needsReview,
    processingFailed: failed,
    reviewAfterUndo,
    inherited,
    recordedVerdict,
  } = review;
  if (
    !runId(jid) ||
    !integer(pid, 1) ||
    !hash(review.policyRevision) ||
    (mode !== 'sorting' && mode !== 'inspection') ||
    ![initialClass, failed, trial, watch, needsReview, inherited, reviewAfterUndo].every(
      (v) => typeof v === 'boolean',
    ) ||
    failed === review.imageAvailable ||
    (initialClass && mode !== 'sorting') ||
    (failed && initial !== 'REVIEW') ||
    (previous !== null && review.revision === 0) ||
    (recordedVerdict !== undefined &&
      (recordedVerdict !== 'OK' ||
        tool !== 'review_inspection' ||
        mode !== 'inspection' ||
        (previous ?? initial) !== 'REVIEW')) ||
    (previous === 'REVIEW' && recordedVerdict === undefined)
  )
    return null;
  const sorting = mode === 'sorting' && !failed;
  const machine = initialClass ? label(initial) : asCurrent(initial);
  const human = previous === null ? null : sorting ? label(previous) : asCurrent(previous);
  const differ = twoOpinions(review);
  if (!machine || (previous !== null && !human) || !differ) return null;
  const current = needsReview ? '재검토 필요' : (human ?? machine);
  const lines = [
    name,
    (cardName(item, jid) ?? L.unnamed.run) + ' · 사진 ' + num(pid),
    ...unnamedModel(target),
    ...differ,
  ];
  const verification: Verification = {
    photo: name,
    opinion: opinionLine(review.modelOpinion, sorting),
    url: failed ? null : base + '/inspections/' + jid + '/photos/' + pid + '/image?size=2048',
    confirm: failed ? D.verifyOriginal : D.verify,
  };
  if (tool === 'review_region') {
    const region = regionChange(target, review);
    if (!region || failed) return null;
    lines.push(...region.lines);
    verification.mark = region.mark;
    verification.confirm = D.verifyRegion;
  } else {
    const version = revision === review.revision && policyRevision === review.policyRevision;
    const waits = review.waitsForSecond === true;
    if (!validWait(review.waitsForSecond)) return null;
    if (tool === 'undo_inspection') {
      const own = ownAnswer(review);
      if (!version || !(human || own === 'opinion') || !integer(revision, 1)) return null;
      if (review.recordedAs !== undefined && !recordedAs(review.recordedAs)) return null;
      if (own === null) return null;
      if (own) {
        // 두 번째 사람이 본인의 답을 되돌린다: 다른 사람의 판정은 그대로 남는다.
        const recheck = own === 'agreement' ? D.waiting : '재검';
        lines.push(D.ownUndo.change(own, human ?? '재검', reviewAfterUndo ? recheck : machine));
        lines.push(D.ownUndo[own]);
        if (own === 'opinion' && reviewAfterUndo) lines.push(D.ownUndo.recheck);
      } else if (!human) {
        return null;
      } else if (review.recordedAs === 'disagreement') {
        // 다른 사람의 확정은 되돌리지 않는다: 다른 의견으로 기록되고 사진은 재검 대기가 된다.
        lines.push(D.disagreement(human, '재검토 필요'), D.disagreementNote);
      } else if (waits) {
        // 되살아나는 합격은 두 번째 사람이 확인할 때까지 합격이 아니다.
        lines.push(D.undo(human, D.waiting), D.undoWaits);
      } else {
        const restored = reviewAfterUndo ? '재검토 필요' : machine;
        lines.push(human === restored ? D.sameUndo(machine) : D.undo(human, restored));
        if (!reviewAfterUndo && !initialClass && initial === 'OK') lines.push(D.undoPass);
      }
    } else if (tool === 'review_inspection') {
      if (
        typeof target.override !== 'boolean' ||
        !(version || (!target.override && revision === null && policyRevision === null)) ||
        (!target.override &&
          !needsReview &&
          !inherited &&
          (initial !== 'REVIEW' || initialClass || human))
      )
        return null;
      const opinion = sorting ? label(decision) : asVerdict(decision);
      const forTwo = twoPeople(review, decision === 'OK' && !sorting && !failed);
      const mayWait = passMayWait(review, decision === 'NG' && !sorting && !failed);
      const after = forTwo ? current : opinion && outcomeOf(review, sorting ? label : asVerdict);
      if (!opinion || !after || forTwo === null || mayWait === null || waits) return null;
      if (failed) {
        if (decision !== 'NG' || !readable(closureReason) || target.override) return null;
        lines.push('불합격으로 마감 · ' + current + ' → ' + after, '마감 사유 · ' + closureReason);
      } else {
        if (closureReason !== null) return null;
        const disputed = review.recordedAs === 'disagreement';
        if (review.recordedAs !== undefined && (!disputed || sorting || decision !== 'OK'))
          return null;
        lines.push(
          ...(forTwo
            ? passForTwo(current, disputed)
            : disputed
              ? [D.disagreement(current, '재검토 필요'), D.disagreementPass]
              : [D.opinion(opinion), D.outcome(current, after)]),
        );
        if (mayWait) lines.push(D.passMayWait);
        if (!sorting && decision === 'OK') lines.push(D.pass);
      }
    } else return null;
    if (inherited) lines.push(D.inherited);
    if (failed) lines.push(D.failed);
    if (recordedVerdict) lines.push(I.recordedVerdict(asVerdict(recordedVerdict)!));
    else if (!review.takesBack && (needsReview || (human && tool !== 'undo_inspection')))
      lines.push('최초 판정 · ' + machine);
  }
  if (trial) lines.push(D.trial);
  return { lines, verification };
}
