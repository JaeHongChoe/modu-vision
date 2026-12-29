import { useCallback, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { usePageToast, useToast } from '../../components/Toast';
import { labelEdit as L } from '../../messages.labeledit';

/** 저장은 했지만 확인하지 않은 사진 한 장. content가 같으면 한 번만 알린다. */
export interface LeftPhoto {
  number: number;
  content: string;
  message: string;
}

/**
 * 박스나 영역을 저장하고 확인하지 않은 채 사진을 떠나면 한 줄로 알린다. 이동은 막지 않는다.
 * 편집기를 열어 둔 동안 같은 사진은 한 번만 알리고, 그 뒤 박스나 영역이 바뀌었으면 다시 알린다.
 */
export function useLeftUnconfirmed({
  projectId,
  current,
  settle,
  describe,
  open,
}: {
  projectId: string;
  /** 지금 열린 사진 */
  current: string | undefined;
  /** 떠난 사진의 남은 저장을 기다린다. 그 저장이 거절되어 다른 사람의 것만 남았으면 false이고, 저장되었다고 알리지 않는다. */
  settle: (photoId: string) => Promise<boolean>;
  /** 저장되고 확인 전인 사진이면 알릴 내용, 아니면 null */
  describe: (photoId: string) => LeftPhoto | null;
  open: (photoId: string) => void;
}) {
  const pageToast = usePageToast();
  const toast = useToast();
  const navigate = useNavigate();
  const told = useRef(new Map<string, string>());
  const mounted = useRef(true);
  const latest = useRef({ current, settle, describe, open, pageToast, toast });
  latest.current = { current, settle, describe, open, pageToast, toast };

  const left = useCallback(
    async (photoId: string) => {
      if (!(await latest.current.settle(photoId))) return;
      const now = latest.current;
      const photo = now.describe(photoId);
      if (!photo || told.current.get(photoId) === photo.content) return;
      told.current.set(photoId, photo.content);
      const show = mounted.current ? now.pageToast : now.toast;
      show(photo.message, {
        label: L.openPhoto(photo.number),
        run: () => {
          if (mounted.current) latest.current.open(photoId);
          else navigate(`/p/${projectId}/data`, { state: { photoId } });
        },
      });
    },
    [navigate, projectId],
  );

  // 학습이나 다른 화면으로 떠날 때도 열려 있던 사진을 알린다.
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      const id = latest.current.current;
      setTimeout(() => {
        if (!mounted.current && id) void left(id);
      });
    };
  }, [left]);
  return left;
}
