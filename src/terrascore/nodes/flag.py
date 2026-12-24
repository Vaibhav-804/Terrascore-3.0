from terrascore.schemas import RunState


def flag(state: RunState) -> dict:
    return {"completed": [*state["completed"], "flag"]}
