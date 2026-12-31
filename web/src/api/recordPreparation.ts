import { ApiError } from './types';

/** 서버가 제한된 시간 안에 화면 전체의 답을 만들지 못했다. 기록의 상태에 대해서는 아무것도 말하지 않는다. */
export const notInTime = (error: unknown) =>
  error instanceof ApiError && error.code === 'page_not_in_time';

/** 기다리면 답이 온다: 기록을 정리하는 중이거나 이번에 시간이 모자랐다 */
export const preparingRecords = (error: unknown) =>
  (error instanceof ApiError && error.code === 'records_preparing') || notInTime(error);

export const PREPARATION_WAIT = 5_000;

// 읽기만 다시 시도한다. 대기 중에는 failureReason으로 준비 안내를 보이고 같은 조회와 위치를 유지한다.
export const waitForRecords = {
  retry: (_: number, error: Error) => preparingRecords(error),
  retryDelay: PREPARATION_WAIT,
};
