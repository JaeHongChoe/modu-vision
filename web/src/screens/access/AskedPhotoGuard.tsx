import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  ApiProvider,
  keys,
  useApi,
  useCapabilities,
  type Box,
  type Dataset,
} from '../../api';
import type { ExpertQuestion } from '../../api/labelQuality';
import { ConfirmDialog } from '../../components/Dialogs';
import { withoutDirection } from '../../domain/boxEdit';
import { question as M } from '../../messages.secondlabel';
import { usePersonName } from '../TeamSession';
import { ExpertSlot } from './ExpertSlot';
import { QuestionPlace, questionsKey } from './useQuestions';

type Answer = 'wait' | 'confirm';

const plain = (boxes: readonly Box[]) => JSON.stringify(boxes.map(withoutDirection));

/**
 * 담당자의 답을 기다리는 사진을 확인하려 하면 답 없이 확인할지 먼저 묻는다.
 * 편집기마다 따로 두지 않고, 확인을 저장하는 요청이 나가기 전에 한 곳에서 묻는다.
 *
 * - 박스를 그린 뒤 저절로 되는 저장은 묻지 않고 확인 전으로 저장한다. `사진 확인 완료`를 누르면 묻는다.
 * - 영역은 저장이 곧 확인이므로 처음 저장할 때 묻는다. 기다리기로 하면 그린 영역은 확인 전으로 저장한다.
 * - 이미 확인한 사진과 그 질문을 맡은 사람에게는 묻지 않는다.
 * - 열린 질문을 읽지 못하면 확인하지 않고 그 까닭을 알린다. 그린 박스는 확인 전으로 저장한다.
 */
export function AskedPhotoGuard({
  projectId,
  children,
}: {
  projectId: string;
  children: ReactNode;
}) {
  const api = useApi();
  const shared = Boolean(useCapabilities().teamSettings);
  const cache = useQueryClient();
  const person = usePersonName();
  const slot = useContext(ExpertSlot);
  const [place, setPlace] = useState<HTMLElement | null>(null);
  const [asking, setAsking] = useState<{ open: ExpertQuestion[]; photos: number } | null>(null);
  const settle = useRef<((answer: Answer) => void) | null>(null);
  const mounted = useRef(false);
  // 기다리기로 한 사진. 영역을 이어 그릴 때마다 다시 묻지 않는다.
  const waiting = useRef(new Set<string>());
  const held = useRef<string | null>(null);
  held.current = slot?.kind === 'expert' ? slot.photoId : null;

  const close = (answer: Answer) => {
    settle.current?.(answer);
    settle.current = null;
    setAsking(null);
  };
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      settle.current?.('wait');
      settle.current = null;
    };
  }, []);

  const guarded = useMemo(() => {
    const read = api.labelQuality?.questions;
    if (!shared || !read) return api;
    const dataset = () => cache.getQueryData<Dataset>(keys.dataset(projectId));
    const open = async (photoIds: readonly string[]) => {
      const queryKey = [...questionsKey(projectId), 'open'];
      const asked = photoIds.filter((id) => id !== held.current);
      const mine = (found?: { items: ExpertQuestion[] }) =>
        (found?.items ?? []).filter((q) => asked.includes(q.photoId));
      try {
        return mine(
          await cache.fetchQuery({ queryKey, queryFn: () => read(projectId), staleTime: 10_000 }),
        );
      } catch {
        const known = mine(cache.getQueryData<{ items: ExpertQuestion[] }>(queryKey));
        if (known.length || !asked.length) return known;
        throw new ApiError('expert_questions_unread', M.unread);
      }
    };
    const ask = (questions: ExpertQuestion[]) => {
      // 화면을 떠나며 보내는 저장에는 물을 수 없다. 확인 전으로 둔다.
      if (!mounted.current) return Promise.resolve<Answer>('wait');
      settle.current?.('wait');
      return new Promise<Answer>((resolve) => {
        settle.current = resolve;
        setAsking({ open: questions, photos: new Set(questions.map((q) => q.photoId)).size });
      });
    };
    const stays = () => new ApiError('expert_question_open', M.stays);
    const prelabel = api.prelabel;
    return {
      ...api,
      async saveAnnotation(id, photo, annotation) {
        const data = dataset();
        const before = data?.kind === 'detection' ? data.annotations[photo.id] : undefined;
        if (annotation.reviewed && !before?.reviewed) {
          const drawn =
            annotation.boxes.length > 0 && plain(before?.boxes ?? []) !== plain(annotation.boxes);
          const questions = await open([photo.id]).catch((e) => {
            if (!drawn) throw e;
            return null;
          });
          if (!questions || questions.length) {
            if (!questions || drawn || (await ask(questions)) === 'wait')
              return api.saveAnnotation(id, photo, { ...annotation, reviewed: false });
          }
        }
        return api.saveAnnotation(id, photo, annotation);
      },
      async saveMask(id, photoId, edit) {
        const data = dataset();
        const before = data?.kind === 'segmentation' ? data.masks[photoId] : undefined;
        if (edit.reviewed && !before?.reviewed) {
          const questions = await open([photoId]);
          if (questions.length) {
            const drawn = edit.strokes.length > 0;
            if ((drawn && waiting.current.has(photoId)) || (await ask(questions)) === 'wait') {
              waiting.current.add(photoId);
              return api.saveMask(id, photoId, { ...edit, reviewed: false });
            }
            waiting.current.delete(photoId);
          }
        }
        return api.saveMask(id, photoId, edit);
      },
      async movePhotos(id, photoIds, target, onProgress, revisions) {
        if (target !== 'unlabeled') {
          const questions = await open(photoIds);
          if (questions.length && (await ask(questions)) === 'wait') throw stays();
        }
        return api.movePhotos(id, photoIds, target, onProgress, revisions);
      },
      ...(prelabel && {
        prelabel: {
          ...prelabel,
          async reviewPrelabel(id, photoId, jobId, input) {
            if (input.action === 'confirm') {
              const questions = await open([photoId]);
              if (questions.length && (await ask(questions)) === 'wait') throw stays();
            }
            return prelabel.reviewPrelabel(id, photoId, jobId, input);
          },
        },
      }),
    } satisfies typeof api;
  }, [api, shared, cache, projectId]);

  const first = asking?.open[0];
  return (
    <ApiProvider api={guarded}>
      <QuestionPlace.Provider value={place}>
        <div ref={setPlace} className="asked-place" />
        {children}
      </QuestionPlace.Provider>
      <ConfirmDialog
        open={asking !== null}
        onOpenChange={(open) => !open && close('wait')}
        title={M.confirmTitle}
        body={
          first && asking.open.length === 1
            ? M.confirmOne(person(first.askedBy), first.reason)
            : asking && asking.photos === 1 && first
              ? asking.open.map((q) => M.confirmOne(person(q.askedBy), q.reason)).join(' ')
              : M.confirmMany(asking?.photos ?? 0)
        }
        keepLabel={M.wait}
        confirmLabel={M.confirmAnyway}
        onConfirm={() => close('confirm')}
      />
    </ApiProvider>
  );
}
