import { useLayoutEffect, useRef } from 'react';

/** 스크롤되는 칸의 아래 끝에서 띄우는 간격 (px) */
const GAP = 12;

/**
 * 한 번 더 누르기를 기다리는 합격의 안내. 안내가 든 칸이 짧아 가려져 있으면 그 칸만 움직여 문장을 다 보인다.
 * 화면 전체는 움직이지 않는다: 사진이 화면 밖으로 밀리면 확정 보호가 두 번째 누름을 받지 않는다.
 */
export function ArmedNote({ id, text }: { id: string; text: string }) {
  const ref = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    const note = ref.current;
    const side = note?.closest('.review-side');
    // 옆 칸의 아래 끝에 붙은 자리(.check-dock)에서는 늘 보인다.
    if (!note || !side || note.closest('.check-dock')) return;
    let box = note.parentElement;
    while (box && box !== side && box.scrollHeight <= box.clientHeight) box = box.parentElement;
    if (!box) return;
    const hidden = note.getBoundingClientRect().bottom + GAP - box.getBoundingClientRect().bottom;
    if (hidden > 0) box.scrollTop += hidden;
  }, []);
  return (
    <p className="small decide-armed" id={id} role="status" ref={ref}>
      {text}
    </p>
  );
}
