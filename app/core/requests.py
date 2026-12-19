from pydantic import BaseModel, ConfigDict


class RequestSchema(BaseModel):
    # Reject misspelled input instead of accepting a change that never happened.
    model_config = ConfigDict(extra="forbid")
