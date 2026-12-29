import { josa } from '../../domain/josa';
import { useQuery } from '@tanstack/react-query';
import { useApi, type Project } from '../../api';
import type { ModelInputSize } from '../../api/generated';

export function inputSentence(task: Project['task'], record: ModelInputSize) {
  const size = record.width + '×' + record.height;
  const action =
    task === 'location'
      ? '불량 위치를 찾습니다'
      : task === 'segmentation'
        ? '불량 영역을 구분합니다'
        : task === 'anomaly'
          ? '이상 영역을 찾습니다'
          : '판단합니다';
  if (record.combined) return `사진 전체와 각 부분을 ${size} 크기로 보고 ${action}.`;
  if (record.tile) return `사진을 나누어 각 부분을 ${size} 크기로 보고 ${action}.`;
  return record.reduces
    ? `사진을 ${josa(size, '으로/로')} 줄여 ${action}.`
    : `사진을 ${size} 크기로 맞춰 ${action}.`;
}

export function ModelReading({
  projectId,
  modelId,
  task,
  warningOnly = false,
}: {
  projectId: string;
  modelId: string;
  task?: Project['task'] | undefined;
  /** 목록의 한 줄: 볼 수 없는 불량이 있을 때만 알린다. */
  warningOnly?: boolean;
}) {
  const read = useApi().smallestDefect?.inputs;
  const query = useQuery({
    queryKey: ['results', projectId, 'input-sizes'],
    queryFn: () => read!(projectId),
    enabled: !!read,
    refetchInterval: (q) => (q.state.data?.complete === false ? 1000 : false),
  });
  const record = query.data?.items[modelId];
  if (!record || !task || query.isError) return null;
  const pixels = record.smallerThanPixel;
  if (warningOnly && pixels == null) return null;
  return (
    <span className="small">
      {' '}
      {!warningOnly && inputSentence(task, record)}
      {pixels != null && (
        <strong className="warn-text">
          {' '}
          이 모델은 원본에서 {pixels}픽셀인 불량이 한 픽셀보다 작아져 볼 수 없으므로 사진을 더 작게{' '}
          {task === 'location'
            ? '나누어 검사하십시오.'
            : '나누어 검사하거나 불량 위치 검출 모델을 사용하십시오.'}
        </strong>
      )}
    </span>
  );
}
