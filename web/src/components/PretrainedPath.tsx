import type { PretrainedState } from '../domain/denseReading';
import { weak as W } from '../messages.weak';
import { Link } from 'react-router-dom';
import { useCanAdminister } from '../api';
import { usePretrainedFiles } from '../api/setupHooks';
import { pretrainedPath as M } from '../messages.adminSetup';

// 파일 상태를 뒤늦게 받은 경우에는 사용자가 아직 유형을 고르는 중일 때만 경고를 보인다.
function revealWarning(node: HTMLDivElement | null) {
  if (node?.closest('.taskcards')?.contains(document.activeElement)) {
    node.scrollIntoView({ block: 'nearest' });
  }
}

/**
 * 새 검출·분할 프로젝트를 만들 때 이 서버에 승인된 사전 학습 파일이 없으면 미리 알린다.
 * 관리자에게는 등록 화면으로 가는 길을, 다른 사람에게는 요청할 일을 준다. 상태를 읽지 못하면 아무것도 보이지 않는다.
 */
export function PretrainedCreateWarning({ task }: { task: 'detection' | 'segmentation' }) {
  const files = usePretrainedFiles();
  const admin = useCanAdminister();
  const item = files.data?.items.find((i) => i.task === task);
  if (!files.data || !item || (item.state === 'approved' && files.data.enabled)) return null;
  if (!files.data.enabled)
    return (
      <div
        ref={revealWarning}
        className="warn"
        role="status"
        data-testid="pretrained-create-warning"
      >
        <b>{M.disabledTitle}</b>
        <p>{M.disabled}</p>
        <p>{admin ? M.disabledActionAdmin : M.disabledAction}</p>
      </div>
    );
  return (
    <div ref={revealWarning} className="warn" role="status" data-testid="pretrained-create-warning">
      <b>{M.title}</b>
      <p>{M.create(task)}</p>
      <p>{admin ? M.admin : M.member}</p>
      {admin && (
        <div className="acts">
          <Link className="btn sm" to="/admin/pretrained">
            {M.link}
          </Link>
        </div>
      )}
    </div>
  );
}

/**
 * "승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 쓸 수 없습니다"의 다음 길. 관리자에게만 등록 화면 링크를 붙인다
 * (단일 사용자 설치에서는 그 사람이 관리자이므로 "관리자에게 요청" 대신 바로 갈 곳이 있다).
 */
export function PretrainedAdminLink({ button = false }: { button?: boolean }) {
  const admin = useCanAdminister();
  if (!admin) return null;
  return button ? (
    <Link className="btn sm" to="/admin/pretrained">
      {M.link}
    </Link>
  ) : (
    <>
      {' '}
      <Link className="link" to="/admin/pretrained">
        {M.link}
      </Link>
    </>
  );
}

/** 사전 학습 파일이 없어 운영 검사에 쓸 수 없다는 문장: 관리자에게는 갈 곳을, 다른 사람에게는 요청할 일을 말한다. */
export function usePretrainedNeedsText(memberText: string, cause?: PretrainedState | null): string {
  const admin = useCanAdminister();
  if (cause === 'server_disabled') return admin ? M.serverAdmin : M.serverAfter;
  if (cause === 'approval_missing') return W.approvalMissing + ' ' + W.next.pretrainedApproval;
  if (cause === 'unsupported') return W.unsupported + ' ' + W.supportedAlternative;
  if (cause === 'disabled') return W.disabledAction;
  return admin ? M.needsAdmin : memberText;
}
