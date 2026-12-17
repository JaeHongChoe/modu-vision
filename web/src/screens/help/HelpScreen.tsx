import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { LinkButton } from '../../components/Button';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { help as M, pages } from '../../messages.help';
import { usePageTitle } from '../../usePageTitle';
import { ReopenGuide } from './FirstGuide';
import { ManualDocument } from './ManualDocument';
import { PictureRetry } from './ManualImage';
import { ManualPrint } from './ManualPrint';
import { hasPage, helpPath, loadPage, titleOf } from './manual';
import { parseMarkdown, plainText, type Block } from './markdown';
import './help.css';

type Loaded = { slug: string; blocks: Block[] } | { slug: string; error: true };

function sectionId(hash: string) {
  try {
    return decodeURIComponent(hash.slice(1));
  } catch {
    return '';
  }
}

/**
 * 사용 설명서 화면 (/help, /help/:page). 왼쪽은 설명서 목차와 이 쪽의 절, 오른쪽은 본문.
 * 머리글의 도움말 단추가 지금 화면의 쪽과 절(#앵커)을 새 탭으로 연다.
 */
export function HelpScreen() {
  const { page = '' } = useParams();
  const location = useLocation();
  const { hash } = location;
  const [reading, setReading] = useState<{ at: typeof location; id: string }>();
  const nav = useRef<HTMLElement>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [pictureRetry, setPictureRetry] = useState(0);
  const known = hasPage(page);

  useEffect(() => {
    if (!known) return;
    const request = new AbortController();
    void loadPage(page, request.signal)
      .then((text) => {
        if (!request.signal.aborted) setLoaded({ slug: page, blocks: parseMarkdown(text) });
      })
      .catch(() => {
        if (!request.signal.aborted) setLoaded({ slug: page, error: true });
      });
    return () => request.abort();
  }, [page, known, attempt]);

  const current = loaded && loaded.slug === page ? loaded : null;
  const blocks = current && 'blocks' in current ? current.blocks : null;
  const section = sectionId(hash);
  const found = blocks?.some((block) => block.kind === 'heading' && block.id === section);
  const title = useMemo(() => {
    const first = blocks?.find((b) => b.kind === 'heading' && b.level === 1);
    return first && first.kind === 'heading' ? plainText(first.children) : titleOf(page);
  }, [blocks, page]);
  usePageTitle(page ? `${title} · ${M.title}` : M.title);

  const highlighted = reading?.at === location ? reading.id : section;
  // 목차만 필요한 만큼 움직인다. 본문을 읽으면서 목차 항목에 키보드 초점을 둔 경우에는 그 위치를 보존한다.
  useLayoutEffect(() => {
    const menu = nav.current;
    if (!blocks || !menu || (reading?.at === location && menu.contains(document.activeElement)))
      return;
    const active = menu.querySelector<HTMLElement>('.help-outline [aria-current="location"]');
    const item = active ?? menu.querySelector<HTMLElement>('.help-pages [aria-current="page"]');
    if (!item) return;
    const head = active
      ? (menu.querySelector<HTMLElement>('.help-outline-head')?.offsetHeight ?? 0)
      : 0;
    const bounds = menu.getBoundingClientRect(),
      rect = item.getBoundingClientRect();
    if (rect.top < bounds.top + head + 8) menu.scrollTop += rect.top - bounds.top - head - 8;
    else if (rect.bottom > bounds.bottom - 8) menu.scrollTop += rect.bottom - bounds.bottom + 8;
  }, [blocks, highlighted, location, reading]);

  // 주소 이동과 일반 스크롤을 구분한다. 마지막 몇 절은 같은 위치에 보일 수 있으므로
  // 링크를 눌렀을 때는 사용자가 본문을 실제로 움직일 때까지 요청한 절을 유지한다.
  useEffect(() => {
    if (!blocks) return;
    const article = document.querySelector('article.help-doc');
    const target = found ? document.getElementById(section) : article?.querySelector('h1');
    if (!article || !(target instanceof HTMLElement) || !article.contains(target)) return;
    target.focus({ preventScroll: true });
    if (found) target.scrollIntoView({ block: 'start' });
    else window.scrollTo({ top: 0 });

    let moved = false;
    const stop = () => {
      moved = true;
    };
    const inputs = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const;
    inputs.forEach((e) => window.addEventListener(e, stop, { passive: true }));
    const header = document.querySelector('header.top');
    const position = () => target.getBoundingClientRect().top + window.scrollY;
    let alignedAt = window.scrollY;
    let titleAt = position();
    // 도우미 패널이나 그림이 늦게 열리면 브라우저가 스크롤 위치까지 보정한다.
    // 제목의 문서 내 위치도 바뀐 경우에만 그 보정을 따라가고, 직접 이동한 곳은 지킨다.
    const align = () => {
      if (!found || moved || (window.scrollY !== alignedAt && position() === titleAt)) return false;
      target.scrollIntoView({ block: 'start' });
      alignedAt = window.scrollY;
      titleAt = position();
      return true;
    };
    const observer = new ResizeObserver(align);
    observer.observe(article);
    if (header) observer.observe(header);

    const headings = Array.from(
      article.querySelectorAll<HTMLElement>('h2[id],h3[id],h4[id],h5[id],h6[id]'),
    );
    let visible = section;
    let frame = 0;
    const update = () => {
      frame = 0;
      if (window.scrollY === alignedAt || align()) return;
      moved = true;
      alignedAt = window.scrollY;
      const bottom =
        window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 1;
      const start = header?.getBoundingClientRect().bottom ?? 0;
      const targetTop = target.getBoundingClientRect().top;
      // 앞 문단을 조금 더 봐도 선택한 제목과 목차가 다른 절을 가리키지 않게 한다.
      const readingTarget =
        found &&
        document.activeElement === target &&
        targetTop >= start &&
        targetTop <= (start + window.innerHeight) / 2;
      let id = window.scrollY === 0 || readingTarget ? section : '';
      if (window.scrollY > 0 && !readingTarget) {
        for (const heading of headings) {
          if (!bottom && heading.getBoundingClientRect().top > start + 48) break;
          id = heading.id;
        }
      }
      if (id !== visible) {
        visible = id;
        setReading({ at: location, id });
      }
    };
    const follow = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    window.addEventListener('scroll', follow, { passive: true });
    return () => {
      inputs.forEach((e) => window.removeEventListener(e, stop));
      window.removeEventListener('scroll', follow);
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [blocks, location, found, section]);

  const goToPages = () => {
    const menu = nav.current;
    if (!menu) return;
    menu.scrollTop = 0;
    const link = menu.querySelector<HTMLElement>('.help-pages a[aria-current="page"]');
    link?.focus({ preventScroll: true });
    link?.scrollIntoView({ block: 'nearest' });
  };

  const outline = (blocks ?? []).filter(
    (b): b is Extract<Block, { kind: 'heading' }> => b.kind === 'heading' && b.level >= 2,
  );

  return (
    <section className="help-screen">
      <nav ref={nav} className="help-nav" aria-label={M.contents}>
        <p className="help-nav-title">{M.title}</p>
        <ol className="help-pages">
          <li>
            <Link to={helpPath('')} aria-current={page === '' ? 'page' : undefined}>
              {M.home}
            </Link>
          </li>
          {pages.map((p) => (
            <li key={p.slug}>
              <Link to={helpPath(p.slug)} aria-current={page === p.slug ? 'page' : undefined}>
                {p.title}
              </Link>
            </li>
          ))}
        </ol>
        {outline.length > 0 && (
          <>
            <div className="help-outline-head">
              <p className="help-nav-title">{M.onThisPage}</p>
              <LinkButton onClick={goToPages}>{M.pages}</LinkButton>
            </div>
            <ol className="help-outline">
              {outline.map((h) => (
                <li key={h.id} className={h.level > 2 ? 'help-subsection' : undefined}>
                  <Link
                    to={`#${encodeURIComponent(h.id)}`}
                    aria-current={highlighted === h.id ? 'location' : undefined}
                  >
                    {h.text}
                  </Link>
                </li>
              ))}
            </ol>
          </>
        )}
      </nav>
      <article className="help-doc">
        {!known ? (
          <>
            <h1 tabIndex={-1}>{M.missing}</h1>
            <p>{M.missingLead}</p>
          </>
        ) : current && 'error' in current ? (
          <ErrorBlock
            message={M.failed}
            onRetry={() => {
              setLoaded(null);
              setAttempt((n) => n + 1);
            }}
          />
        ) : blocks ? (
          <>
            <div className="help-tools">
              <ManualPrint key={location.key} retry={() => setPictureRetry((n) => n + 1)} />
              <ReopenGuide />
            </div>
            {hash && !found && (
              <p className="help-missing" role="status">
                {M.sectionMissing}
              </p>
            )}
            <PictureRetry.Provider value={pictureRetry}>
              <ManualDocument blocks={blocks} />
            </PictureRetry.Provider>
            <p className="help-offline">{M.offline}</p>
          </>
        ) : (
          <LoadingBlock text={M.loading} />
        )}
      </article>
    </section>
  );
}
