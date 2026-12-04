import type { TaskKind } from '../api/types';

const PATHS: Record<TaskKind, React.ReactNode> = {
  /** 양품/불량: 점검표 */
  goodbad: (
    <>
      <rect x="4" y="3.5" width="16" height="17" rx="2" />
      <path d="M8 9l1.8 1.8L13 7.5M8 16h8" />
    </>
  ),
  /** 종류 분류: 겹친 네모 */
  kinds: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </>
  ),
  /** 문자 읽기: 글자 줄과 읽는 틀 */
  reading: (
    <>
      <path d="M4 8V5h3M17 5h3v3M20 16v3h-3M7 19H4v-3" />
      <path d="M8 15v-5M8 10h2.5M13 15v-5l3 5v-5" />
    </>
  ),
  /** 사진 복원: 흐린 사진에서 또렷한 사진으로 */
  enhancement: (
    <>
      <rect x="3.5" y="5" width="17" height="14" rx="2" />
      <path d="M7 15l3-3.5 2.5 2.5 2-2.5 2.5 3.5" />
      <path d="M17.5 8.5h.01" />
    </>
  ),
  anomaly: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M5 12h4l2-4 2 8 2-4h4" />
    </>
  ),
  /** 영역 분할: 칠한 윤곽 */
  segmentation: (
    <>
      <path d="M5 15c0-5 3-9 7-9s7 3 7 7-3 6-6 6c-3 0-3-2-5-2-2 0-3 0-3-2z" />
      <path d="M10 12l2 2 3-4" />
    </>
  ),
  /** 위치 검출: 모서리 표시가 있는 박스 */
  location: (
    <>
      <path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3" />
      <circle cx="12" cy="12" r="2.5" />
    </>
  ),
};

/** 검사 유형 카드의 선 아이콘 */
export function TaskIcon({ task }: { task: TaskKind }) {
  return (
    <span className="art" aria-hidden="true">
      <svg
        width="22"
        height="22"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {PATHS[task]}
      </svg>
    </span>
  );
}
