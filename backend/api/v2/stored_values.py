"""The one check of values that were stored earlier and are read again. A value of another form than this product writes
counts as "nothing kept": one record or one inspection takes no list, file or report from the others. What is stored
stays as it is."""
import json


def settings(policy):
    """The policy of an inspection or of a record: an object, whose pass criterion is an object, whose rule is a text."""
    if not isinstance(policy, dict):
        return None
    criterion = policy.get("passCriterion")
    kept = pass_criterion(policy)
    return policy if criterion is None or kept is criterion else dict(policy, passCriterion=kept)


def pass_criterion(policy):
    """The pass criterion of a policy, or None. It keeps its written reason when only the rule cannot be read."""
    criterion = policy.get("passCriterion") if isinstance(policy, dict) else None
    if not isinstance(criterion, dict):
        return None
    rule = criterion.get("rule")
    return criterion if rule is None or isinstance(rule, str) else dict(criterion, rule=None)


def recipe(spec):
    """The recipe of an inspection with the policy it can be read by. A recipe in order is given back itself."""
    policy = spec.get("policy")
    kept = settings(policy)
    return spec if policy is kept else dict(spec, policy=kept)


def run_spec(db):
    """The recipe an inspection was started with, from its open file."""
    return recipe(json.loads(db.execute("select spec from run").fetchone()[0]))


def reason_codes(reasons):
    """The reasons of a record: a list of texts. One text is that reason: it may be the one that holds the record."""
    if isinstance(reasons, str):
        return [reasons] if reasons else []
    return [code for code in reasons if isinstance(code, str)] if isinstance(reasons, list) else []
