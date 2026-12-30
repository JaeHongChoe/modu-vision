import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Dataset } from '../../api';
import { Button } from '../../components/Button';
import { recoveryChange, recoveryPhotos } from '../../domain/maskRecovery';
import { maskRecovery as R } from '../../messages.editorFrame';
import { useAccount } from '../TeamSession';

/** 복구본은 첫 미확인 사진과 다른 곳에 남을 수 있다. 현재 목록에 남아 있는 사진만 연다. */
export function MaskRecoveryNotice({
  projectId,
  dataset,
  current,
  open,
  disabled,
}: {
  projectId: string;
  dataset: Dataset | undefined;
  current?: string;
  open?: (id: string) => void;
  disabled?: boolean;
}) {
  const navigate = useNavigate();
  const owner = useAccount()?.id;
  const [copy, setCopy] = useState<{
    projectId: string;
    owner: string | undefined;
    ids: Set<string>;
  }>();
  const enabled = dataset?.kind === 'segmentation';
  useEffect(() => {
    if (!enabled) return;
    let sequence = 0;
    const refresh = () => {
      const next = ++sequence;
      void recoveryPhotos(projectId, owner).then((ids) => {
        if (sequence === next) setCopy({ projectId, owner, ids });
      });
    };
    refresh();
    window.addEventListener('focus', refresh);
    window.addEventListener(recoveryChange, refresh);
    return () => {
      sequence++;
      window.removeEventListener('focus', refresh);
      window.removeEventListener(recoveryChange, refresh);
    };
  }, [projectId, owner, enabled]);
  const available = useMemo(() => {
    if (
      dataset?.kind !== 'segmentation' ||
      !copy?.ids.size ||
      copy.projectId !== projectId ||
      copy.owner !== owner
    )
      return [];
    if (copy.ids.size === 1 && current && copy.ids.has(current)) return [];
    return dataset.photos.filter(
      (photo, i) =>
        (!dataset.more || i < dataset.more.fresh || dataset.more.ahead?.[photo.id]) &&
        !photo.inputIssue &&
        photo.id !== current &&
        copy.ids.has(photo.id),
    );
  }, [dataset, copy, projectId, owner, current]);
  const first = available[0];
  if (!first) return null;
  return (
    <div role="status" className="mask-recovery">
      <span>{R.more(available.length)}</span>
      <Button
        size="sm"
        disabled={disabled}
        onClick={() => {
          if (open) open(first.id);
          else navigate(`/p/${projectId}/data`, { state: { photoId: first.id } });
        }}
      >
        {R.open}
      </Button>
    </div>
  );
}
