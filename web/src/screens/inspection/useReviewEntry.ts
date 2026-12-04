import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router-dom';
import type { InspectionRow } from '../../api';
import { isPending } from '../../domain/inspection';

/** 첫 화면의 "재검 N장 · 확인 시작"이 넘기는 주소 상태. 검사를 열자마자 한 장씩 확인으로 들어간다. */
export interface ReviewEntryState {
  review: true;
  photoId?: string;
}

export const reviewEntryState: ReviewEntryState = { review: true };

/**
 * 주소 상태에 review가 있으면 확정하지 않은 첫 사진으로 한 장씩 확인을 연다. 한 번만 연다
 * (확인을 닫은 뒤 목록이 다시 그려져도 다시 열지 않는다).
 */
export function useReviewEntry(rows: InspectionRow[], open: (id: number) => void) {
  const state = useLocation().state as Partial<ReviewEntryState> | null;
  const done = useRef(false);
  useEffect(() => {
    if (done.current || !state?.review) return;
    const first = state.photoId
      ? rows.find((r) => r.id === Number(state.photoId))
      : rows.find(isPending);
    if (!first) return;
    done.current = true;
    open(first.id);
  }, [state, rows, open]);
}
