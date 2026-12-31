import { useRelease } from '../api/release';
import { release } from '../messages.release';

/**
 * 자동 합격을 열지 않는 버전에서만 보이는 문장. 사람이 할 일이 있으면 그 문장 다음에 놓는다.
 * said: 바로 앞에 보인 문장. 서버의 보류 사유가 이미 이 문장이면 되풀이하지 않는다.
 */
export function PassNote({
  className = 'small',
  said,
}: {
  className?: string;
  said?: string | null;
}) {
  if (useRelease().automaticPass || said?.includes(release.automaticPass)) return null;
  return <p className={className}>{release.automaticPass}</p>;
}

/** 라인 연동을 제공하지 않는 버전에서 그 자리에 보이는 문장. 고장이 아니므로 다시 시도 단추가 없다. */
export function LineNote() {
  return (
    <p className="small" role="status">
      {release.line}
    </p>
  );
}
