import type { ComponentPropsWithoutRef } from 'react';
import { serverFolders as M } from '../messages.inspect';

type Props = ComponentPropsWithoutRef<'select'> & { value: string; displayName?: string };

/** 기본 선택 상자는 긴 이름의 끝을 자릅니다. 같은 앞부분을 가진 폴더를 실행 전에 구별합니다. */
export function FolderSelect({ displayName, value, ...props }: Props) {
  const label = displayName ?? value;
  return (
    <>
      <select {...props} value={value} title={label || undefined} />
      {Array.from(label).length > 20 && (
        <span aria-hidden="true" className="folder-selected small">
          {M.selected} <bdi>{label}</bdi>
        </span>
      )}
    </>
  );
}
