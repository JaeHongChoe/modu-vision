import { useContext } from 'react';
import { createPortal } from 'react-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation } from '../../api/cacheWrite';
import { useApi } from '../../api';
import type { ExpertQuestion } from '../../api/labelQuality';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { formatDateTime } from '../../domain/format';
import { question as M } from '../../messages.secondlabel';
import { usePersonName } from '../TeamSession';
import { ExpertSlot } from './ExpertSlot';
import { answersKey, questionsKey, usePhotoQuestions, useQuestionPlace } from './useQuestions';

/** 답 한 건: 누가 언제 답했는지, 무엇을 물었는지 */
export function AnswerText({ q }: { q: ExpertQuestion }) {
  const person = usePersonName();
  return (
    <>
      <p>
        <strong>{q.answer ? M.answer(q.answer) : M.noText}</strong>
      </p>
      <p className="small muted">
        {M.answered(person(q.answeredBy), formatDateTime(q.answeredAt) ?? '')}{' '}
        {M.askedText(q.reason)}
      </p>
    </>
  );
}

/** 물은 사람이 답을 읽었다고 남기는 단추. 오늘과 사진에서 같은 일을 한다. */
export function AnswerRead({ projectId, item }: { projectId: string; item: string }) {
  const api = useApi().labelQuality;
  const cache = useQueryClient();
  const read = useMutation({
    mutationFn: () => api!.answerRead!(projectId, item),
    onSuccess: () => {
      void cache.invalidateQueries({ queryKey: questionsKey(projectId) });
      void cache.invalidateQueries({ queryKey: answersKey });
    },
  });
  return (
    <>
      <Button size="sm" disabled={read.isPending} onClick={() => read.mutate()}>
        {M.read}
      </Button>
      {read.error && <FormError>{read.error.message}</FormError>}
    </>
  );
}

/**
 * 열린 사진의 질문과 답. 답을 기다리는 질문과 내가 아직 읽지 않은 답은 펼치지 않아도 보이고,
 * 지난 답은 접어 둔다. 편집기에서는 사진 위에, 크게 보기에서는 사진 아래에 놓인다.
 */
export function PhotoQuestions({
  projectId,
  photoId,
  inViewer,
}: {
  projectId: string;
  photoId: string;
  inViewer: boolean;
}) {
  const person = usePersonName();
  const place = useQuestionPlace();
  const slot = useContext(ExpertSlot);
  const items = usePhotoQuestions(projectId, photoId).data?.items ?? [];
  // 이 사진의 질문을 맡은 사람에게는 맡은 확인란이 질문을 보인다
  if (slot?.kind === 'expert' && slot.photoId === photoId) return null;
  const now = items.filter((q) => q.state === 'open' || (q.mine && !q.read));
  const past = items.filter((q) => !now.includes(q));
  const notice = now.length > 0 && (
    <ul className="asked-photo" aria-label={M.region}>
      {now.map((q) => (
        <li key={q.item} className={q.state}>
          <div>
            {q.state === 'open' ? (
              <>
                <p>
                  <strong>{M.open}</strong> {M.askedText(q.reason)}
                </p>
                <p className="small muted">
                  {M.asked(person(q.askedBy), formatDateTime(q.askedAt) ?? '')}
                </p>
              </>
            ) : (
              <AnswerText q={q} />
            )}
          </div>
          {q.state === 'answered' && <AnswerRead projectId={projectId} item={q.item} />}
        </li>
      ))}
    </ul>
  );
  return (
    <>
      {place && !inViewer ? createPortal(notice, place) : notice}
      {past.length > 0 && (
        <details className="expert-flag">
          <summary>{M.past(past.length)}</summary>
          <ul className="asked-past">
            {past.map((q) => (
              <li key={q.item}>
                <AnswerText q={q} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
