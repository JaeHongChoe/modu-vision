import { useState } from 'react';
import {
  ApiError,
  useDescribeModel,
  type ModelListItem,
  type ModelDescriptionPatch,
} from '../../api';
import { useToast } from '../../components/Toast';
import { training as M } from '../../messages';

type Field = 'name' | 'note';
type Draft = Partial<Record<Field, { base: string | null; value: string }>>;

// 같은 목록에서 접기·펼치기와 표·카드 전환을 해도 작성 중인 값은 그 모델에 남는다.
// 다른 사람이 편집한 칸과 구별하기 위해 쓰기 시작한 칸의 원래 값만 보관한다.
export function useModelDescriptions(projectId: string) {
  const [drafts, setDrafts] = useState(new Map<string, Draft>());
  const mutation = useDescribeModel(projectId);
  const toast = useToast();

  return (item: ModelListItem) => {
    const draft = drafts.get(item.id);
    const saving = mutation.isPending && mutation.variables.modelId === item.id;
    const change = (field: Field, value: string, useLatest = false) => {
      setDrafts((previous) => {
        const next = new Map(previous);
        const update = { ...previous.get(item.id) };
        const old = update[field];
        if (value === (item[field] ?? '')) delete update[field];
        else update[field] = { base: old && !useLatest ? old.base : item[field], value };
        if (update.name || update.note) next.set(item.id, update);
        else next.delete(item.id);
        return next;
      });
    };
    const conflict = (field: Field) => {
      const edit = draft?.[field];
      return !!edit && edit.base !== item[field];
    };
    const canSave = !!draft && !mutation.isPending && !conflict('name') && !conflict('note');
    const save = () => {
      if (!draft || !canSave) return;
      const patch: ModelDescriptionPatch = {};
      if (draft.name) {
        patch.name = draft.name.value.trim() || null;
        patch.expectedName = draft.name.base;
      }
      if (draft.note) {
        patch.note = draft.note.value.trim() || null;
        patch.expectedNote = draft.note.base;
      }
      mutation.mutate(
        { modelId: item.id, patch },
        {
          onSuccess: () => {
            setDrafts((previous) => {
              if (previous.get(item.id) !== draft) return previous;
              const next = new Map(previous);
              next.delete(item.id);
              return next;
            });
            toast(M.renameSaved);
          },
          onError: (err) => toast(err instanceof ApiError ? err.message : M.renameFailed),
        },
      );
    };

    return { draft, saving, canSave, conflict, change, save };
  };
}
export type ModelEditor = ReturnType<ReturnType<typeof useModelDescriptions>>;
