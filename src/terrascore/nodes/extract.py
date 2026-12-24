from terrascore.schemas import RunState


def extract(state: RunState) -> dict:
    return {"completed": [*state["completed"], "extract"]}
