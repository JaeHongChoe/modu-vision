import { createPortal } from 'react-dom';
import { useParams } from 'react-router-dom';
import { useProject } from '../../api';
import { formatDateTime } from '../../domain/format';
import { status as S } from '../../messages.labelRequests';
import { openRequest as M } from '../../messages.secondlabel';
import { usePersonName } from '../TeamSession';
import { changeText, WithdrawRequest } from './LabelRequest';
import { useClaimedRequest, useOpenRequest } from './useOpenRequest';
import { useQuestionPlace } from './useQuestions';

/**
 * 이름표 확인 요청이 열린 사진이라는 안내. 이 사진의 이름표와 표시는 요청을 결정하거나 취소할 때까지 바뀌지 않는다.
 * 편집기에서는 사진 위에, 크게 보기에서는 사진 아래에 놓인다. 요청을 맡은 사람에게는 맡은 확인란이 요청을 보인다.
 */
export function OpenRequest({ photoId, inViewer }: { photoId: string; inViewer: boolean }) {
  const { projectId = '' } = useParams();
  const task = useProject(projectId).data?.task;
  const person = usePersonName();
  const place = useQuestionPlace();
  const claimed = useClaimedRequest(photoId);
  const request = useOpenRequest(photoId);
  if (!request || claimed) return null;
  const notice = (
    <ul className="asked-photo" aria-label={M.region}>
      <li>
        <div>
          <p>
            <strong>{M.decideFirst}</strong> {changeText(task, request)}
          </p>
          <p className="small muted">
            {S.asked(person(request.requestedBy))} · {formatDateTime(request.requestedAt)} ·{' '}
            {S.reason(request.reason)}
          </p>
        </div>
        <WithdrawRequest projectId={projectId} request={request} />
      </li>
    </ul>
  );
  return place && !inViewer ? createPortal(notice, place) : notice;
}
