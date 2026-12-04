import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ApiError,
  useReviewPrelabel,
  usePhotoPrelabel,
  type PhotoPrelabel,
  type Proposal,
  type ReviewInput,
} from '../../api';
import type { Box } from '../../api/types';
import { nudgeByScreen, turnKey, type StagePx } from '../../domain/boxEdit';
import {
  ActiveTimer,
  nextProposalId,
  pendingProposals,
  pixelBox,
  proposalBox,
  proposalOrder,
} from '../../domain/prelabel';
import { prelabel as M } from '../../messages.site';

interface Options {
  projectId: string;
  photoId: string | undefined;
  /** 이 프로젝트에 사전 박스 작업이 있는가 */
  enabled: boolean;
  /** 방향 있음 프로젝트: H로 머리 방향을 뒤집을 수 있다 */
  directionEnabled?: boolean;
  notify: (message: string) => void;
  /**
   * 검수를 보내기 전에 이 사진의 박스 편집기 변경을 저장한다(같은 사진의 리비전이 어긋나지 않게).
   * saved이면 사진의 최신 리비전을 다시 읽은 뒤 보낸다.
   */
  settle?: () => Promise<{ ok: boolean; saved: boolean }>;
  /** 화면에 그려진 사진의 크기. 수정 중 화살표 이동을 화면 1 px / 10 px로 맞춘다. */
  stagePx?: () => StagePx | null;
}

const isTyping = (t: EventTarget | null) =>
  t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

/**
 * 사진 한 장의 사전 박스 검수: 제안 고르기, 채택·수정 후 채택·제외·사진 확인, 키보드, 활성 시간.
 * 서버가 409(오래됨)로 거절하면 최신 상태를 다시 읽고 이유를 알린다.
 */
export function useProposalReview({
  projectId,
  photoId,
  enabled,
  directionEnabled = false,
  notify,
  settle,
  stagePx,
}: Options) {
  const query = usePhotoPrelabel(projectId, photoId, enabled);
  const review = useReviewPrelabel(projectId, photoId ?? '');
  const view: PhotoPrelabel | null =
    query.data && query.data.photo.id === photoId ? query.data : null;
  const batch = view?.batch ?? null;
  const width = view?.photo.width;
  const height = view?.photo.height;
  const size = useMemo(() => (width && height ? { width, height } : null), [width, height]);

  const ordered = useMemo(() => proposalOrder(pendingProposals(view)), [view]);
  const [selected, setSelected] = useState<string | null>(null);
  const [editBox, setEditBox] = useState<Box | null>(null);
  const timer = useRef(new ActiveTimer());
  /** 같은 동작을 다시 보낼 때 같은 요청 번호와 본문을 쓴다 (전송 실패 뒤 재시도) */
  const retry = useRef<{ signature: string; input: ReviewInput } | null>(null);
  const shown = useRef(new Set<string>());
  const busy = useRef(false);

  // 사진을 바꾸면 선택·수정과 활성 시간을 처음부터 시작한다.
  useEffect(() => {
    setSelected(null);
    setEditBox(null);
    retry.current = null;
    timer.current.reset();
  }, [photoId]);

  // 제안이 있으면 선택을 유지하고, 없어진 제안은 다음 것으로 옮긴다.
  useEffect(() => {
    if (!ordered.some((p) => p.id === selected)) {
      setSelected(ordered[0]?.id ?? null);
      setEditBox(null);
    }
  }, [ordered, selected]);

  const send = useCallback(
    async (
      action: ReviewInput['action'],
      extra: { proposal?: Proposal; box?: ReviewInput['box'] } = {},
    ): Promise<boolean> => {
      if (!view || !batch || busy.current) return false;
      busy.current = true;
      try {
        let photo = view.photo;
        if (settle && action !== 'shown') {
          const settled = await settle();
          if (!settled.ok) return false;
          if (settled.saved) photo = (await query.refetch()).data?.photo ?? photo;
        }
        const signature = JSON.stringify([action, extra.proposal?.id, extra.box, photo.revision]);
        const reused = retry.current?.signature === signature ? retry.current.input : null;
        const input: ReviewInput = reused ?? {
          action,
          operationId: crypto.randomUUID(),
          photoVersion: photo.photoVersion,
          revision: photo.revision,
          ...(extra.proposal ? { proposalId: extra.proposal.id } : {}),
          ...(extra.box ? { box: extra.box } : {}),
          activeMs: timer.current.take(),
        };
        try {
          await review.mutateAsync({ jobId: batch.jobId, input });
          retry.current = null;
          return true;
        } catch (e: unknown) {
          const stale =
            e instanceof ApiError && (e.code === 'prelabel_stale' || e.code === 'proposal_decided');
          retry.current = stale ? null : { signature, input };
          setEditBox(null);
          notify(e instanceof ApiError ? e.message : M.reviewFailed);
          return false;
        }
      } finally {
        busy.current = false;
      }
    },
    [view, batch, review, notify, settle, query],
  );

  // 제안 전체가 화면에 나왔다고 한 번 알린다.
  useEffect(() => {
    if (!view || !batch || !size || batch.counters.shown > 0) return;
    const key = `${batch.jobId}:${view.photo.id}`;
    if (shown.current.has(key)) return;
    shown.current.add(key);
    void send('shown');
  }, [view, batch, size, send]);

  const current = ordered.find((p) => p.id === selected) ?? null;

  const accept = () => current && void send('accept', { proposal: current });
  const reject = () => current && void send('reject', { proposal: current });
  const startEdit = () => {
    if (current && size && !editBox) setEditBox(proposalBox(current, size));
  };
  const commitEdit = () => {
    if (!current || !size || !editBox) return;
    void send('edit_accept', { proposal: current, box: pixelBox(editBox, size) }).then((ok) => {
      if (ok) setEditBox(null);
    });
  };
  const next = (step: 1 | -1 = 1) => {
    setEditBox(null);
    setSelected(nextProposalId(ordered, selected, step));
  };
  const confirm = () => (ordered.length > 0 ? Promise.resolve(false) : send('confirm'));
  const addBox = (box: Box) => {
    if (!size) return Promise.resolve(false);
    return send('add', { box: pixelBox(box, size) });
  };
  /** 끌어서 고친 상자: 그 제안을 고르고 수정 중으로 바꾼다. Enter(또는 단추)로 채택한다. */
  const editProposal = (id: string, changed: Box) => {
    const target = ordered.find((p) => p.id === id);
    if (!target || !size) return;
    setSelected(id);
    setEditBox({ ...proposalBox(target, size), ...changed, id });
  };

  // 키보드: 입력 칸에 글자를 쓰는 중에는 가로채지 않는다. 사진 넘기기([ ])·종류(1–9)·불량 없음(Shift+N)은
  // 편집기가 맡는다(모든 사진 화면에 같은 키).
  useEffect(() => {
    if (!enabled || !batch) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.repeat || isTyping(e.target)) return;
      if (editBox) {
        const stage = stagePx?.();
        const moved =
          (stage &&
            nudgeByScreen(
              editBox,
              e.key,
              { shift: e.shiftKey, resize: e.ctrlKey || e.altKey },
              size,
              stage,
            )) ||
          (!e.ctrlKey && !e.altKey
            ? turnKey(editBox, e.key, e.shiftKey, size, directionEnabled)
            : null);
        if (moved) {
          e.preventDefault();
          setEditBox(moved);
        } else if (e.key === 'Enter') {
          e.preventDefault();
          commitEdit();
        } else if (e.key === 'Escape') {
          e.preventDefault();
          setEditBox(null);
        }
        return;
      }
      if (e.ctrlKey || e.altKey || e.shiftKey) return;
      const key = e.key.toLowerCase();
      if (key === 'a') accept();
      else if (key === 'e') startEdit();
      else if (key === 'r') reject();
      else if (key === 'n') next(1);
      else if (key === 'p') next(-1);
      else if (key === 'c') void confirm();
      else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  return {
    query,
    view,
    batch,
    size,
    ordered,
    selected,
    select: (id: string | null) => {
      setEditBox(null);
      setSelected(id);
    },
    editBox,
    editProposal,
    busy: review.isPending,
    error: review.error,
    accept,
    reject,
    startEdit,
    commitEdit,
    cancelEdit: () => setEditBox(null),
    next,
    confirm,
    addBox,
    current,
  };
}
