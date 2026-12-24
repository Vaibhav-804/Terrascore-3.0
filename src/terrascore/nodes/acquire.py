from terrascore.schemas import RunState


def acquire(state: RunState) -> dict:
    return {"completed": [*state["completed"], "acquire"]}
