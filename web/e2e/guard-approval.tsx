import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { RunTimeline } from '../src/assistant/RunTimeline';
import { emptyTimeline, foldEvents } from '../src/assistant/timeline';

// 도우미가 요청한 합격 승인을 실제 화면으로 표시한다. 승인 결과만 가로챈다.
const policyRevision = 'a'.repeat(64);
const timeline = foldEvents(emptyTimeline(), [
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
      decision: 'OK',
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
        previous: 'NG',
        initial: 'REVIEW',
        initialClass: false,
        needsReview: false,
        inherited: false,
        reviewAfterUndo: false,
      },
    },
  },
]);

createRoot(document.getElementById('root')!).render(
  <MemoryRouter>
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
  </MemoryRouter>,
);
