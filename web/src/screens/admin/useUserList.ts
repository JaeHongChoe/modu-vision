import { useQuery } from '@tanstack/react-query';
import { session, type User } from '../../api/session';

interface UserPage {
  users: User[];
  sso?: { name: string; newAccounts: 'link' | 'approve' } | null;
}

// Account names have a stable order. Refuse partial lists if a page was repeated or shifted.
async function loadUsers() {
  const rows: User[] = [];
  const size = 100;
  const seen = new Set<string>();
  let page: UserPage;
  do {
    page = await session<UserPage>(
      rows.length ? 'users?limit=' + size + '&offset=' + rows.length : 'users',
    );
    for (const user of page.users) {
      if (seen.has(user.id)) throw new Error('duplicate_user_row');
      seen.add(user.id);
      rows.push(user);
    }
  } while (page.users.length === size);
  return { users: rows, sso: page.sso };
}

export function useUserList(actor: User | null) {
  return useQuery({
    queryKey: ['session-users', actor?.id],
    queryFn: loadUsers,
    enabled: !!actor?.administrator,
    retry: false,
    gcTime: 0,
  });
}
