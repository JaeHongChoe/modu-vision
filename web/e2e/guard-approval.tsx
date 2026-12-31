import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { RunTimeline } from '../src/assistant/RunTimeline';
import { emptyTimeline, foldEvents } from '../src/assistant/timeline';
import type { ServerEvent } from '../src/assistant/types';

// 도우미가 요청한 승인을 실제 화면으로 표시한다. 승인 결과만 가로챈다. 합격은 카드가 없으므로 불합격을 쓴다.
// 주소 끝이 #plain이면 사진이 없는 카드(이름표 만들기)를 표시한다.
const policyRevision = 'a'.repeat(64);
const plain: ServerEvent = {
  type: 'approval',
  requestId: 'plain',
  text: '이름표를 만드시겠습니까?',
  tool: 'create_label',
  target: {
    project_id: 'demo',
    name: '긁힘',
    writeChange: { lines: ['이름표 ‘긁힘’을 추가합니다.'] },
  },
};
const decision: ServerEvent[] = [
  {
    type: 'approval',
    requestId: 'check',
    text: '판정 변경',
    tool: 'review_inspection',
    target: {
      project_id: 'demo',
      jid: 'd'.repeat(32),
      pid: 2,
      recordDigest: 'b'.repeat(64),
      override: true,
      revision: 1,
      policyRevision,
      decision: 'NG',
      closureReason: null,
      review: {
        photoName: '사진.png',
        modelId: 'job_abcdef0123',
        revision: 1,
        policyRevision,
        mode: 'inspection',
        trial: false,
        watch: false,
        processingFailed: false,
        imageAvailable: true,
        previous: 'OK',
        initial: 'REVIEW',
        initialClass: false,
        needsReview: false,
        inherited: false,
        reviewAfterUndo: false,
        outcome: { verdict: 'NG', secondCheck: null },
      },
    },
  },
];
const timeline = foldEvents(emptyTimeline(), location.hash === '#plain' ? [plain] : decision);

createRoot(document.getElementById('root')!).render(
  <MemoryRouter>
    {/* 도우미 창에서 카드가 놓이는 스크롤 칸. 승인은 이 칸에서 글의 끝이 보인 뒤에 받는다. */}
    <div className="ap-body">
      <RunTimeline
        timeline={timeline}
        state="approval"
        project="demo"
        projectName="검사"
        choices={{}}
        isAdmin={false}
        unavailable={false}
        onAnswer={async () => null}
        onDecide={async (_, approve, visibleMs) => {
          document.body.dataset.visible = String(visibleMs);
          if (approve) document.body.dataset.approved = String(performance.now());
          return null;
        }}
        onAttach={async () => true}
        onStopTraining={async () => null}
        trainingJob={null}
        settingsHref="/admin/assistant"
      />
    </div>
  </MemoryRouter>,
);
