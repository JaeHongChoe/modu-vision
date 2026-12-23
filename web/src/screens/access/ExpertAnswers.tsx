import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useApi, useCapabilities, type ProjectSummary } from '../../api';
import { RetryNotice } from '../../components/StateMessage';
import { question as M } from '../../messages.secondlabel';
import { AnswerRead, AnswerText } from './PhotoQuestions';
import { answersKey } from './useQuestions';

/** 오늘: 내가 담당자에게 물은 내용에 온 답. 읽었다고 남기면 여기서 빠지고 사진에는 남는다. */
export function ExpertAnswers({ projects }: { projects: ProjectSummary[] }) {
  const api = useApi().labelQuality;
  const shared = Boolean(useCapabilities().teamSettings);
  // 한 요청이 볼 수 있는 모든 프로젝트의 답을 준다. 주소에 프로젝트가 있어야 해서 첫 프로젝트로 부른다.
  const through = projects[0]?.id;
  const answers = useQuery({
    queryKey: [...answersKey, through],
    queryFn: () => api!.expertAnswers!(through!),
    enabled: Boolean(shared && api?.expertAnswers && through),
    refetchInterval: 30_000,
  });
  const items = answers.data?.items ?? [];
  if (answers.isError && !items.length)
    return <RetryNotice message={M.failed} onRetry={() => void answers.refetch()} />;
  if (!items.length) return null;
  return (
    <section className="home-block" aria-labelledby="home-answers">
      <div className="home-head">
        <h2 id="home-answers">{M.today}</h2>
      </div>
      <ul className="card asked-answers">
        {items.map((q) => (
          <li key={q.projectId + '/' + q.item}>
            <div>
              <p className="small muted">
                <bdi>{q.projectName}</bdi> ·{' '}
                <bdi className="mono">{q.photoName ?? M.photo}</bdi>
              </p>
              <AnswerText q={q} />
              {!q.photoAvailable && <p className="small muted">{M.photoGone}</p>}
            </div>
            <div className="acts">
              {q.photoAvailable && (
                <Link
                  className="btn sm"
                  to={`/p/${encodeURIComponent(q.projectId)}/data`}
                  state={{ photoId: q.photoId, linked: true }}
                >
                  {M.openPhoto}
                </Link>
              )}
              <AnswerRead projectId={q.projectId} item={q.item} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
