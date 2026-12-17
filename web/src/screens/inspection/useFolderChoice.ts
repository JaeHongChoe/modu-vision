import { useEffect, useState } from 'react';

/** 첫 목록에서만 기본값을 정한다. 등록을 해제했을 때는 다른 폴더에 읽거나 쓰지 않도록 멈춘다. */
export function useFolderChoice(options: readonly string[], useFirst = true) {
  const [selected, select] = useState<string>();
  const first = options[0];
  useEffect(() => {
    if (useFirst && selected === undefined && first) select(first);
  }, [useFirst, selected, first]);
  const chosen = selected && options.includes(selected) ? selected : '';
  return { chosen, select, missing: chosen ? '' : selected || '' };
}
