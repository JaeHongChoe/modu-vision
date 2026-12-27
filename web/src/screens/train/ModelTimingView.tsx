import {
  ApiError,
  useHasTrainingInsight,
  useMeasureModelTiming,
  useModelTiming,
  type ModelTiming,
  type Project,
} from '../../api';
import type { InspectionTime } from '../../api/generated';
import { sfTrain as SF } from '../../messages.sfTrain';
import { Button } from '../../components/Button';
import { useToast } from '../../components/Toast';
import { formatDateTime } from '../../domain/format';
import { timing as T } from '../../messages.timing';
import { lineResponse as L } from '../../messages.lineResponse';
import { LineResponseLink } from '../operation/LineResponseScreen';
import '../../styles/curves.css';

/** 작업 권한(학습·모델 지정)이 있는 사람만 다시 잰다 */
export const canMeasure = (project: Pick<Project, 'access'>) =>
  !project.access || project.access.actions.includes('operate');

/** 모델 목록 한 칸: 중앙값과 잰 조건(장치·사진 크기). 잰 적이 없으면 "측정 전" */
export function TimingCell({
  timing,
  measuring = false,
  archived = false,
}: {
  timing: ModelTiming | null | undefined;
  measuring?: boolean;
  archived?: boolean;
}) {
  if (!timing) return <span className="small muted">{measuring ? T.measuring : T.none}</span>;
  return (
    <span className="timing-cell" data-testid={archived ? 'archived-timing-cell' : 'timing-cell'}>
      <span className="timing-value">{T.ms(timing.medianMs)}</span>
      <span className="small muted">{T.sample(timing)}</span>
      <span className="timing-condition" title={T.device(timing.device)}>
        {T.condition(timing)}
      </span>
    </span>
  );
}

const seconds = (value: number) =>
  value < 0.001
    ? '0.001초 미만'
    : `${value.toLocaleString('ko-KR', { maximumFractionDigits: 3 })}초`;

/** 잰 기록의 모든 조건 */
export function TimingFacts({
  timing,
  recent,
}: {
  timing: ModelTiming;
  recent?: InspectionTime[];
}) {
  return (
    <>
      <dl className="timing-facts">
        <dt>{T.median}</dt>
        <dd>
          <b>{T.ms(timing.medianMs)}</b> <span className="small muted">{SF.leftOut}</span>
        </dd>
        {!!recent?.length && (
          <>
            <dt>최근 검사</dt>
            <dd>
              {recent.map((run, i) => (
                <div key={i}>
                  {run.trial ? '비운영 검사' : '운영 검사'} · 사진{' '}
                  {run.photos.toLocaleString('ko-KR')}장 · 접수부터 완료까지 {seconds(run.seconds)}{' '}
                  · 한 장 평균 {seconds(run.secondsPerPhoto)}
                </div>
              ))}
            </dd>
          </>
        )}
        <dt>{T.p95}</dt>
        <dd>
          {T.ms(timing.p95Ms)} <span className="small muted">{T.p95Hint}</span>
        </dd>
        <dt>{T.spread}</dt>
        <dd>
          {T.ms(timing.minMs)} ~ {T.ms(timing.maxMs)}
        </dd>
        <dt>{T.deviceLabel}</dt>
        <dd>{T.device(timing.device)}</dd>
        <dt>{T.photoLabel}</dt>
        <dd>{T.photo(timing)}</dd>
        {timing.inputSize && timing.inputSize.length > 0 && (
          <>
            <dt>{T.inputSize}</dt>
            <dd>{T.inputValue(timing.inputSize)}</dd>
          </>
        )}
        <dt>{T.photos}</dt>
        <dd>{T.photosValue(timing.photos, timing.warmup)}</dd>
        {timing.runtime && (
          <>
            <dt>{T.runtime}</dt>
            <dd>
              {timing.runtime} · {timing.device.provider}
            </dd>
          </>
        )}
        {timing.serverLoad != null && (
          <>
            <dt>{T.serverLoad}</dt>
            <dd>{T.loadValue(timing.serverLoad)}</dd>
          </>
        )}
        <dt>{T.measuredAt}</dt>
        <dd>{formatDateTime(timing.measuredAt) ?? timing.measuredAt}</dd>
      </dl>
      <p className="small muted">
        {T.source[timing.source]} {T.scope} {T.otherDevice}
      </p>
    </>
  );
}

/**
 * 모델 하나의 처리 시간: 기록, 측정 중 표시, 다시 재기.
 * 서버가 이 기능을 모르면 아무것도 보이지 않는다.
 */
export function ModelTimingDetails({
  project,
  modelId,
  lead,
  level = 3,
}: {
  project: Pick<Project, 'id' | 'access'>;
  modelId: string;
  lead?: string;
  /** 제목 단계 (패키지 화면의 칸 제목은 h2) */
  level?: 2 | 3;
}) {
  const insight = useHasTrainingInsight();
  const status = useModelTiming(project.id, modelId);
  const measure = useMeasureModelTiming(project.id);
  const toast = useToast();
  if (!insight) return null;
  const data = status.data;
  const busy = measure.isPending || Boolean(data?.measuring);
  const Heading = level === 2 ? 'h2' : 'h3';
  return (
    <section className="stack-sm" aria-labelledby={`timing-${modelId}`} data-testid="model-timing">
      <Heading id={`timing-${modelId}`}>{T.title}</Heading>
      {lead && data?.timing && <p className="small muted">{lead}</p>}
      {status.isError && <p className="small form-error">{T.loadFailed}</p>}
      {data?.timing ? (
        <>
          <TimingFacts timing={data.timing} recent={data.recentInspections} />
          <p className="small muted">
            {L.fromModel} <LineResponseLink projectId={project.id} />
          </p>
        </>
      ) : data && !busy ? (
        <p className="small muted">
          {data.reason === 'not_supported'
            ? T.notSupported
            : data.reason === 'no_photos'
              ? T.noPhotos
              : T.none}
        </p>
      ) : null}
      {busy && (
        <p className="small" role="status">
          {T.measuringNote}
        </p>
      )}
      {data?.measurable && canMeasure(project) && (
        <div className="row">
          <Button
            size="sm"
            disabled={busy}
            aria-busy={measure.isPending}
            onClick={() =>
              measure.mutate(modelId, {
                onSuccess: () => toast(data.timing ? T.measured : T.measuredFirst),
                onError: (e) => toast(e instanceof ApiError ? e.message : T.measureFailed),
              })
            }
          >
            {busy ? T.measuring : data.timing ? T.remeasure : T.measure}
          </Button>
          <span className="small muted">{T.measureHelp}</span>
        </div>
      )}
    </section>
  );
}
