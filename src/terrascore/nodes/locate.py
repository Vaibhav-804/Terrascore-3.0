from terrascore.schemas import RunState


def locate(state: RunState) -> dict:
    return {"completed": [*state["completed"], "locate"]}
