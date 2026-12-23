import { createContext, useContext } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useApi, useCapabilities } from '../../api';
import type { ExpertQuestion } from '../../api/labelQuality';

/** 한 프로젝트의 질문과 답. 보내거나 답하면 이 키로 사진과 열린 질문 목록을 함께 다시 읽는다. */
export const questionsKey = (projectId: string) => ['expert-questions', projectId] as const;
export const answersKey = ['expert-answers'] as const;

/** 편집기 위의 자리. 답을 기다리는 사진이라는 안내가 옆 칸 끝에 묻히지 않게 한다. */
export const QuestionPlace = createContext<HTMLElement | null>(null);
export const useQuestionPlace = () => useContext(QuestionPlace);

/** 팀 서버에서만 담당자에게 묻는다. 혼자 쓰는 설치의 메모는 남에게 가지 않으므로 기다릴 답이 없다. */
export function usePhotoQuestions(projectId: string, photoId: string | undefined) {
  const api = useApi().labelQuality;
  const shared = Boolean(useCapabilities().teamSettings);
  return useQuery({
    queryKey: [...questionsKey(projectId), photoId ?? 'none'],
    queryFn: () => api!.questions!(projectId, photoId),
    enabled: Boolean(shared && api?.questions && photoId),
    refetchInterval: 30_000,
  });
}

export const openQuestions = (items: readonly ExpertQuestion[] | undefined) =>
  (items ?? []).filter((q) => q.state === 'open');

/** 이 사진이 담당자의 답을 기다리는지 */
export function useAwaitsAnswer(projectId: string, photoId: string | undefined) {
  return openQuestions(usePhotoQuestions(projectId, photoId).data?.items).length > 0;
}
