import { useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation, useQuery } from '../../api/cacheWrite';
import { useNavigate } from 'react-router-dom';
import { ApiError, useApi } from '../../api';
import type { EvaluationStage } from '../../api/types';
import type { UnseenPreview, UnseenRequest, UnseenResult } from '../../api/generated';
import { Button } from '../../components/Button';
import { Fold } from '../../components/Fold';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { modelNumber } from '../../domain/modelNames';
import { record } from '../../messages.record';
import { conclusion } from '../../domain/unseen';
import { UnseenPhoto } from './UnseenPhoto';
import { operatePath } from '../operation/paths';

const skipped: Record<string, string> = {
  class_only: '종류만 지정',
  unconfirmed_marks: '위치 확인 미완료',
  incomplete_marks: '위치 기록 누락',
  masked_label: '가린 영역과 겹치는 불량 표시',
  box_limit: '모델 표시 수 한도 초과',
  learned: '학습·검증에 사용',
  duplicate: '중복',
  ambiguous: '양품·불량 구분 불가 또는 이름표 충돌',
  unlabelled: '이름표 미확정',
  unavailable: '원본 없음 또는 변경',
  processing_failed: '판정 실패',
};
const word = { OK: '합격', NG: '불합격', REVIEW: '재검' };

interface Props {
  projectId: string;
  models: string[];
  view: 'training' | 'dialog' | 'models';
  operating?: boolean;
  fallback?: ReactNode;
}

export function UnseenComparison(props: Props) {
  const api = useApi();
  return api.unseen ? (
    <Offer key={JSON.stringify([props.projectId, ...props.models])} {...props} />
  ) : (
    props.fallback
  );
}

function Offer({ projectId, models, view, operating, fallback }: Props) {
  const compact = view !== 'models';
  const api = useApi().unseen!;
  const cache = useQueryClient();
  const navigate = useNavigate();
  const [stage, setStage] = useState<EvaluationStage>('waiting');
  const key = ['unseen', projectId, ...[...models].sort()];
  const preview = useQuery({
    queryKey: key,
    queryFn: () => api.preview(projectId, models),
    staleTime: 0,
    gcTime: 0,
    retry: false,
    refetchOnMount: 'always',
  });
  function show() {
    navigate(
      operatePath(projectId, 'model') + '?compare=' + models.map(encodeURIComponent).join(','),
    );
  }
  const comparison = useMutation({
    mutationFn: (body: UnseenRequest) => api.compare(projectId, body, setStage),
    onSettled: () => cache.invalidateQueries({ queryKey: key }),
    onSuccess: () => {
      if (view === 'training') show();
    },
  });
  const cancel = useMutation({ mutationFn: (body: UnseenRequest) => api.stop(projectId, body) });
  if (comparison.isPending)
    return (
      <div role="status" className="row small">
        {stage === 'waiting' ? record.compare.waiting : record.compare.evaluating}
        <Button
          size="sm"
          disabled={cancel.isPending}
          onClick={() => cancel.mutate(comparison.variables)}
        >
          비교 중지
        </Button>
        {cancel.isError &&
          (cancel.error instanceof ApiError
            ? cancel.error.message
            : '중지 요청을 보내지 못했습니다.')}
      </div>
    );
  if (preview.isError)
    return (
      <div className={compact ? 'row small' : 'card pad row small'} data-testid="unseen">
        <span role="status">
          {preview.error instanceof ApiError
            ? preview.error.message
            : '비교할 사진을 확인하지 못했습니다.'}
        </span>
        {(!(preview.error instanceof ApiError) ||
          !['unseen_no_record', 'unseen_unsupported'].includes(preview.error.code)) && (
          <Button size="sm" onClick={() => void preview.refetch()}>
            다시 확인
          </Button>
        )}
        {fallback}
      </div>
    );
  if (preview.isFetching || !preview.data)
    return (
      <span role="status" className="small muted">
        두 모델이 학습하지 않은 사진을 확인하고 있습니다.
      </span>
    );
  const data = preview.data;
  const { good, defects, minimum, result } = data;
  const total = good + defects;
  const title = `두 모델이 학습하지 않은 사진 ${total}장(양품 ${good}장, 불량 ${defects}장)`;
  const excluded = Object.entries(data.excluded)
    .filter(([, n]) => n > 0)
    .map(([k, n]) => `${skipped[k]} ${n}장`)
    .join(', ');
  const few = good < minimum || defects < minimum;
  const offer =
    total === 0 ? (
      <p className="small">
        비교할 사진이 없습니다. 새 사진 {minimum * 2}장 이상(양품·불량 각 {minimum}장 이상)을
        추가하고 이름표를 확정하십시오.
      </p>
    ) : result ? (
      view === 'training' ? (
        <Button onClick={show}>{title} 비교 결과 보기</Button>
      ) : view === 'dialog' ? (
        <>
          <b>
            학습하지 않은 사진 {total}장{few ? ' · 사진 부족으로 판단 보류' : ''}
          </b>
          <table className="data-table small">
            <thead>
              <tr>
                <th>현재 기준</th>
                {models.map((id, i) => (
                  <th key={id}>
                    {i === 0 ? (operating ? '운영 ' : '비교 모델 ') : '후보 '}
                    {modelNumber(id)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <Workload models={models} result={result} />
              <tr>
                <th>놓친 불량 / 과검출</th>
                {models.map((id) => {
                  const c = result.counts[id]!;
                  return (
                    <td key={id}>
                      {c.missed}/{defects}장 · {c.rejected}/{good}장
                      {c.missedPlaces != null &&
                        ` · 놓친 위치 ${c.missedPlaces}곳 · 다른 곳만 표시 ${c.wrongPlacePhotos}장`}
                    </td>
                  );
                })}
              </tr>
            </tbody>
          </table>
        </>
      ) : (
        <Results
          key={data.revision}
          projectId={projectId}
          title={title}
          data={data}
          result={result}
          models={models}
        />
      )
    ) : (
      <Button
        variant={view === 'models' ? 'primary' : 'default'}
        onClick={() => {
          setStage('waiting');
          cancel.reset();
          comparison.mutate({ models, revision: data.revision, runId: crypto.randomUUID() });
        }}
      >
        {title}으로 비교
      </Button>
    );
  return (
    <div className={compact ? 'stack-sm' : 'card pad stack-sm'} data-testid="unseen">
      {comparison.isError && (
        <p role="status" className="warn-text small">
          {comparison.error instanceof ApiError ? comparison.error.message : '비교하지 못했습니다.'}
        </p>
      )}
      {data.stale && (
        <p className="small warn-text">
          사진이나 모델의 기준 또는 파일이 바뀌었습니다. 다시 비교하십시오.
        </p>
      )}
      {excluded && (!compact || !result || !total) && (
        <p className="small muted">제외한 사진 · {excluded}</p>
      )}
      {(!compact || !total) && data.processingFailed.length > 0 && (
        <p className="small warn-text">
          판정하지 못해 두 모델의 비교에서 제외했습니다. {data.processingFailed.join(', ')}
          {(data.excluded.processing_failed ?? 0) > data.processingFailed.length &&
            ` 외 ${data.excluded.processing_failed! - data.processingFailed.length}장`}
        </p>
      )}
      <div>{offer}</div>
      {few && total > 0 && !result && (
        <p className="small warn-text">
          양품이나 불량이 {minimum}장 미만이면 어느 모델이 덜 놓치는지 판단할 수 없습니다.
        </p>
      )}
      {!compact && (
        <p className="small muted">
          놓친 불량과 과검출은 모델 판정으로 셉니다. 이 결과는 운영 모델 지정 조건과 자동 합격에
          영향을 주지 않습니다.
        </p>
      )}
    </div>
  );
}

export function Workload({ models, result }: { models: string[]; result: UnseenResult }) {
  const rows = models.map((id) => result.counts[id]!);
  return (
    <>
      <tr>
        <th>사람이 확인할 사진 (표본 포함 예상)</th>
        {rows.map(({ toPerson, held }, i) => (
          <td key={models[i]}>
            <strong>{toPerson == null ? '미측정' : `${toPerson}장`}</strong>
            {held && <div className="small">합격 후보 전부 보류</div>}
          </td>
        ))}
      </tr>
      <tr>
        <th>모델 판정 · 합격 / 불합격 / 재검</th>
        {rows.map(({ passed, failed, review }, i) => (
          <td key={models[i]}>
            {passed ?? '–'} / {failed ?? '–'} / {review}장
          </td>
        ))}
      </tr>
    </>
  );
}

function Results({
  projectId,
  models,
  title,
  data,
  result,
}: {
  projectId: string;
  models: string[];
  title: string;
  data: UnseenPreview;
  result: UnseenResult;
}) {
  const [index, setIndex] = useState<number | null>(null);
  const [limit, setLimit] = useState(40);
  const { good, defects } = data;
  const { counts, differences } = result;
  const display = (id: string) => `모델 번호 ${modelNumber(id)}`;
  const photos = differences.map((row) => {
    const base = `/api/v2/projects/${projectId}/photos/${row.photoId}`;
    return {
      id: row.photoId,
      file: row.name,
      url: base + '/thumbnail',
      preview: base + '/preview',
    };
  });
  const caption = (i: number) => {
    const row = differences[i]!;
    return [
      row.defect ? '불량' : '양품',
      ...models.map(
        (id) =>
          display(id) +
          ' ' +
          word[row.answers[id]!] +
          (row.missedPlaces ? ` (놓친 위치 ${row.missedPlaces[id]}곳)` : ''),
      ),
    ].join(' · ');
  };
  return (
    <section className="stack-sm" aria-label="학습하지 않은 사진 비교 결과">
      <h3>{conclusion(models, result, data)}</h3>
      <p>{title}</p>
      <table className="data-table">
        <thead>
          <tr>
            <th>현재 기준</th>
            {models.map((id) => (
              <th key={id}>{display(id)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          <Workload models={models} result={result} />
          <tr>
            <th>놓친 불량</th>
            {models.map((id) => (
              <td key={id} className={counts[id]!.missed ? 'warn-text' : ''}>
                {counts[id]!.missed} / {defects}장
              </td>
            ))}
          </tr>
          {result.places != null && (
            <>
              <tr>
                <th>놓친 불량 위치</th>
                {models.map((id) => (
                  <td key={id} className={counts[id]!.missedPlaces ? 'warn-text' : ''}>
                    {counts[id]!.missedPlaces} / {result.places}곳
                  </td>
                ))}
              </tr>
              <tr>
                <th>다른 곳을 불량으로 본 사진</th>
                {models.map((id) => (
                  <td key={id}>
                    {counts[id]!.wrongPlacePhotos} / {defects}장
                  </td>
                ))}
              </tr>
            </>
          )}
          <tr>
            <th>과검출</th>
            {models.map((id) => (
              <td key={id}>
                {counts[id]!.rejected} / {good}장
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      {result.places != null && (
        <p className="small muted">
          놓친 불량은 합격으로 본 불량 사진입니다. 불합격으로 보아도 정답과 맞지 않는 위치는 놓친
          것으로 셉니다. 정답을 한 곳도 찾지 못하고 불합격으로 본 사진은 따로 표시합니다.
        </p>
      )}
      {models.map(
        (id) =>
          counts[id]!.bound && (
            <p key={id} className="small">
              {display(id)} · {counts[id]!.bound}
            </p>
          ),
      )}
      <Fold
        summary={`${result.places == null ? '판정이' : '찾은 위치나 판정이'} 다른 사진 ${differences.length}장`}
      >
        {differences.slice(0, limit).map((row, i) => (
          <div className="row small" key={row.photoId}>
            <button type="button" className="link" onClick={() => setIndex(i)}>
              {row.name} 크게 보기
            </button>
            {row.defect && Object.values(row.answers).includes('OK') && (
              <strong className="warn-text">놓친 불량</strong>
            )}
            {row.missedPlaces && new Set(Object.values(row.answers)).size === 1 && (
              <strong className="warn-text">찾은 위치 다름</strong>
            )}
            {caption(i)}
          </div>
        ))}
        {limit < differences.length && (
          <Button size="sm" onClick={() => setLimit(limit + 40)}>
            사진 더 보기
          </Button>
        )}
      </Fold>
      {index !== null && result.places != null && (
        <UnseenPhoto
          projectId={projectId}
          models={models}
          revision={data.revision}
          differences={differences}
          index={index}
          onIndex={setIndex}
          words={word}
        />
      )}
      {index !== null && result.places == null && photos[index] && (
        <PhotoLightbox
          photos={photos}
          index={index}
          onIndex={setIndex}
          onClose={() => setIndex(null)}
          caption={() => caption(index)}
        />
      )}
    </section>
  );
}
