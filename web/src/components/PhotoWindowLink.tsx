import type { MouseEvent, ReactNode } from 'react';

/**
 * 사진만 여는 창에 파일 이름을 제목으로 단다. 사진 주소에는 이름이 없어 브라우저는 창마다 같은 제목을 붙인다.
 * 창을 막았거나 새 탭 단축키로 열면 브라우저가 링크를 그대로 연다.
 */
function openNamed(event: MouseEvent<HTMLAnchorElement>, name: string) {
  if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const opened = window.open(event.currentTarget.href, '_blank');
  if (!opened) return;
  event.preventDefault();
  opened.addEventListener('load', () => {
    opened.document.title = name;
  });
}

export function PhotoWindowLink({
  href,
  name,
  children,
}: {
  href: string;
  name: string;
  children: ReactNode;
}) {
  return (
    <a
      className="small"
      href={href}
      target="_blank"
      rel="noreferrer"
      onClick={(event) => openNamed(event, name)}
    >
      {children}
    </a>
  );
}
