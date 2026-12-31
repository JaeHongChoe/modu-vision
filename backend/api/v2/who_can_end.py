"""Who can still end what holds a person's pass, and what a manager is told when nobody else can.

A photo that waits stands in the list of at least one person who can do something about it. Usually these are the people
the hold asks for (``review_queue.entries``). They can all be used up: each has said good already, or has no right to decide
on photos any more, or no account. Then the project's managers are told, with the reason and with what ends it. Nobody's
word is taken for somebody else's here, and nothing in here ends a hold.
"""
from contextlib import nullcontext
from functools import cached_property

from . import access, decision_records, display_names, opinions, shared_cards, store, verdicts

NOBODY_ELSE = ("지금 합격을 더 확인할 수 있는 다른 사람이 없습니다. 이 프로젝트의 사진을 판정할 수 있는 사람을 한 명 더 지정하거나, "
               "불량이면 불합격으로 판정하십시오.")
UNNAMED = "판정한 사람을 확인할 수 없는 불합격이므로 합격으로 바꿀 수 있는 사람이 없습니다. 불합격으로 판정하십시오."
NO_RIGHT = ("그 계정은 지금 이 프로젝트의 사진을 판정할 수 없습니다. 합격으로 바꾸려면 그 사람에게 판정할 수 있는 역할을 다시 주어 "
            "이 사진을 다시 확인하게 하십시오. 그럴 수 없으면 불합격으로 판정하십시오.")


def said(record, state, reason):
    """The people whose good counts already toward ending what a second person's answer holds (``held_by_answer``)."""
    return (opinions.goods_against_agreed(opinions.reading(record, state)) if reason == verdicts.CONFLICT
            else opinions.good_since_unclear(record, state) or set())


class Ending:
    """The question for one request. The accounts are read once, and only when something is held."""

    def __init__(self, project, state, request):
        self.project, self.state, self.request = project, state, request
        actor = getattr(request.state, "team_actor", None)
        self.manages = access.role(state, actor) in ("admin", "manager")
        # Whoever still has an independent opinion to give is told of nobody else's.
        self.names = getattr(request.state, "blind_reader", None) is None

    @cached_property
    def able(self):
        """The accounts that can decide on the photos of this project now, or None where nobody signs in."""
        shared_cards.not_kept()   # an account is changed without a file of the project
        accounts = getattr(getattr(getattr(self.request, "app", None), "state", None), "team_accounts", None)
        return None if accounts is None else {
            user["username"] for user in accounts.users(enabled_only=True)
            if access.role(self.state, user) in ("admin", *access.ALLOWED["inspect"])}

    def nobody_else(self, people):
        """For a manager: has everybody who could say good said it already?"""
        return self.manages and self.able is not None and not self.able - set(people)

    def explained(self, message, people):
        return f"{message} {NOBODY_ELSE}" if self.nobody_else(people) else message

    def gone_reject(self, db, identifier, people):
        """For a manager: what holds this pass when a reject of the picture stands whose inspection is gone, and an author of it
        cannot take it back any more (``carried.rejecters``). None: every one of them can, or it is not the manager who asks.
        ``db``: a connection that has the ledger attached."""
        # Where nobody signs in there is one user, whoever sits at the screen.
        able = {opinions.NOBODY[0]} if self.able is None else self.able
        stuck = {person for person in people if person not in able}
        if not self.manages or not stuck:
            return None
        run, _, pid = identifier.rpartition("-")
        rows = db.execute("""select w.person,w.run,max(w.at) from mes.deleted_words w join mes.photo_decisions p on p.pixels=w.pixels
                             where p.run=? and p.pid=? and w.opinion='NG' group by w.person,w.run order by max(w.at)""",
                          (run, int(pid))).fetchall() if self.names else ()
        archives = self.state.get("archivedInspections", {})
        person_name = str if self.able is None else access.person_formatter(self.request)
        told = []
        for person, source, at in rows:
            if person not in stuck or not ("#" in source or archives.get(source, {}).get("deletedAt")):
                continue
            name = (archives.get(source, {}).get("summary") or {}).get("displayName")
            where = "다른 사진으로 바뀐 사진 번호" if "#" in source else f"삭제한 검사 ‘{name or source[:8]}’"
            who = f"{person_name(person)} 계정으로 " if person else ""
            told.append(f"{where}에서 {display_names.local_timestamp(at)}에 {who}같은 사진을 불합격으로 판정했습니다.")
        return " ".join([*(told or ["지금은 없는 기록에서 사람이 같은 사진을 불합격으로 판정했습니다."]),
                         UNNAMED if None in stuck else NO_RIGHT])

    def on_page(self, given, run, holds):
        """``{photo: sentence}`` for the photo pages a manager opens. ``holds``: ``{photo: (reason, its sentence, the people a gone
        reject is asked of)}``; ``given``: a connection with the ledger attached, or None."""
        told = {}
        if not self.manages or not holds:
            return told
        with nullcontext(given) if given else decision_records.connection(store.v2_dir(self.project)) as db:
            for pid, (code, message, people) in holds.items():
                if code == verdicts.DELETED_REJECT:
                    told[pid] = self.gone_reject(db, f"{run}-{pid}", people) or message
                    continue
                row = db.execute("select body from mes.decisions where id=?", (f"{run}-{pid}",)).fetchone()
                record = decision_records.record_recovery.readable(row[0]) if row else None
                if record and (reason := decision_records.held_by_answer(record, self.state)):
                    told[pid] = self.explained(message, said(dict(record, decisionId=f"{run}-{pid}"), self.state, reason))
        return told
