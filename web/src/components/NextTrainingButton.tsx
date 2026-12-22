import {
  createContext,
  useContext,
  useLayoutEffect,
  useRef,
  type ComponentPropsWithoutRef,
} from 'react';
import { Button } from './Button';

export type TrainingLink = HTMLButtonElement | 'blocked' | null;
export const TrainingLinkContext = createContext<((value: TrainingLink) => void) | null>(null);

/** 위쪽의 학습도 아래의 다음 단추와 같은 준비 조건과 저장 절차를 거친다. */
export function NextTrainingButton(props: ComponentPropsWithoutRef<typeof Button>) {
  const share = useContext(TrainingLinkContext);
  const button = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    if (!share) return;
    share(props.disabled ? 'blocked' : button.current);
    return () => share(null);
  }, [share, props.disabled]);
  return <Button {...props} ref={button} />;
}
