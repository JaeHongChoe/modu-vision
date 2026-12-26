import { useMemo } from 'react';
import { recoveryPrefix } from '../../domain/maskRecovery';
import { useAccount } from '../TeamSession';

/** 라벨링 화면에서 사람이 고른 것: 새 박스의 모양, 마지막으로 쓴 브러시 크기 */
export type ChoiceKind = 'box-shape' | 'brush-size';

export const choiceKey = (kind: ChoiceKind, project: string, owner?: string) =>
  `mv-label-${kind}:${recoveryPrefix(project, owner)}`;

/**
 * 한 사람이 한 프로젝트에서 고른 값. 이 브라우저에만 두고, 다른 사람이나 다른 프로젝트의 화면은 바꾸지 않는다.
 * 저장할 수 없는 브라우저에서는 이번 화면에서만 쓴다.
 */
export function usePersonChoice(kind: ChoiceKind, project: string) {
  const key = choiceKey(kind, project, useAccount()?.id);
  return useMemo(
    () => ({
      read: (): string | null => {
        try {
          return localStorage.getItem(key);
        } catch {
          return null;
        }
      },
      save: (value: string) => {
        try {
          localStorage.setItem(key, value);
        } catch {
          /* 저장 공간이 없으면 기억하지 않는다 */
        }
      },
    }),
    [key],
  );
}
