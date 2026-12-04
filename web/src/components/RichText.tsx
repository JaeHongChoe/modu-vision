import { Fragment } from 'react';

/** 문장 안의 `고정폭`과 **굵게**만 지원하는 아주 작은 표시기. 목록 데이터에 태그를 섞지 않으려고 쓴다. */
export function RichText({ text }: { text: string }) {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((part, i) => {
        if (part.startsWith('`') && part.endsWith('`') && part.length > 2)
          return (
            <span key={i} className="mono">
              {part.slice(1, -1)}
            </span>
          );
        if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
          return <b key={i}>{part.slice(2, -2)}</b>;
        return <Fragment key={i}>{part}</Fragment>;
      })}
    </>
  );
}
