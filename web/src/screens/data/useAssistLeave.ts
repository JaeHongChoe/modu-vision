import { pageCovered } from '../../domain/reviewKeys';
import { useEffect, useRef, useState } from 'react';
import { assist as M } from '../../messages.assist';

/**
 * 보조 도구를 켠 채 사진을 떠날 때 남은 제안을 어떻게 했는가.
 * stay: 떠나지 않는다(채택하는 중이거나 채택하지 못했다). go: 남은 제안이 없거나 채택했다.
 * void: 사진의 표시가 바뀌어 채택하지 않았다. left: 제안이 오기 전이거나 지금 채택할 수 없어 그대로 두었다.
 */
export type AssistLeave = 'stay' | 'go' | 'void' | 'left';

/** 채택하지 않고 떠났으면 도착한 사진에서 그 사진의 이름과 함께 알린다. 문장은 다음 동작까지 남는다. */
export function useAssistLeave() {
  const pending = useRef<() => Promise<AssistLeave>>(null);
  const [note, setNote] = useState('');
  useEffect(() => {
    if (!note) return;
    const clear = (e: Event) => {
      if (!(e instanceof KeyboardEvent && (e.repeat || pageCovered()))) setNote('');
    };
    window.addEventListener('pointerdown', clear, true);
    window.addEventListener('keydown', clear, true);
    return () => {
      window.removeEventListener('pointerdown', clear, true);
      window.removeEventListener('keydown', clear, true);
    };
  }, [note]);
  /** 이 사진을 떠나도 되는가 */
  const leave = async (file: string) => {
    const how = (await pending.current?.()) ?? 'go';
    if (how === 'stay') return false;
    setNote(how === 'go' ? '' : M.leaving[how](file));
    return true;
  };
  return { pending, note, leave };
}
