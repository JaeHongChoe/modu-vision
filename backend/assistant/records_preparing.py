"""The server answers a project's requests with 503 while it prepares the project's records: it compares them with the
inspections after a start or after damage, or puts the earlier decisions in order. A run that meets this ends there and says
so. Nothing of the refused request was stored, and the same request works a little later."""
from fastapi import HTTPException

REASON = "assistant_records_preparing"
CODES = ("upgrade_check_running", "records_preparing")   # ``carried.CHECK_RUNNING``, ``held_now``
MESSAGE = ("서버가 이 프로젝트의 기록을 정리하는 중이어서 요청을 실행하지 않았습니다. 바뀐 내용은 없습니다. "
           "잠시 뒤 같은 요청을 다시 보내십시오.")
# Something that this run asked for before was carried out, or may have been: only the last act is known to be without effect.
AFTER_EARLIER = ("서버가 이 프로젝트의 기록을 정리하는 중이어서 마지막 작업을 실행하지 않았습니다. 이 작업으로 바뀐 내용은 없습니다. "
                 "앞서 요청한 작업의 결과는 작업 기록에서 확인하고, 잠시 뒤 남은 작업을 다시 요청하십시오.")


class RecordsPreparing(HTTPException):
    reason = REASON
    message = MESSAGE
    after_earlier = AFTER_EARLIER

    def __init__(self):
        super().__init__(503, self.message)


class PageNotInTime(RecordsPreparing):
    reason = "assistant_page_not_in_time"
    message = "서버가 제한된 시간 안에 내용을 읽지 못했습니다. 바뀐 내용은 없습니다. 잠시 뒤 같은 요청을 다시 보내십시오."
    after_earlier = ("서버가 제한된 시간 안에 내용을 읽지 못했습니다. 이번 조회로 바뀐 내용은 없습니다. "
                     "잠시 뒤 조회를 다시 요청하십시오.")


def refused(status, code):
    """These refusals have no effect. A read timeout says nothing about the records."""
    if status == 503 and code == "page_not_in_time":
        raise PageNotInTime() from None
    if status == 503 and code in CODES:
        raise RecordsPreparing() from None


def refused_response(response):
    if response.status_code == 503:
        try:
            answer = response.json()
        except ValueError:
            return
        code = answer.get("code") if isinstance(answer, dict) else None
        if code != "page_not_in_time" or response.request.method == "GET":
            refused(503, code)
