import { useLayoutEffect, useRef, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useApi, useModels, type Project } from '../../api';
import type { ModelUse, RoutingForecast } from '../../api/generated';
import { useRelease } from '../../api/release';
import { useRoutingForecast } from '../../api/routingForecast';
import { EvaluationMisses } from '../../components/EvaluationMisses';
import { PassNote } from '../../components/ReleaseNote';
import { StandingPill, useStandingInput } from '../../components/ModelStanding';
import { pretrainingFirst, type PretrainedState } from '../../domain/denseReading';
import { neverOpens } from '../../domain/nextStep';
import { decisionVerdict, type DecisionVerdict } from '../../domain/resultDecision';
import { canTrain } from '../../domain/resumeStep';
import { resultBasis } from '../../domain/resultBasis';
import { adviceOf, forbidsAgain, judgedAgain, statementOf } from '../../domain/resultUse';
import { LIMITED_WORD, modelStanding, TONE } from '../../domain/modelStanding';
import { standingOf, STANDINGS, type Standing } from '../../domain/standing';
import { missCounts as C } from '../../messages';
import {
  labelChanged,
  labelChangedRead,
  labelRequired,
  labelRequiredRead,
} from '../../messages.evalcharts';
import { routingHold } from '../../messages.evidence';
import { operation } from '../../messages.operation';
import { record } from '../../messages.record';
import { region } from '../../messages.region';
import { result2 as M } from '../../messages.result2';
import { weak as W } from '../../messages.weak';
import { operatingStopped } from '../operation/FilesChangedNotice';
import { operatePath } from '../operation/paths';
import { LaterMisses } from './ModelUse';
import { storedMet } from './useResultBasis';

const D = M.decision;

/** 저장한 평가의 놓친 불량. 서버의 판단(ModelUse)이 없을 때만 큰 글자가 된다 */
export interface Missed {
  missed?: number | undefined;
  defects?: number | null | undefined;
  /** 옛 검출·분할 결과만 위치 수(곳, 개)를 센다 */
  unit?: '장' | '곳' | '개';
  /** 위치를 찾지 못한 불량 사진: 놓친 불량과 다른 수 */
  locations?: number | null | undefined;
}

/**
 * 결과 화면의 첫 카드와 표: 이 모델을 쓸 수 있는가, 무엇을 놓치는가, 다음에 무엇을 하는가.
 * 모든 유형의 결과와 검사자·조회자의 결과가 함께 쓴다. 다른 수치는 모두 아래에 있다.
 */
export function DecisionStrip({
  project,
  verdict,
  holdReason,
  missed,
  headline: own,
  summary,
  basis,
  errorsLink,
  pretrained,
  pretraining,
  boxLimit,
  trialOnly,
  outdated,
  passCard = false,
  actions,
}: {
  project: Project;
  verdict: DecisionVerdict;
  /** 화면이 이미 아는 보류의 까닭. 예상량이 아직 오지 않았거나 받지 못해도 다른 까닭을 말하지 않는다 */
  holdReason?: string | null | undefined;
  missed: Missed | null;
  /** 합격과 불합격을 가르지 않는 모델(종류 분류)의 결론. 있으면 판단과 표를 두지 않는다 */
  headline?: string | undefined;
  /** 분모와 과검출까지 말하는 저장된 평가의 한 문장. 표를 만들 수 없는 이전 결과에만 준다 */
  summary?: string | undefined;
  /** 어느 사진으로 센 수인가 */
  basis?: string | null | undefined;
  /** 놓친 불량 사진의 자리 */
  errorsLink?: string | undefined;
  /** 승인된 사전 학습 파일 없이 학습해 지정할 수 없는 모델: 이유를 불량을 찾는 비율이 아니라 그 사실로 말한다 */
  pretrained?: boolean | undefined;
  pretraining?: PretrainedState | null | undefined;
  boxLimit?: boolean | undefined;
  trialOnly?: boolean | undefined;
  /** 저장한 평가가 지금의 기준과 달라 표가 나오지 않는다는 것을 예상량보다 먼저 안다 */
  outdated?: boolean | undefined;
  /** 바로 아래에 자동 합격 카드가 있다. 이번 버전의 자동 합격에 관한 문장은 그 카드가 한 번 말한다 (R685) */
  passCard?: boolean;
  /** 다음 할 일의 단추 */
  actions?: ReactNode;
}) {
  const { automaticPass } = useRelease();
  const modelId = project.activeModelId ?? project.latestModelId ?? null;
  const query = useRoutingForecast(project.id, own ? null : modelId);
  const forecast = query.isError ? null : query.data;
  const stopped = operatingStopped(project);
  // 제목, 안내, 목록과 같은 입력에서 나온 상태. 카드는 운영 여부가 아니라 모델을 말하므로 그 말만 뺀다 (V44).
  const listed = useModels(project.id).data?.items.find((item) => item.id === modelId);
  const place = useStandingInput({ project, modelId, item: listed, operating: false });
  const reason = forecast ? forecast.holdReason : holdReason;
  const trains = canTrain(project);
  const labelNotice =
    project.normalLabelRequired || reason === 'normal_label_required'
      ? trains
        ? labelRequired
        : labelRequiredRead
      : reason === 'normal_label_changed'
        ? trains
          ? labelChanged
          : labelChangedRead
        : reason === 'label_added_after_training'
          ? routingHold(reason)
          : null;
  const checking = !own && (query.isFetching || query.isError);
  const measured = forecast?.regionEvaluation;
  const orientation = forecast?.evaluationOrientation;
  const judged = own || checking || stopped ? null : adviceOf(project, forecast);
  // 다른 파일로 한 평가이면 그 평가에서 읽은 위치와 학습 기록의 제한도 지금 모델의 것이 아니다.
  const outside = judged?.step === 'evaluate';
  const regionHeld = !!(forecast?.regionMismatch || forecast?.regionHold);
  const banned = judged?.code === 'not_usable';
  /** 저장한 평가나 학습 기록만으로 이미 아는 금지. 비운영 검사만 되는 모델은 금지가 아니라 제한이다 */
  const barred = !outside && verdict === 'improve' && !trialOnly;
  const { standing } = standingOf({
    forbidden: banned || barred,
    held: labelNotice || (!judged && (orientation || regionHeld)),
    limited: !outside && trialOnly,
    warned: judged && judged.code !== 'usable',
  });
  const limited = standing === 'limited';
  // 서버의 판단이 가장 무거운 말일 때만 카드가 그 문장으로 말한다.
  const use = (standing === 'forbidden' ? banned : standing !== 'held' && !limited) ? judged : null;
  const changed = checking || (regionHeld && !use);
  if (use)
    verdict = decisionVerdict({
      modelUse: use,
      forbidden: banned,
      held: forecast?.held ?? true,
      missed: use.missed ?? undefined,
    });
  else if (standing === 'held' && (trialOnly || verdict === 'ready')) verdict = 'held';
  const said = use && statementOf(use);
  const designates = project.access?.canDesignate ?? !project.access;
  const replacing =
    !trains && use?.code === 'not_usable' && !!project.activeModelId && forecast?.held !== false;
  // 아직 읽지 못한 답이 금지일 수 있다. 이미 아는 금지만 그보다 먼저 말한다.
  const unsure = checking && !barred;
  const known = !changed && !orientation && missed?.missed !== undefined && missed.defects !== 0;

  let badge: string = said ? use!.name : unsure ? D.checkingBadge : D.badge[verdict];
  // 카드의 색도 목록과 같은 표에서 나온다. 걸리는 것이 있으면 저장한 평가가 좋아도 초록이 아니다 (V30).
  let shown: Standing =
    own || (unsure && !stopped)
      ? 'warned'
      : stopped
        ? 'forbidden'
        : standing !== 'clear'
          ? standing
          : verdict === 'ready' || use
            ? 'clear'
            : verdict === 'improve'
              ? 'forbidden'
              : verdict === 'held'
                ? 'held'
                : 'warned';
  // 다른 자리의 상태가 카드가 아는 것보다 가볍지 않으면 낱말과 색은 그 상태의 것이다.
  const elsewhere = modelStanding(place);
  const rank = (standing: Standing) =>
    standing === 'clear' ? STANDINGS.length : STANDINGS.indexOf(standing);
  if (!own && !stopped && elsewhere.standing !== 'clear') {
    if (rank(elsewhere.standing) <= rank(shown)) {
      badge = elsewhere.word;
      shown = elsewhere.standing;
    }
  }
  let headline = said?.headline ?? `${D.verdict[verdict]}.`;
  let lines: (string | null | undefined | false)[] = said
    ? replacing
      ? [said.rest, D.replacing]
      : [said.rest, trains && use!.action]
    : [];
  // 금지 옆에 함께 두는 안내. 놓친 불량 때문인 보류는 금지와 같은 사실이라 되풀이하지 않는다.
  const beside = [
    labelNotice,
    regionHeld && !judgedAgain(forecast) && regionSaid(forecast!),
    !judged && orientation && !measured && `${record.reevaluateFirst(orientation)}.`,
  ];
  const nextStart =
    trains && pretraining && pretraining !== 'used' ? nextTraining(pretraining) : null;
  if (said && banned) lines.push(nextStart, ...beside);
  if (own) {
    headline = own;
    badge = operation.sorting.title;
  } else if (stopped) {
    headline = operation.filesChanged.short;
  } else if (unsure) {
    headline = query.isError ? region.status.failed : region.status.loading;
    lines = [
      query.isError && region.status.checkArea,
      neverOpens(reason) && D.verdictWhyNeverOpens,
      labelNotice,
    ];
  } else if (!said) {
    if (limited) {
      badge = LIMITED_WORD;
      headline = `${D.trialOnly}.`;
      // 지정할 수 있는 사람에게는 오른쪽의 지정 안내가 까닭과 할 일을 말한다
      lines = [D.trialScope, !(actions && designates) && nextStart];
    } else if (standing === 'forbidden') {
      if (known) headline = D.missed(missed!.defects, missed!.missed!, missed!.unit);
      lines = [
        known && `${D.verdict.improve}.`,
        boxLimit
          ? D.verdictWhyBoxLimit
          : pretrained
            ? pretraining === 'approval_missing'
              ? W.approvalMissing
              : pretraining === 'unsupported'
                ? W.unsupported
                : D.verdictWhyPretrained
            : D.verdictWhy.improve,
        nextStart,
        ...beside,
      ];
    } else if (orientation && !measured) {
      headline = `${record.reevaluateFirst(orientation)}.`;
      lines = [record.reevaluateWhy(orientation, !trains)];
    } else if (forecast && regionHeld) {
      if (measured?.missed != null)
        headline = D.missed(measured.defectPhotos ?? null, measured.missed);
      lines = [
        regionSaid(forecast),
        measured ? region.status.evaluation(measured) : region.status.notMeasured,
      ];
    } else {
      if (known) headline = D.missed(missed!.defects, missed!.missed!, missed!.unit);
      const unknown = !missed || missed.missed === undefined || missed.defects === 0;
      lines = [
        labelNotice,
        !labelNotice && verdict === 'caution' && unknown && D.noDefects,
        !labelNotice &&
          (verdict === 'held'
            ? neverOpens(reason)
              ? D.verdictWhyNeverOpens
              : automaticPass && D.verdictWhy.held
            : verdict === 'caution' &&
              trains &&
              designates &&
              !project.activeModelId &&
              D.verdictWhy.caution),
      ];
    }
  }
  // 보류 옆에는 사용 범위의 제한도 함께 둔다.
  if (standing === 'held' && trialOnly) lines.push(`${D.trialOnly}.`);
  const text = lines.filter(Boolean).join(' ');
  // 다시 평가한 모델의 판단 옆에는 처음 평가의 위치를 붙이지 않고, 처음 평가의 수는 그 이름으로 남긴다.
  const again = judgedAgain(forecast) || forbidsAgain(forecast);
  const locations = !again && (use || !changed) ? missed?.locations : null;
  const cells = use?.cells;
  // 표의 제목은 서버가 센 묶음과 장수를 따른다. 시험이 깨끗해도 검증에서 놓치면 서버는 검증 사진의 표를 준다.
  if (use?.split && use.total != null)
    basis = resultBasis(
      {
        split: use.split,
        total: use.total,
        classification: project.task === 'goodbad' || project.task === 'kinds',
      },
      storedMet(forecast, modelId, use.split),
    );
  else if (cells) basis = null;
  // 다시 읽는 동안과 읽지 못한 뒤에는 앞의 높이를 지킨다: 아래에서 누르려던 단추가 움직이지 않는다.
  const box = useRef<HTMLElement>(null);
  const height = useRef(0);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const waiting = query.isFetching || query.isError;
    el.style.minHeight = waiting && height.current ? `${height.current}px` : '';
    if (!waiting || !height.current) height.current = el.getBoundingClientRect().height;
  });
  // 처음 읽을 때는 나올 것의 자리만 둔다. 표가 나오지 않을 결과에는 표의 자리도 두지 않는다.
  const noTable = outdated || holdReason?.startsWith('inspection_region_');
  return (
    <section
      ref={box}
      className="decision"
      aria-labelledby="operating-preparation"
      aria-busy={query.isFetching || undefined}
      data-testid="decision-strip"
    >
      <div className={`use-card usebar is-${TONE[shown]}`} data-figure="use">
        <div className="use-copy">
          <div className="use-head">
            <h2 id="operating-preparation" tabIndex={-1}>
              {D.use}
            </h2>
            {/* 판정을 멈춘 모델의 표시는 제목 옆에 있다. 카드는 까닭을 말한다. */}
            {!stopped && <StandingPill standing={shown} word={badge} />}
          </div>
          <strong
            className="decision-verdict"
            data-figure="miss"
            data-model-use={use?.code}
            data-verdict={verdict}
          >
            {headline}
          </strong>
          {text && <p className="decision-sub">{text}</p>}
          {!passCard && !own && !stopped && !unsure && !limited && standing !== 'forbidden' && (
            <PassNote className="decision-sub" said={text} />
          )}
        </div>
        {actions}
      </div>
      {!own && (cells || (query.isFetching && !noTable)) && (
        <UseTable cells={cells ?? null} use={use} basis={basis} errorsLink={errorsLink} />
      )}
      {!own && (
        <div className="use-notes small">
          {query.isFetching && <span aria-hidden="true">&nbsp;</span>}
          {summary && !use && !changed && !orientation && (
            <span data-testid="stored-summary">{summary}</span>
          )}
          {basis && !cells && !query.isFetching && <span>{basis}</span>}
          {use && !cells && errorsLink && !!use.missed && (
            <a className="link" href={errorsLink}>
              {D.openMissed}
            </a>
          )}
          {use && <MissBound project={project} use={use} />}
          {locations != null && locations > 0 && (
            <span className="warn-text" data-figure="locations" title={C.locationsNote}>
              {C.locationsPhotos(locations)}
            </span>
          )}
          {use && forecast && project.activeModelId === forecast.modelId && (
            <LaterMisses projectId={project.id} forecast={forecast} />
          )}
          {!checking && measured && modelId && (
            <EvaluationMisses
              projectId={project.id}
              modelId={modelId}
              evaluationId={measured.evaluationId}
              total={measured.missed}
            />
          )}
          {!checking && (changed || again || orientation) && missed?.missed !== undefined && (
            <span>
              {orientation && !changed && !again
                ? record.earlierRecord
                : region.status.originalScope(forecast)}{' '}
              · {D.missed(missed.defects, missed.missed, missed.unit)}
            </span>
          )}
        </div>
      )}
    </section>
  );
}

/** 검사 영역의 안내 한 문장 */
const regionSaid = ({ regionHold, regionMismatch, regionEvaluation }: RoutingForecast) =>
  regionHold === 'inspection_region_hidden'
    ? region.status.hold[regionHold]
    : regionHold === 'inspection_region_normal_changed'
      ? region.status.normalChanged
      : regionMismatch
        ? region.status.changed
        : regionEvaluation
          ? region.status.checkReassessment
          : regionHold && region.status.hold[regionHold];

/** 다시 학습하기 전에 할 일. 무엇이 먼저인지는 다음 할 일과 같은 표(pretrainingFirst)가 정하고 여기서는 카드의 말만 고른다 */
const nextTraining = (state: PretrainedState) => {
  const step = pretrainingFirst(state, true);
  return !step
    ? W.supportedAlternative
    : step === 'pretrainedServer'
      ? D.afterSettings
      : step === 'pretrainedFile'
        ? W.next.pretrainedOff
        : W.next[step];
};

/** 평가 사진 전부를 한 번씩 센 표. 수가 하나라도 없거나 합계가 맞지 않으면 서버가 표를 주지 않는다. */
function UseTable({
  cells,
  use,
  basis,
  errorsLink,
}: {
  basis?: string | null | undefined;
  /** null이면 아직 읽는 중이다: 자리만 둔다 */
  cells: NonNullable<ModelUse['cells']> | null;
  use?: ModelUse | null | undefined;
  errorsLink?: string | undefined;
}) {
  const T = D.table;
  const called = use?.noPassLine;
  const cell = (count: number | undefined, tag?: string, bad = false, href?: string) => (
    <td className={`num${count && bad ? ' is-bad' : ''}`}>
      {/* 읽는 순서는 수가 먼저, 보이는 자리는 낱말이 왼쪽이다: 수의 끝이 한 줄에 맞는다 */}
      <span className="use-num">
        {count === undefined ? '–' : count.toLocaleString('ko-KR')}
        {!!count && tag && (
          <small className="use-tag">
            {href ? (
              <a className="link" href={href} aria-label={D.openMissed}>
                {tag}
              </a>
            ) : (
              tag
            )}
          </small>
        )}
      </span>
    </td>
  );
  return (
    <div className="table-scroll">
      <table className="data-table use-table">
        <caption className="small">
          {T.caption}
          {basis && <span className="use-basis"> · {basis}</span>}
        </caption>
        <thead>
          <tr>
            <th scope="col">{T.truth}</th>
            <th scope="col" className="num">
              {called ? T.called : T.passed}
            </th>
            <th scope="col" className="num">
              {T.review}
            </th>
            <th scope="col" className="num">
              {T.rejected}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr data-row="defect">
            <th scope="row">{cells ? T.defect(use!.defects ?? 0) : '불량'}</th>
            {cell(
              cells?.defectPassed,
              called ? errorsLink && T.openTag : T.missedTag,
              true,
              errorsLink,
            )}
            {cell(cells?.defectReview)}
            {cell(cells?.defectRejected, T.foundTag)}
          </tr>
          <tr data-row="good">
            <th scope="row">{cells ? T.good(use!.good ?? 0) : '양품'}</th>
            {cell(cells?.goodPassed)}
            {cell(cells?.goodReview)}
            {cell(cells?.goodRejected, T.overcallTag)}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function MissBound({ project, use }: { project: Project; use: ModelUse }) {
  const sheets = Boolean(useApi().evaluationSheets);
  // 상한은 무엇으로 세었는지와 함께만 쓴다. 이전 답에는 그 수가 없다: 그때는 서버의 문장을 그대로 쓴다.
  if (use.missUpper95 == null || use.missUnits == null)
    return use.bound ? <span>{use.bound}</span> : null;
  return (
    <span data-testid="miss-bound">
      <b>{D.bound(use.missUpper95.toLocaleString('ko-KR'))}</b> (
      {(use.missUnits === use.defects ? D.boundOnPhotos : D.boundOnParts)(use.missUnits)},{' '}
      {D.boundBasis}){' '}
      {sheets && (
        <Link className="link" to={operatePath(project.id, 'model/evaluation')}>
          품목 평가표
        </Link>
      )}
    </span>
  );
}
