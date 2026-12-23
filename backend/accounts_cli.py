"""Local administration for the account store: first administrator, or lifting a sign-in block.

    python -m backend.accounts_cli --shared-auth-dir DIR --username NAME   # configure an administrator
    python -m backend.accounts_cli --shared-auth-dir DIR --unlock NAME     # forget wrong passwords for NAME

A team installation keeps its account store in "$MV_DATA/accounts".
"""
import argparse
import getpass
from pathlib import Path
from backend.engine.shared_accounts import AccountError, AccountStore


def main(argv=None):
    parser=argparse.ArgumentParser(description='Configure the first shared-server administrator or lift a sign-in block locally')
    parser.add_argument('--shared-auth-dir',required=True,type=Path)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--username')
    action.add_argument('--unlock',metavar='USERNAME',help='forget recorded wrong passwords for this account')
    args=parser.parse_args(argv)
    if args.unlock is not None:
        try:removed=AccountStore(args.shared_auth_dir/'accounts.sqlite').unlock(args.unlock)
        except AccountError:parser.error(f'계정을 찾을 수 없습니다: {args.unlock}')
        except (ValueError,OSError) as exc:parser.error(str(exc))
        print(f"{args.unlock} 계정의 로그인 차단을 해제했습니다(지운 실패 기록 {removed}건). 지금 다시 로그인할 수 있습니다.")
        return
    password=getpass.getpass('New administrator password (12+ characters): ')
    repeated=getpass.getpass('Repeat password: ')
    if password!=repeated:parser.error('Passwords differ')
    try:user=AccountStore(args.shared_auth_dir/'accounts.sqlite').bootstrap(args.username,password)
    except (ValueError,OSError) as exc:parser.error(str(exc))
    print(f"Administrator {user['username']} configured. Start the server with the same --shared-auth-dir.")


if __name__=='__main__':main()
