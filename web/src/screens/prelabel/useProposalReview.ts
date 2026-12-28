import { useChangedSuggestions } from '../../components/useChangedSuggestions';
import {
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type MutableRefObject,
} from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  keys,
  prelabelKeys,
  useReviewPrelabel,
  usePhotoPrelabel,
  type Dataset,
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
import { proposals as N } from '../../messages.proposals';
import { prelabel as M } from '../../messages.site';

/** 사진 확인으로 저장한 것. 박스가 0개면 불량 없음이다. 저장한 것이 없으면 null을 쓴다. */
export interface Confirmed {
  boxes: number;
}

/**
 * 확인을 저장하기 전에 편집기에 묻는 것. C, 옆 칸의 단추, Shift+N이 모두 이 물음을 지난다: 한 동작은 한 사진만 확인하고,
 * 줄여 본 사진을 불량 없음으로 저장하려면 두 번 눌러야 한다 (useReducedPhoto.tsx).
 */
export interface ConfirmRules {
  /** 화면에 보이는, 저장되거나 저장할 박스의 수 */
  boxes: () => number;
  /** 이 누름을 세지 않는다 (사진이 방금 나왔거나 이미 한 장을 확인한 누름이다) */
  refused: () => boolean;
  /** 불량 없음으로 저장해도 되는가. 안 되면 편집기가 이유를 보인다. */
  noDefect: () => boolean;
  spend: () => void;
  /** 다른 사람이 바꾼 이 사진의 박스를 다시 읽었다. 그 박스를 볼 시간이 지난 누름만 센다. */
  changed: (photoId: string) => void;
}

interface Options {
  projectId: string;
  photoId: string | undefined;
  /** 이 프로젝트에 사전 박스 작업이 있는가 */
  enabled: boolean;
  /** 원본 보기 중에는 불러온 제안을 보존하되 검수 동작과 표시 기록을 쉰다. */
  paused: boolean;
  /** 방향 있음 프로젝트: H로 머리 방향을 뒤집을 수 있다 */
  directionEnabled?: boolean;
  notify: (message: string) => void;
  /**
   * 검수를 보내기 전에 이 사진의 박스 편집기 변경을 저장한다(같은 사진의 리비전이 어긋나지 않게).
   * 저장이 끝나면 그 사진의 최신 리비전을 쓴다.
   */
  settle?: () => Promise<{ ok: boolean; revision?: number }>;
  /** 편집기의 규칙은 이 훅보다 뒤에 만들어지므로 ref로 받는다 */
  rules: MutableRefObject<ConfirmRules>;
  /** 화면에 그려진 사진의 크기. 수정 중 화살표 이동을 화면 1 px / 10 px로 맞춘다. */
  stagePx?: () => StagePx | null;
}

const proposalMarks = (rows: Proposal[]) =>
  rows.length
    ? JSON.stringify(rows.map(({ cls, x, y, w, h, rotated }) => [cls, x, y, w, h, rotated]))
    : '';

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
  paused,
  directionEnabled = false,
  notify,
  settle,
  rules,
  stagePx,
}: Options) {
  const query = usePhotoPrelabel(projectId, photoId, enabled);
  const review = useReviewPrelabel();
  const cache = useQueryClient();
  const view: PhotoPrelabel | null =
    enabled && query.data && query.data.photo.id === photoId ? query.data : null;
  const batch = view?.batch ?? null;
  const width = view?.photo.width;
  const height = view?.photo.height;
  const size = useMemo(() => (width && height ? { width, height } : null), [width, height]);

  const ordered = useMemo(() => proposalOrder(pendingProposals(view)), [view]);
  /** 처리한 것까지 모두, 목록에 보이는 순서. 번호는 이 순서이고 채택하거나 제외해도 바뀌지 않는다. */
  const all = useMemo(() => proposalOrder(view?.batch?.proposals ?? []), [view]);
  const marks = useMemo(() => view && proposalMarks(ordered), [ordered, view]);
  const suggestion = useChangedSuggestions(photoId, marks ?? undefined, notify);
  const [single, setSingle] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [editBox, setEditBox] = useState<Box | null>(null);
  const timer = useRef(new ActiveTimer());
  /** 같은 동작을 다시 보낼 때 같은 요청 번호와 본문을 쓴다 (전송 실패 뒤 재시도) */
  const retry = useRef(new Map<string, { signature: string; input: ReviewInput }>());
  const batchKey = JSON.stringify([projectId, photoId, batch?.jobId]);
  const shown = useRef(new Map<string, Promise<PhotoPrelabel | null> | null>());
  const target = useRef(0);
  const ownBoxes = useRef<{ id: string; revision: number } | null>(null);
  const pending = useRef(new Set<string>());
  const [saving, setSaving] = useState<ReadonlySet<string>>(new Set());

  // 사진을 바꾸면 선택·수정과 활성 시간을 처음부터 시작한다.
  useLayoutEffect(() => {
    setSelected(null);
    setSingle(false);
    setEditBox(null);
    timer.current = new ActiveTimer();
  }, [projectId, photoId]);

  // 첫 화면부터 선택 표시와 단축키가 같은 제안을 가리키도록 한다. 하나를 정하면 목록에서 그다음 남은 것으로 간다.
  useLayoutEffect(() => {
    if (!ordered.some((p) => p.id === selected)) {
      const decided = all.findIndex((p) => p.id === selected);
      const later = all.slice(decided + 1).find((p) => ordered.includes(p));
      setSelected((later ?? ordered[0])?.id ?? null);
      setEditBox(null);
    }
  }, [all, ordered, selected]);

  /** 확인 단추와 답이 있는 옆 칸이 지금 화면에 그려져 있는가 (접으면 0) */
  const panels = useRef(0);
  const panelDrawn = useCallback(() => {
    panels.current += 1;
    return () => {
      panels.current -= 1;
    };
  }, []);

  // 표시 기록을 기다리는 사이에 사진·제안·수정 내용이 바뀌면 이전 입력을 적용하지 않는다.
  useLayoutEffect(() => {
    return () => {
      target.current += 1;
    };
  }, [paused, batchKey, view?.photo.photoVersion, view?.photo.revision, selected, editBox]);

  const send = useCallback(
    async (
      action: ReviewInput['action'],
      extra: {
        proposal?: Proposal;
        box?: ReviewInput['box'];
        folded?: boolean;
        /** 확인을 누른 때 화면에 박스가 없었다 */
        none?: boolean;
      } = {},
    ): Promise<PhotoPrelabel | null> => {
      if (paused || !view || !batch) return null;
      if (extra.proposal && suggestion.refused()) return null;
      const decision = action !== 'shown';
      const clock = timer.current;
      if (decision) {
        if (pending.current.has(batchKey)) return null;
        pending.current.add(batchKey);
        setSaving(new Set(pending.current));
      }
      try {
        const display = shown.current.get(batchKey);
        if (decision && display) {
          const original = target.current;
          if (!(await display) || original !== target.current) return null;
        }
        let photo = view.photo;
        let changed = false;
        if (settle && decision) {
          const settled = await settle();
          if (!settled.ok) return null;
          if (settled.revision !== undefined) {
            photo = { ...photo, revision: settled.revision };
            changed = true;
          }
        }
        if (action === 'confirm') {
          // 확인은 서버에 저장된 박스로 남고, 사람이 본 것의 기록이다. 화면의 박스와 이 검수의 답이 다른 때의 것이면
          // (수가 같아도 다른 사람이 옮겼거나 종류를 바꿨을 수 있다) 저장하지 않고 다시 읽는다.
          const page = cache.getQueryData<Dataset>(keys.dataset(projectId));
          const boxes =
            page?.kind === 'detection'
              ? (page.annotations[photo.id]?.boxes.length ?? 0)
              : view.photo.boxes.length;
          const older =
            page?.kind === 'detection' &&
            (page.annotations[photo.id]?.revision ?? 0) !== view.photo.revision;
          if (
            (!changed && (older || boxes !== view.photo.boxes.length)) ||
            (boxes === 0) !== Boolean(extra.none)
          ) {
            await Promise.all([
              cache.invalidateQueries({ queryKey: prelabelKeys.photo(projectId, photo.id) }),
              cache.invalidateQueries({ queryKey: keys.dataset(projectId) }),
            ]);
            rules.current.changed(photo.id);
            notify(N.boxesDiffer);
            return null;
          }
          if (extra.folded && boxes === 0) {
            // 옆 칸이 접혀 있으면 불량 없음이라고 말하는 단추도 답도 없다. 말하지 않은 것은 저장하지 않는다.
            const refused =
              batch.proposals.length > 0 && batch.proposals.every((p) => p.status === 'rejected');
            notify(N.foldedNone(refused));
            return null;
          }
        }
        const signature = JSON.stringify([
          batchKey,
          action,
          extra.proposal?.id,
          extra.box,
          photo.revision,
        ]);
        const previous = retry.current.get(batchKey);
        const reused = previous?.signature === signature ? previous.input : null;
        const input: ReviewInput = reused ?? {
          action,
          operationId: crypto.randomUUID(),
          photoVersion: photo.photoVersion,
          revision: photo.revision,
          ...(extra.proposal ? { proposalId: extra.proposal.id } : {}),
          ...(extra.box ? { box: extra.box } : {}),
          activeMs: clock.take(),
        };
        try {
          const saved = await review.mutateAsync({
            projectId,
            photoId: photo.id,
            jobId: batch.jobId,
            input,
          });
          if (extra.proposal)
            suggestion.expectLocal(
              proposalMarks(ordered.filter((p) => p.id !== extra.proposal?.id)),
            );
          if (action === 'accept' || action === 'edit_accept' || action === 'add')
            ownBoxes.current = { id: photo.id, revision: saved.photo.revision };
          if (decision) retry.current.delete(batchKey);
          return saved;
        } catch (e: unknown) {
          const stale =
            e instanceof ApiError && (e.code === 'prelabel_stale' || e.code === 'proposal_decided');
          if (decision && stale) {
            retry.current.delete(batchKey);
            rules.current.changed(photo.id);
            // 이전 사진의 응답은 지금 수정하는 제안을 취소하지 않는다.
            if (timer.current === clock) setEditBox(null);
          } else if (decision) retry.current.set(batchKey, { signature, input });
          notify(e instanceof ApiError ? e.message : M.reviewFailed);
          return null;
        }
      } finally {
        if (decision) {
          pending.current.delete(batchKey);
          setSaving(new Set(pending.current));
        }
      }
    },
    [
      projectId,
      paused,
      view,
      batch,
      batchKey,
      review,
      notify,
      settle,
      rules,
      cache,
      ordered,
      suggestion,
    ],
  );

  // 표시 기록은 한 번만 보낸다. 응답을 받기 전의 첫 검수도 같은 사진에서 그 뒤에 이어 보낸다.
  useLayoutEffect(() => {
    if (paused || !view || !batch || !size || !batch.proposals.length || batch.counters.shown > 0)
      return;
    if (shown.current.has(batchKey)) return;
    const display = send('shown');
    shown.current.set(batchKey, display);
    void display.then(() => shown.current.set(batchKey, null));
  }, [paused, view, batch, batchKey, size, send]);

  const current = ordered.find((p) => p.id === selected) ?? null;

  // 채택과 제외는 사진에 번호가 보이는, 지금 고른 사전 박스에만 듣는다.
  const accept = () => void (current && send('accept', { proposal: current }));
  const reject = () => void (current && send('reject', { proposal: current }));
  const startEdit = () => {
    if (current && size && !editBox) setEditBox(proposalBox(current, size));
  };
  const commitEdit = () => {
    if (!current || !size || !editBox) return;
    void send('edit_accept', { proposal: current, box: pixelBox(editBox, size) }).then((ok) => {
      if (ok) setEditBox((editing) => (editing === editBox ? null : editing));
    });
  };
  const next = (step: 1 | -1 = 1) => {
    setEditBox(null);
    setSelected(nextProposalId(ordered, selected, step));
  };
  const store = async (folded: boolean): Promise<Confirmed | null> => {
    const { boxes, refused, noDefect, spend } = rules.current;
    if (!batch || ordered.length > 0 || refused()) return null;
    const none = boxes() === 0;
    // 접은 채로는 불량 없음을 저장하지 않는다: 물을 것도 없고 send가 이유를 말한다.
    if (!(none && folded)) {
      if (none && !noDefect()) return null;
      spend();
    }
    const saved = await send('confirm', { folded, none });
    return saved && { boxes: saved.photo.boxes.length };
  };
  /** 사진 확인. 옆 칸의 단추와 `불량 없음`(Shift+N)으로 편집기가 부른다. 저장한 것을 돌려준다. */
  const confirm = () => store(false);
  /** C 키로 편집기가 부른다. 옆 칸이 접혀 있으면 불량 없음은 저장하지 않는다. 답은 편집기가 한다. */
  const confirmByKey = () => store(panels.current === 0);
  const addBox = (box: Box) => {
    if (!size) return Promise.resolve(null);
    return send('add', { box: pixelBox(box, size) });
  };
  /** 끌어서 고친 상자: 그 제안을 고르고 수정 중으로 바꾼다. Enter(또는 단추)로 채택한다. */
  const editProposal = (id: string, changed: Box) => {
    const target = ordered.find((p) => p.id === id);
    if (!target || !size) return;
    setSelected(id);
    setEditBox({ ...proposalBox(target, size), ...changed, id });
  };

  // 키보드: 입력 칸에 글자를 쓰는 중에는 가로채지 않는다. 사진 넘기기([ ])·종류(1–9)·사진 확인(C)·불량 없음(Shift+N)은
  // 편집기가 맡는다(모든 사진 화면에 같은 키).
  useLayoutEffect(() => {
    if (!enabled || paused || !batch) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.repeat || isTyping(e.target)) return;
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
    single: single && ordered.length > 1,
    setSingle,
    all,
    number: current ? all.findIndex((p) => p.id === current.id) + 1 : null,
    projectId,
    photoId,
    enabled,
    selected,
    select: (id: string | null) => {
      setEditBox(null);
      setSelected(id);
    },
    editBox,
    editProposal,
    busy: saving.has(batchKey),
    paused,
    ownBoxes,
    accept,
    reject,
    startEdit,
    commitEdit,
    cancelEdit: () => setEditBox(null),
    next,
    confirm,
    confirmByKey,
    panelDrawn,
    addBox,
    current,
  };
}
