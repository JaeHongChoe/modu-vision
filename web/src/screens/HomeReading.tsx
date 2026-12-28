import { useEffect, useState } from 'react';
import type { useHome, useProjects } from '../api';
import { Button } from '../components/Button';
import { queue as queueText } from '../messages.access';
import { home as H } from '../messages.home';
import { question } from '../messages.secondlabel';
import type { useExpertAnswers } from './access/ExpertAnswers';
import type { useQueueRows } from './access/TodayQueue';

export function HomeReadFailure({
  projects,
  queue,
  answers,
  hasSummary,
  reviews,
}: {
  projects: ReturnType<typeof useProjects>;
  queue: ReturnType<typeof useHome>;
  answers: ReturnType<typeof useExpertAnswers>;
  hasSummary: boolean;
  reviews: ReturnType<typeof useQueueRows> | null;
}) {
  return (
    <div className="warn row between" role="alert">
      <div>
        <b>{queue.unreachable ? H.summaryUnreachable : H.readFailed}</b>
        {projects.isError && <p>{projects.data ? H.resume.stale : H.resume.failed}</p>}
        {queue.failed && <p>{hasSummary ? H.summaryCaution : H.review.failed}</p>}
        {reviews && <p>{queueText.allFailed}</p>}
        {answers.isError && <p>{question.failed}</p>}
      </div>
      <Button
        size="sm"
        onClick={() => {
          if (projects.isError) void projects.refetch();
          if (queue.failed) queue.retry();
          reviews?.retry();
          if (answers.isError) void answers.refetch();
        }}
      >
        {H.retrySummary}
      </Button>
    </div>
  );
}

/** 이어하기 줄의 작은 사진. 받지 못하면 사진이 없는 프로젝트와 같은 빈 칸을 남긴다. */
export function RowPicture({ url }: { url: string }) {
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (attempt !== 1) return;
    const timer = window.setTimeout(() => setAttempt(2), 3000);
    return () => window.clearTimeout(timer);
  }, [attempt]);
  if (attempt === 1 || attempt > 2) return null;
  return <img src={url} alt="" className="fill-cover" onError={() => setAttempt(attempt + 1)} />;
}
