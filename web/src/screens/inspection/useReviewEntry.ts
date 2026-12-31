import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router-dom';
import type { InspectionRow } from '../../api';

/** 긴 목록에서 연 사진을 닫으면 그 줄로 돌아간다. 확정으로 조건에서 빠졌으면 원래 높이를 유지한다. */
export function useReviewReturn(active: number | null, open: (id: number) => void) {
  const origin = useRef<{ id: number; top: number } | null>(null);
  // 자식 PageHeading이 제목으로 초점을 보낸 다음, 목록에서 직접 연 경우에만 해당 행으로 복귀한다.
  useEffect(() => {
    const to = origin.current;
    if (active !== null || !to) return;
    origin.current = null;
    const row = document.querySelector<HTMLElement>(`[data-inspection-row="${to.id}"]`);
    window.scrollTo({ top: to.top, behavior: 'instant' });
    if (!row) return;
    const rect = row.getBoundingClientRect();
    if (rect.top < 140 || rect.bottom > window.innerHeight)
      row.scrollIntoView({ block: 'center', behavior: 'instant' });
    row.querySelector('button')?.focus({ preventScroll: true });
  }, [active]);
  return (id: number) => {
    origin.current = { id, top: window.scrollY };
    open(id);
  };
}

/** 첫 화면의 "재검 N장 · 확인 시작"이 넘기는 주소 상태. 검사를 열자마자 한 장씩 확인으로 들어간다. */
export interface ReviewEntryState {
  review: true;
  photoId?: string;
}

export const reviewEntryState: ReviewEntryState = { review: true };

/**
 * 주소 상태에 review가 있으면 확정하지 않은 첫 사진으로 한 장씩 확인을 연다. 한 번만 연다
 * (확인을 닫은 뒤 목록이 다시 그려져도 다시 열지 않는다). 같은 화면의 링크로 다른 사진을 고르면 그 사진을 연다.
 */
export function useReviewEntry(
  rows: InspectionRow[],
  available: InspectionRow | undefined,
  open: (id: number) => void,
) {
  const location = useLocation();
  const state = location.state as Partial<ReviewEntryState> | null;
  const key = location.key;
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (done.current === key || !state?.review) return;
    const first = state.photoId ? rows.find((r) => r.id === Number(state.photoId)) : available;
    if (!first) return;
    done.current = key;
    open(first.id);
  }, [key, state, rows, available, open]);
}
