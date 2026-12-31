import { useState } from 'react';
import { Button } from './Button';

function names(value: unknown): string[] {
  return Array.isArray(value) && value.every((id) => typeof id === 'string') ? value : [];
}

function groups(removal: unknown) {
  const row = (removal ?? {}) as Record<string, unknown>;
  const all = names(row.allCorrectionIds);
  return [
    {
      title: '확인된 정정 통보의 판정 번호 전체',
      ids: all.length ? all : names(row.correctionIds),
    },
    {
      title: '기록을 읽을 수 없어 수신처에 잘못된 합격이 남아 있는지 확인하지 못한 판정 번호',
      ids: names(row.unverifiedDecisionIds),
    },
  ].filter(({ ids }) => ids.length);
}

export function changedDecisions(before: unknown, after: unknown) {
  const seen = new Set(groups(before).flatMap(({ ids }) => ids));
  const added = groups(after)
    .flatMap(({ ids }) => ids)
    .filter((id) => !seen.has(id));
  return added.length
    ? `확인 창을 연 뒤 확인할 판정이 ${added.length.toLocaleString('ko-KR')}건 추가되었습니다. 이 프로젝트의 검사를 잠시 중지하고 삭제 확인 창을 다시 여십시오.`
    : '';
}

export function CorrectionList({
  removal,
  receipt = false,
}: {
  removal: unknown;
  receipt?: boolean;
}) {
  const [status, setStatus] = useState('');
  const lists = groups(removal);
  if (!lists.length && !receipt) return null;
  const text = lists.map(({ title, ids }) => [title, ...ids].join('\n')).join('\n\n') + '\n';
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setStatus('판정 번호를 모두 복사했습니다.');
    } catch {
      setStatus('복사하지 못했습니다. 텍스트 파일로 저장하십시오.');
    }
  };
  const save = () => {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = '판정 번호.txt';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return (
    <>
      {lists.map(({ title, ids }) => (
        <details key={title} className="removal-corrections">
          <summary>
            {title} ({ids.length.toLocaleString('ko-KR')}건)
          </summary>
          <ul>
            {ids.map((id) => (
              <li key={id}>{id}</li>
            ))}
          </ul>
        </details>
      ))}
      {receipt && lists.length > 0 && (
        <div className="row">
          <Button size="sm" onClick={copy}>
            전체 복사
          </Button>
          <Button size="sm" onClick={save}>
            텍스트 파일로 저장
          </Button>
          <span role="status">{status}</span>
        </div>
      )}
      {receipt && (
        <p className="small">
          삭제 기록은 서버의 프로젝트 목록 폴더에 있는 deleted-projects.jsonl 파일에서 확인할 수
          있습니다.
        </p>
      )}
    </>
  );
}
