import { searchText } from '../../domain/searchText';
import { useState, type ReactNode } from 'react';
import { Button } from '../../components/Button';
import { exchange as M } from '../../messages.site';

type Entry = string | { name: string };
const nameOf = (entry: Entry) => (typeof entry === 'string' ? entry : entry.name);

/** 긴 목록도 끝까지 검색해서 확인할 수 있게 한다. */
export function FileRows<T extends Entry>({
  files,
  render,
  tools,
  filter,
  pairs,
  className = 'small',
}: {
  files: readonly T[];
  render?: (file: T) => ReactNode;
  tools?: (matched: readonly T[]) => ReactNode;
  filter?: { value: string; onChange: (value: string) => void };
  pairs?: boolean;
  className?: string;
}) {
  const [typed, setTyped] = useState('');
  const query = filter?.value ?? typed;
  const setQuery = filter?.onChange ?? setTyped;
  const [offset, setOffset] = useState(0);
  const limit = 10;
  const search = searchText(query.trim());
  const matched = search
    ? files.filter((file) => searchText(nameOf(file)).includes(search))
    : files;
  const count = matched.length;
  const first = offset < count ? offset : 0;
  const end = Math.min(first + limit, count);
  return (
    <div className="exchange-file-list">
      {(files.length > limit || query.length > 0) && (
        <div className="row">
          <input
            type="search"
            className="input"
            placeholder={M.filterFiles}
            aria-label={M.filterFiles}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setOffset(0);
            }}
          />
          <span className="small muted" role="status">
            {M.fileRange(first + 1, end, count, pairs)}
          </span>
          {count > limit * 2 && (
            <Button size="sm" disabled={!first} onClick={() => setOffset(0)}>
              {M.firstFiles}
            </Button>
          )}
          <Button size="sm" disabled={!first} onClick={() => setOffset(first - limit)}>
            {pairs ? M.previousPairs : M.previousFiles}
          </Button>
          <Button size="sm" disabled={end === count} onClick={() => setOffset(end)}>
            {pairs ? M.nextPairs : M.nextFiles}
          </Button>
          {count > limit * 2 && (
            <Button
              size="sm"
              disabled={end === count}
              onClick={() => setOffset(Math.floor((count - 1) / limit) * limit)}
            >
              {M.lastFiles}
            </Button>
          )}
        </div>
      )}
      {tools?.(matched)}
      {count > 0 && (
        <ol className={className} key={first} start={first + 1}>
          {matched.slice(first, end).map((file, i) => (
            <li key={first + i}>{render ? render(file) : nameOf(file)}</li>
          ))}
        </ol>
      )}
    </div>
  );
}
