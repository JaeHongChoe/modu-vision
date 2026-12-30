import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { dropHeldKey } from './personAct';
import { Pill } from './Tag';

export interface MenuItem {
  id: string;
  label: string;
  /** 항목 옆에 붙는 작은 표시 (예: 고급) */
  tag?: string;
  onSelect: () => void;
}

/**
 * 단추 하나로 여는 메뉴. 화살표 위·아래·Home·End로 옮기고 Enter·Space로 고르며 Esc나 바깥 누르기로 닫는다.
 * 닫으면 초점은 단추로 돌아간다. 항목을 고르면 메뉴를 닫은 뒤 onSelect를 부른다. 누르고 있는 키는 한 번만 받는다.
 */
export function MenuButton({
  label,
  ariaLabel,
  items,
  disabled = false,
  className,
  align = 'end',
}: {
  label: ReactNode;
  ariaLabel?: string;
  items: MenuItem[];
  disabled?: boolean;
  className?: string;
  align?: 'start' | 'end';
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', away);
    itemRefs.current[0]?.focus();
    return () => document.removeEventListener('pointerdown', away);
  }, [open]);

  const close = (refocus: boolean) => {
    setOpen(false);
    if (refocus) button.current?.focus();
  };
  const move = (delta: number | 'first' | 'last') => {
    const list = itemRefs.current.filter(Boolean) as HTMLButtonElement[];
    const at = list.indexOf(document.activeElement as HTMLButtonElement);
    const next =
      delta === 'first'
        ? 0
        : delta === 'last'
          ? list.length - 1
          : (at + delta + list.length) % list.length;
    list[next]?.focus();
  };

  if (disabled && open) setOpen(false);
  if (items.length === 0) return null;
  return (
    <div className={['menu-wrap', className].filter(Boolean).join(' ')} ref={root}>
      <button
        ref={button}
        type="button"
        className="btn sm menu-trigger"
        disabled={disabled}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={ariaLabel}
        onClick={() => {
          dropHeldKey();
          setOpen((v) => !v);
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' && !open) {
            e.preventDefault();
            setOpen(true);
          }
        }}
      >
        {label}
        <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" className="caret">
          <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
      </button>
      {open && (
        <div
          id={menuId}
          role="menu"
          className={`card menu-list ${align}`}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.preventDefault();
              e.stopPropagation();
              close(true);
            } else if (e.key === 'ArrowDown') {
              e.preventDefault();
              move(1);
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              move(-1);
            } else if (e.key === 'Home') {
              e.preventDefault();
              move('first');
            } else if (e.key === 'End') {
              e.preventDefault();
              move('last');
            } else if (e.key === 'Tab') {
              close(false);
            }
          }}
        >
          {items.map((item, i) => (
            <button
              key={item.id}
              ref={(el) => {
                itemRefs.current[i] = el;
              }}
              type="button"
              role="menuitem"
              tabIndex={-1}
              className="menu-item"
              onClick={() => {
                dropHeldKey();
                close(true);
                item.onSelect();
              }}
            >
              <span>{item.label}</span>
              {item.tag && <Pill>{item.tag}</Pill>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
