from terrascore.schemas import RunState


def parse(state: RunState) -> dict:
    return {"completed": [*state["completed"], "parse"]}
