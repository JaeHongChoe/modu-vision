"""What a person does on its own page only (R148, AD-15).

The assistant makes no card for an act after which an inspected part counts as passed and did not before, the acted-on
one or another (``releases``), or that ends a hold of the operating model (``model_hold``), for the designation of an operating model, for a release of the automatic-pass
exception, and for any value of a project setting under which a pass is easier than under the one in force
(``settings_preview.EASIER``). Nor for an act for which the page makes a person type a reason (AD-15): a reason that the
model proposes, or a piece of the request, is not the person's. The run ends with a sentence that names what was meant,
and the panel links to the page.
The sentence and the place go to the person only: neither is handed to the provider.
"""
from fastapi import HTTPException

REASON = "assistant_own_page"
MISSED = "assistant_missed_defect"
MAX_PHOTOS = 200   # the photos a link selects on the board, as many as the link of a card does
MODEL = "operate/model"
RESULT = "result"
SECOND_CHECK = "settings#second-check"
PASS_TARGETS = "settings#pass-targets"
MEMBERS = "settings#project-members"
DATA = "data"
DRIFT = "operate/drift"
RUNS = "operate/inspect"


class OwnPage(HTTPException):
    """``place``: the page, on the review screens the one photo or line record, on the page of the photos those to
    select (``photos``) or the one to open (``open``), and on Today the question to answer (``question``)."""

    def __init__(self, text, code=REASON, **place):
        super().__init__(409, text)
        self.code, self.place = code, place


def photo_pass(run, photo, name):
    return OwnPage(f"사진 ‘{name}’의 합격은 도우미에서 기록하지 않습니다. 검토 화면에서 사진을 확인한 뒤 직접 확정하십시오.",
                   screen="photo", run=run, photo=photo)


def line_pass(decision, name, photo):
    """``photo``: the record is decided on its photo. Otherwise whoever checked the part itself decides it."""
    seen = "사진을" if photo else "부품을"
    return OwnPage(f"라인 기록 ‘{name}’의 합격은 도우미에서 기록하지 않습니다. "
                   f"라인 재검 화면에서 {seen} 확인한 뒤 직접 확정하십시오.", screen="line", decision=decision)


# What the person asked for, where it is done instead, and the word for doing it.
RELEASING = {
    "undo_inspection": ("이 판정을 되돌리면", "되돌리지"),
    "review_inspection": ("이 판정을 기록하면", "기록하지"),
    "review_region": ("이 영역의 확인 결과를 저장하면", "저장하지"),
    "confirm_line": ("이 라인 기록의 판정을 바꾸면", "바꾸지"),
    "delete_inspection": ("이 검사를 삭제하면", "삭제하지"),
}


def releases(name, target, found=None, *, many=False):
    """``found``: what would count as passed by the act (``pass_releases.released``). None: nobody can say it now
    (``pass_releases.UNSURE``), and no card promises that nothing does. ``many``: there are too many records to
    ask it of (``pass_releases.MANY``)."""
    from backend.api.v2.pass_releases import told

    act, refused = RELEASING[name]
    if name == "confirm_line":
        where, place = "라인 재검 화면", dict(screen="line", decision=target["decision_id"])
    elif name == "delete_inspection":
        where, place = "검사 화면", dict(screen=RUNS)
    else:
        where, place = "검토 화면", dict(screen="photo", run=target["jid"], photo=int(target["pid"]))
    if many:
        return OwnPage("확인할 판정 기록이 많아 이 작업으로 합격이 되는 사진이나 라인 기록을 미리 계산하지 않습니다. "
                       f"도우미에서는 {refused} 않습니다. {where}에서 내용을 확인한 뒤 직접 처리하십시오.", **place)
    effect = (f"{told(found)}이 합격이 됩니다" if found else
              "다른 사진이나 라인 기록이 합격이 되는지 확인할 수 없습니다")
    return OwnPage(f"{act} 지금 합격이 아닌 {effect}. 도우미에서는 {refused} 않습니다. "
                   f"{where}에서 내용을 확인한 뒤 직접 처리하십시오.", **place)


def designation(name):
    return OwnPage(f"{name} 모델은 도우미에서 운영 모델로 지정하지 않습니다. "
                   "운영의 모델 화면에서 평가 결과를 확인한 뒤 직접 지정하십시오.", screen=MODEL)


def model_in_use():
    """The words of the page (``deleteModelInUse``)."""
    return OwnPage("이 모델은 지금 사용 중입니다. 다른 모델을 사용하도록 바꾸기 전에는 삭제할 수 없습니다.", screen=MODEL)


def release(name):
    return OwnPage(f"{name} 모델의 자동 합격 예외는 허용할 수 없습니다. 합격 후보는 사람이 확인합니다. "
                   "결과 화면에서 평가를 확인하십시오.", screen=RESULT)


def looser_rule():
    return OwnPage("합격이 쉬워지는 판정 기준은 도우미에서 저장하지 않습니다. "
                   "결과 화면에서 저장된 결과의 판정 수를 확인한 뒤 직접 바꾸십시오.", screen=RESULT)


def returning_passes():
    return OwnPage("이 설정을 저장하면 재검으로 보류한 라인 기록이 다시 합격이 될 수 있습니다. 도우미에서는 저장하지 않습니다. "
                   "결과 화면에서 내용을 확인한 뒤 직접 바꾸십시오.", screen=RESULT)


def easier_setting(names, screen):
    """``names``: the settings whose new value makes a pass easier. ``screen``: the page that changes them."""
    where = {PASS_TARGETS: "프로젝트 설정의 자동 합격 기준", SECOND_CHECK: "프로젝트 설정의 두 사람 확인", DRIFT: "변화 감지 화면"}[screen]
    return OwnPage(f"{', '.join(f'‘{name}’' for name in names)} 설정을 이 값으로 바꾸면 합격이 쉬워집니다. "
                   f"도우미에서는 저장하지 않습니다. {where}에서 내용을 확인한 뒤 직접 바꾸십시오.", screen=screen)


def normal_label():
    return OwnPage("양품 이름표를 정하거나 바꾸면 이미 학습한 모델의 평가와 판정의 뜻이 달라집니다. 도우미에서는 저장하지 않습니다. "
                   "사진과 이름표 화면에서 양품 이름표를 확인한 뒤 직접 지정하십시오.", screen=DATA)


def missed_defects(message, photos, missed):
    """Photos to be called good (``photos``), some of which a model called good and a person a defect (``missed``).
    ``message``: why nobody makes them good alone, as the route says it (``label_requests.confirmation_required``)."""
    return OwnPage(message + " 사진은 ‘사진과 이름표’ 화면에서 직접 확인하십시오.", code=MISSED, screen=DATA,
                   photos=sorted(photos, key=lambda pid: pid not in missed)[:MAX_PHOTOS])


def model_hold(photos, known):
    """``known``: the act ends a hold of the operating model (``pass_holds``). Otherwise nobody can say it before."""
    effect = ("이 작업을 하면 운영 모델의 합격 보류가 끝나 지금 재검인 기록이 합격이 될 수 있습니다." if known else
              "사진이나 이름표가 바뀌어 운영 모델의 합격을 보류하고 있습니다. 이 작업으로 보류가 끝나 지금 재검인 기록이 합격이 되는지 "
              "미리 확인할 수 없습니다.")
    return OwnPage(effect + " 도우미에서는 저장하지 않습니다. ‘사진과 이름표’ 화면에서 사진과 이름표를 확인한 뒤 직접 처리하십시오.",
                   screen=DATA, **(dict(photos=photos[:MAX_PHOTOS]) if photos else {}))


def label_confirmation(photos, on_board):
    """``on_board``: the page of the photos asks for the confirmation itself, when a defect that a model missed is moved to
    the good label. For every other photo the button is beside it on the result page."""
    if on_board:
        return OwnPage("이름표 확인은 도우미에서 요청하지 않습니다. ‘사진과 이름표’ 화면에서 사진을 양품으로 옮기고 요청 사유를 적은 뒤 "
                       "직접 요청하십시오.", screen=DATA, photos=photos[:MAX_PHOTOS])
    return OwnPage("이름표 확인은 도우미에서 요청하지 않습니다. ‘결과 확인’ 화면의 오판정 사진에서 요청 사유를 적은 뒤 직접 요청하십시오.",
                   screen=RESULT)


def expert_request(photo):
    return OwnPage("전문가 확인을 요청하려면 확인이 필요한 이유를 요청하는 사람이 적어야 합니다. 도우미에서는 요청하지 않습니다. "
                   "사진과 이름표 화면에서 사진을 열고 이유를 적은 뒤 직접 요청하십시오.", screen=DATA, open=photo)


def expert_answer(item, name):
    """The end of a question to an expert. The page takes no end without a typed answer, and whoever asked reads it."""
    named = f"사진 ‘{name}’" if name else "이름을 확인할 수 없는 사진"
    return OwnPage(f"{named}에 대한 질문의 답은 사람이 화면에서 적어야 하므로, 도우미에서는 질문을 끝내지 않습니다.",
                   screen="today", question=item)


def closing(run, photo, name):
    return OwnPage(f"처리하지 못한 사진 ‘{name}’의 마감에는 처리 불가 사유를 사람이 적어야 합니다. 도우미에서는 마감하지 않습니다. "
                   "검토 화면에서 사유를 적은 뒤 직접 마감하십시오.", screen="photo", run=run, photo=photo)


def owner_role():
    from backend.api.v2.access import OWNER_ROLE

    return OwnPage(OWNER_ROLE, screen=MEMBERS)


def owner_role_kept():
    from backend.api.v2.access import OWNER_ROLE_KEPT

    return OwnPage(OWNER_ROLE_KEPT, screen=MEMBERS)


def refused_rule(message):
    """The server's own refusal of a looser rule, before anybody is asked to approve it."""
    return OwnPage(message, screen=RESULT)


def second_check_off(waiting):
    return OwnPage(f"두 사람 확인을 끄면 두 번째 확인을 기다리는 사진 {waiting:,}장이 한 사람의 확인만으로 합격이 됩니다. "
                   "도우미에서는 끄지 않습니다. 프로젝트 설정의 두 사람 확인에서 직접 바꾸십시오.", screen=SECOND_CHECK)


def unlinked_deletion():
    return OwnPage("이 검사에는 어느 사진의 것인지 확인하지 못한 불합격이 있습니다. 검사를 삭제하면 그 때문에 재검으로 둔 다른 "
                   "사진이 다시 합격이 될 수 있어 도우미에서는 삭제하지 않습니다. 검사 화면에서 내용을 확인한 뒤 직접 삭제하십시오.",
                   screen=RUNS)
