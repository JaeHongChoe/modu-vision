import { useLayoutEffect, useRef } from 'react';

/** 칸의 아래 끝이나 그곳에 붙어 있는 '방금 기록한 답' 줄에서 띄우는 간격 (px) */
const GAP = 12;

/**
 * 한 번 더 누르기를 기다리는 합격의 안내. 옆 칸이 짧아 단추 아래가 가려져 있으면 그 칸만 움직여 문장을 다 보인다.
 * 화면 전체는 움직이지 않는다: 사진이 화면 밖으로 밀리면 확정 보호가 두 번째 누름을 받지 않는다.
 */
export function ArmedNote({ id, text }: { id: string; text: string }) {
  const ref = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    const note = ref.current;
    const side = note?.closest('.review-side');
    if (!note || !side) return;
    const floor =
      side.querySelector('.check-last')?.getBoundingClientRect().top ??
      side.getBoundingClientRect().bottom - GAP;
    const hidden = note.getBoundingClientRect().bottom + GAP - floor;
    if (hidden > 0) side.scrollTop += hidden;
  }, []);
  return (
    <p className="small decide-armed" id={id} role="status" ref={ref}>
      {text}
    </p>
  );
}
