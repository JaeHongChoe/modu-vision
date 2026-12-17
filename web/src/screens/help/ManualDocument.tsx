import { memo, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { help as M } from '../../messages.help';
import { ManualImage } from './ManualImage';
import type { Block, Inline } from './markdown';
import { helpPath, resolveLink } from './manual';

/** 해석한 설명서를 React 요소로 그린다. 문서의 글자는 모두 글자로만 들어간다 (HTML로 해석하지 않음). */
export const ManualDocument = memo(function ManualDocument({ blocks }: { blocks: Block[] }) {
  return <>{blocks.map((b, i) => renderBlock(b, i))}</>;
});

function renderBlock(block: Block, key: number): ReactNode {
  switch (block.kind) {
    case 'heading': {
      const Tag = `h${Math.min(6, block.level)}` as 'h1';
      return (
        <Tag key={key} id={block.id} tabIndex={-1}>
          {renderInline(block.children)}
        </Tag>
      );
    }
    case 'paragraph': {
      const only = block.children.length === 1 && block.children[0]?.kind === 'image';
      return only ? (
        <ManualImage key={key} node={block.children[0] as Extract<Inline, { kind: 'image' }>} />
      ) : (
        <p key={key}>{renderInline(block.children)}</p>
      );
    }
    case 'list': {
      const items = block.items.map((item, k) => (
        <li key={k}>{item.map((b, j) => renderTight(b, j, item.length))}</li>
      ));
      return block.ordered ? (
        <ol key={key} start={block.start === 1 ? undefined : block.start}>
          {items}
        </ol>
      ) : (
        <ul key={key}>{items}</ul>
      );
    }
    case 'table':
      return (
        <div
          key={key}
          className="help-table"
          role="region"
          aria-label={tableLabel(block)}
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                {block.head.map((cell, k) => (
                  <th key={k} scope="col" style={align(block.align[k])}>
                    {renderInline(cell)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((cell, k) => (
                    <td key={k} style={align(block.align[k])}>
                      {renderInline(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case 'code':
      return (
        <pre key={key} className="help-code" tabIndex={0}>
          <code>{block.text}</code>
        </pre>
      );
    case 'quote':
      return <blockquote key={key}>{block.children.map((b, j) => renderBlock(b, j))}</blockquote>;
    case 'rule':
      return <hr key={key} />;
  }
}

/** 목록 항목 안의 한 문단은 <p> 없이 그린다 (줄 간격이 벌어지지 않게) */
function renderTight(block: Block, key: number, count: number): ReactNode {
  if (count === 1 && block.kind === 'paragraph' && block.children[0]?.kind !== 'image')
    return <span key={key}>{renderInline(block.children)}</span>;
  return renderBlock(block, key);
}

function tableLabel(block: Extract<Block, { kind: 'table' }>): string {
  return block.head
    .map((cell) => cell.map((n) => ('text' in n ? n.text : '')).join(''))
    .join(' · ');
}

const align = (a: 'left' | 'center' | 'right' | null | undefined) =>
  a ? { textAlign: a } : undefined;

function renderInline(nodes: Inline[]): ReactNode {
  return nodes.map((n, i) => {
    switch (n.kind) {
      case 'text':
        return n.text;
      case 'code':
        return <code key={i}>{n.text}</code>;
      case 'strong':
        return <strong key={i}>{renderInline(n.children)}</strong>;
      case 'image':
        return <ManualImage key={i} node={n} inline />;
      case 'link': {
        const target = resolveLink(n.href);
        const label = renderInline(n.children);
        if (target.kind === 'page')
          return (
            <Link key={i} to={helpPath(target.slug, target.anchor)}>
              {label}
            </Link>
          );
        if (target.kind === 'anchor')
          return (
            <Link key={i} to={`#${encodeURIComponent(target.anchor)}`}>
              {label}
            </Link>
          );
        if (target.kind === 'external')
          return (
            <a key={i} href={target.href} target="_blank" rel="noreferrer noopener">
              {label}
              <span className="sr">{` (${M.external})`}</span>
            </a>
          );
        return (
          <span key={i} className="help-repo" title={M.repoDoc(n.href)}>
            {label}
          </span>
        );
      }
    }
  });
}
