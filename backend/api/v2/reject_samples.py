"""A reject can require a person's decision even when the model has no automatic-pass policy."""
import hashlib
import time

DRAWN = """case when json_valid(body) then json_type(body,'$.rejectSample')='object'
    and json_extract(body,'$.fieldAssignment') is null and json_extract(body,'$.trial') is not 1 else 0 end"""
CHECKED = f"""{DRAWN} and json_extract(body,'$.humanVerdict') in ('OK','NG')"""


def schema(db):
    db.execute(f"""create index if not exists mes.checked_reject_samples on decisions(
        json_extract(body,'$.modelId'),json_extract(body,'$.rejectSample.receivedAt')) where {CHECKED}""")


def drawn(item):
    return (isinstance(item.get("rejectSample"), dict) and item.get("fieldAssignment") is None
            and not item.get("trial"))


def sampled(model_id, digest, percent):
    from . import field_evidence
    # Without a pass rule the model id alone is the stable draw key.
    return field_evidence.reject_sampled(model_id, digest, percent)


def _draw(state, model_id, digest, received_at):
    from . import field_evidence, review_claims
    percent = max(state.get("fieldAuditPercent", field_evidence.DEFAULT_AUDIT_PERCENT), review_claims.percent(state))
    if digest and sampled(model_id, digest, percent):
        now = time.time()
        return dict(percent=percent, receivedAt=now if received_at is None else received_at, assignedAt=now)


def inspection(result, recipe, state, data, received_at):
    from . import field_evidence
    if result.get("verdict") != "NG" or not field_evidence.score_valid(result, recipe):
        return
    if sample := _draw(state, recipe["modelId"], hashlib.sha256(data).hexdigest(), received_at):
        result.update(verdict="REVIEW", reason="reject_sample", heldModelGood=False, sampleOf="NG", rejectSample=sample)


def line(item, db, state, received_at):
    from . import calibration
    if (item.get("modelVerdict") != "NG" or not item.get("fieldScoreValid") or state.get("normalLabelRequired")
            or calibration.reject_hold(db, state, item["modelId"])):
        return
    if sample := _draw(state, item["modelId"], item.get("photoHash"), received_at):
        item.update(verdict="재검", reasons=["reject_sample"], rejectSample=sample, sampleOf="NG",
                    decisionSourceRun=None, carriedDecision=None)
