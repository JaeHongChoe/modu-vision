import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import type { ServerCertificate } from '../../api/generated';
import { WarningBox } from '../../components/Warning';
import { certificate as M } from '../../messages.certificate';
import { helpPath } from '../help/manual';

const HOUR = 3_600_000;

/** 만료 30일 전부터 관리 요약의 맨 위에 보인다. 읽지 못해도 요약의 다른 항목은 그대로 보인다. */
export function CertificateNotice() {
  const found = useQuery({
    queryKey: ['serverCertificate'],
    queryFn: async ({ signal }): Promise<ServerCertificate> => {
      const response = await fetch('/api/v2/server/certificate', { signal });
      if (!response.ok) throw new Error(M.failed);
      return response.json();
    },
    retry: false,
    refetchInterval: HOUR,
  });
  if (found.isError) return <p className="small muted">{M.failed}</p>;
  const title = found.data && M.title(found.data);
  if (!found.data || !title) return null;
  return (
    <WarningBox tone="warn" title={title} body={M.body(found.data.state)}>
      <Link className="btn sm" to={helpPath('windows-clients', '인증서가-끝나기-전에-바꾸기')}>
        {M.help}
      </Link>
    </WarningBox>
  );
}
