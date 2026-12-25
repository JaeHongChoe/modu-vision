"""The identity of the operating models at a start (``model_binding.upgrade``), with a real start and two projects."""
import pytest

from backend.api.v2 import model_binding, store
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def _recorded(part):
    return model_binding.recorded(store.metadata(part.project)[0], "model")


@pytest.mark.parametrize("raises", (False, True))
def test_a_model_whose_files_cannot_be_recorded_stops_no_start(plant, monkeypatch, raises):  # noqa: F811
    """Both models were designated by an earlier version, which kept no identity. What the step raises for one project is
    in the log with the project. Its other steps are made, and so is the start of every other project."""
    odd, other, real = plant.odd, plant.other, model_binding.upgrade

    def upgrade(project):
        if raises and project["project_dir"] == odd.project["project_dir"]:
            raise RuntimeError("something nobody thought of")
        return real(project)

    def earlier_version():
        for part in (odd, other):
            with store.transaction(part.project) as state:
                state.pop(model_binding.KEY, None)

    monkeypatch.setattr(model_binding, "upgrade", upgrade)
    # The watches of these projects judge with a stand-in, which could record the identity as the first photo does.
    monkeypatch.setattr(model_binding, "_adopt", lambda project, model, files, origin, real=model_binding._adopt: (
        real(project, model, files, origin) if origin == "upgrade" else None))
    plant.restarted(earlier_version)
    assert _recorded(other)["origin"] == "upgrade"
    assert (_recorded(odd) is None) == raises
    named = [message for record in plant.caplog.records
             if "could not be recorded at the start" in (message := record.getMessage())]
    assert len(named) == raises and all(odd.project["id"] in message for message in named)
    for part in (odd, other):
        assert plant.client.get(part.base + "/operations-status").json()["stopped"] is None
        assert plant.folder(part) == "합격"   # a person's pass does not rest on the files of the model
