/**
 * 설명서(docs/manual)에 쓰는 마크다운만 읽는 작은 해석기. HTML을 만들지 않고 구조만 돌려준다:
 * 화면은 이 구조를 React 요소로 그리므로 문서 안의 글자가 마크업으로 해석되지 않는다.
 * 지원: 제목(#~####), 문단, 순서·비순서 목록(들여쓰기로 중첩), 표, 코드 블록, 가로줄, 인용,
 * 줄 안의 `코드`, **굵게**, [링크](주소), ![그림](주소), <https://주소>.
 */

export type Inline =
  | { kind: 'text'; text: string }
  | { kind: 'code'; text: string }
  | { kind: 'strong'; children: Inline[] }
  | { kind: 'link'; href: string; children: Inline[] }
  | { kind: 'image'; src: string; alt: string };

export type Block =
  | { kind: 'heading'; level: number; id: string; children: Inline[]; text: string }
  | { kind: 'paragraph'; children: Inline[] }
  | { kind: 'list'; ordered: boolean; start: number; items: Block[][] }
  | {
      kind: 'table';
      head: Inline[][];
      align: ('left' | 'center' | 'right' | null)[];
      rows: Inline[][][];
    }
  | { kind: 'code'; lang: string; text: string }
  | { kind: 'quote'; children: Block[] }
  | { kind: 'rule' };

/** GitHub와 같은 제목 앵커: 소문자, 글자·숫자·공백·하이픈·밑줄만 남기고 공백을 하이픈으로 */
export function slugify(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\p{M} _-]/gu, '')
    .replace(/ /g, '-');
}

export function plainText(nodes: Inline[]): string {
  return nodes
    .map((n) =>
      n.kind === 'text' || n.kind === 'code'
        ? n.text
        : n.kind === 'image'
          ? n.alt
          : plainText(n.children),
    )
    .join('');
}

const LIST = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const FENCE = /^\s*(```|~~~)\s*([\w-]*)\s*$/;
const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const TABLE_SEP = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/;

function indentOf(line: string): number {
  const m = /^\s*/.exec(line);
  return (m?.[0] ?? '').replace(/\t/g, '    ').length;
}

function splitRow(line: string): string[] {
  let s = line.trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
  const cells: string[] = [];
  let cur = '';
  let code = false;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === '\\' && s[i + 1] === '|') {
      cur += '|';
      i++;
    } else if (c === '`') {
      code = !code;
      cur += c;
    } else if (c === '|' && !code) {
      cells.push(cur.trim());
      cur = '';
    } else cur += c;
  }
  cells.push(cur.trim());
  return cells;
}

export function parseInline(text: string): Inline[] {
  const out: Inline[] = [];
  let buf = '';
  const flush = () => {
    if (buf) out.push({ kind: 'text', text: buf });
    buf = '';
  };
  let i = 0;
  while (i < text.length) {
    const rest = text.slice(i);
    const c = text[i];
    if (c === '\\' && i + 1 < text.length && /[\\`*_[\]()#+\-.!<>|]/.test(text[i + 1] ?? '')) {
      buf += text[i + 1];
      i += 2;
      continue;
    }
    if (c === '`') {
      const ticks = /^`+/.exec(rest)?.[0] ?? '`';
      const end = text.indexOf(ticks, i + ticks.length);
      if (end > 0) {
        flush();
        out.push({ kind: 'code', text: text.slice(i + ticks.length, end).trim() });
        i = end + ticks.length;
        continue;
      }
    }
    if (rest.startsWith('**')) {
      const end = text.indexOf('**', i + 2);
      if (end > i + 2) {
        flush();
        out.push({ kind: 'strong', children: parseInline(text.slice(i + 2, end)) });
        i = end + 2;
        continue;
      }
    }
    const image = /^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/.exec(rest);
    if (image) {
      flush();
      out.push({ kind: 'image', alt: image[1] ?? '', src: image[2] ?? '' });
      i += image[0].length;
      continue;
    }
    if (c === '[') {
      const link = matchLink(rest);
      if (link) {
        flush();
        out.push({ kind: 'link', href: link.href, children: parseInline(link.label) });
        i += link.length;
        continue;
      }
    }
    const auto = /^<(https?:\/\/[^>\s]+)>/.exec(rest);
    if (auto) {
      flush();
      out.push({
        kind: 'link',
        href: auto[1] ?? '',
        children: [{ kind: 'text', text: auto[1] ?? '' }],
      });
      i += auto[0].length;
      continue;
    }
    buf += c;
    i++;
  }
  flush();
  return out;
}

/** [글자](주소): 글자 안의 대괄호와 `코드` 안의 괄호를 허용한다 */
function matchLink(rest: string): { label: string; href: string; length: number } | null {
  let depth = 0;
  let code = false;
  let close = -1;
  for (let j = 0; j < rest.length; j++) {
    const ch = rest[j];
    if (ch === '`') code = !code;
    if (code) continue;
    if (ch === '[') depth++;
    else if (ch === ']' && --depth === 0) {
      close = j;
      break;
    }
  }
  if (close < 0 || rest[close + 1] !== '(') return null;
  const end = rest.indexOf(')', close + 2);
  if (end < 0) return null;
  const href =
    rest
      .slice(close + 2, end)
      .trim()
      .split(/\s+/)[0] ?? '';
  return { label: rest.slice(1, close), href, length: end + 1 };
}

/** 문서 전체. 같은 제목이 다시 나오면 GitHub처럼 -1, -2를 붙인다. */
export function parseMarkdown(source: string): Block[] {
  const seen = new Map<string, number>();
  return parseBlocks(source.replace(/\r\n?/g, '\n').split('\n'), seen);
}

function parseBlocks(lines: string[], seen: Map<string, number>): Block[] {
  const blocks: Block[] = [];
  let i = 0;
  const isBlank = (l: string | undefined) => l === undefined || l.trim() === '';
  const startsBlock = (l: string, next?: string) =>
    HEADING.test(l) ||
    FENCE.test(l) ||
    LIST.test(l) ||
    /^\s*>/.test(l) ||
    /^\s*(-{3,}|\*{3,})\s*$/.test(l) ||
    (l.includes('|') && next !== undefined && TABLE_SEP.test(next));
  while (i < lines.length) {
    const line = lines[i] as string;
    if (isBlank(line)) {
      i++;
      continue;
    }
    const fence = FENCE.exec(line);
    if (fence) {
      const indent = indentOf(line);
      const body: string[] = [];
      i++;
      while (i < lines.length && !new RegExp(`^\\s*${fence[1]}\\s*$`).test(lines[i] as string)) {
        body.push((lines[i] as string).slice(Math.min(indent, indentOf(lines[i] as string))));
        i++;
      }
      i++;
      blocks.push({ kind: 'code', lang: fence[2] ?? '', text: body.join('\n') });
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      const children = parseInline(heading[2] ?? '');
      const text = plainText(children);
      const base = slugify(text);
      const n = seen.get(base) ?? 0;
      seen.set(base, n + 1);
      blocks.push({
        kind: 'heading',
        level: (heading[1] ?? '#').length,
        id: n ? `${base}-${n}` : base,
        children,
        text,
      });
      i++;
      continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) {
      blocks.push({ kind: 'rule' });
      i++;
      continue;
    }
    if (line.includes('|') && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1] as string)) {
      const head = splitRow(line).map(parseInline);
      const align = splitRow(lines[i + 1] as string).map((cell) =>
        cell.startsWith(':') && cell.endsWith(':')
          ? 'center'
          : cell.endsWith(':')
            ? 'right'
            : cell.startsWith(':')
              ? 'left'
              : null,
      );
      i += 2;
      const rows: Inline[][][] = [];
      while (i < lines.length && !isBlank(lines[i]) && (lines[i] as string).includes('|')) {
        const cells = splitRow(lines[i] as string);
        rows.push(head.map((_, k) => parseInline(cells[k] ?? '')));
        i++;
      }
      blocks.push({ kind: 'table', head, align, rows });
      continue;
    }
    if (/^\s*>/.test(line)) {
      const body: string[] = [];
      while (i < lines.length && /^\s*>/.test(lines[i] as string)) {
        body.push((lines[i] as string).replace(/^\s*>\s?/, ''));
        i++;
      }
      blocks.push({ kind: 'quote', children: parseBlocks(body, seen) });
      continue;
    }
    const item = LIST.exec(line);
    if (item) {
      const base = indentOf(line);
      const ordered = /\d/.test(item[2] ?? '');
      const start = ordered ? parseInt(item[2] ?? '1', 10) : 1;
      const items: Block[][] = [];
      while (i < lines.length) {
        if (isBlank(lines[i])) {
          // 항목 사이의 빈 줄: 같은 단계의 다음 항목이 오면 같은 목록이다
          let j = i;
          while (j < lines.length && isBlank(lines[j])) j++;
          const after = j < lines.length ? LIST.exec(lines[j] as string) : null;
          if (
            !after ||
            indentOf(lines[j] as string) !== base ||
            /\d/.test(after[2] ?? '') !== ordered
          )
            break;
          i = j;
        }
        const m = LIST.exec(lines[i] as string);
        if (!m || indentOf(lines[i] as string) !== base || /\d/.test(m[2] ?? '') !== ordered) break;
        const current = lines[i] as string;
        const column = current.length - (m[3] ?? '').length;
        const body = [m[3] ?? ''];
        i++;
        while (i < lines.length) {
          const next = lines[i] as string;
          const indent = indentOf(next);
          if (isBlank(next)) {
            // 빈 줄 뒤에 같은 항목의 들여쓴 내용이 이어지면 그 항목에 넣는다
            const after = lines.slice(i + 1).find((l) => !isBlank(l));
            if (after !== undefined && indentOf(after) >= column) {
              body.push('');
              i++;
              continue;
            }
            break;
          }
          if (indent >= column) body.push(next.slice(column));
          else if (indent > base && LIST.test(next)) body.push(next.slice(indent));
          else if (LIST.test(next) || startsBlock(next, lines[i + 1])) break;
          else body.push(next.trim()); // 들여쓰지 않고 이어지는 줄
          i++;
        }
        items.push(parseBlocks(body, seen));
      }
      blocks.push({ kind: 'list', ordered, start, items });
      continue;
    }
    const text: string[] = [line.trim()];
    i++;
    while (
      i < lines.length &&
      !isBlank(lines[i]) &&
      !startsBlock(lines[i] as string, lines[i + 1])
    ) {
      text.push((lines[i] as string).trim());
      i++;
    }
    blocks.push({ kind: 'paragraph', children: parseInline(text.join(' ')) });
  }
  return blocks;
}

/** 문서 안의 제목 앵커 전부 (설명서 연결표가 가리키는 곳이 있는지 시험할 때 쓴다) */
export function headingIds(blocks: Block[]): string[] {
  const ids: string[] = [];
  const visit = (list: Block[]) => {
    for (const b of list) {
      if (b.kind === 'heading') ids.push(b.id);
      else if (b.kind === 'list') b.items.forEach(visit);
      else if (b.kind === 'quote') visit(b.children);
    }
  };
  visit(blocks);
  return ids;
}
