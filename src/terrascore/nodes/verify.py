from terrascore.schemas import RunState


def verify(state: RunState) -> dict:
    return {"completed": [*state["completed"], "verify"]}
