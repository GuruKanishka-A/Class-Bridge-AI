"""Export the FastAPI OpenAPI schema without connecting to data services."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app
from app.modules.realtime.schemas import (
    CaptionFinalEvent,
    CaptionPartialEvent,
    HeartbeatMessage,
    ParticipantsCountEvent,
    ResumeMessage,
    SessionEndedEvent,
    SessionStartedEvent,
)

output = Path(sys.argv[1])
schema = app.openapi()
schemas = schema.setdefault("components", {}).setdefault("schemas", {})
event_models = [
    SessionStartedEvent,
    CaptionPartialEvent,
    CaptionFinalEvent,
    SessionEndedEvent,
    ParticipantsCountEvent,
    ResumeMessage,
    HeartbeatMessage,
]
for model in event_models:
    model_schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
    schemas.update(model_schema.pop("$defs", {}))
    schemas[model.__name__] = model_schema
for name, models in (
    ("RealtimeServerEvent", event_models[:5]),
    ("ClientMessage", event_models[5:]),
):
    schemas[name] = {
        "oneOf": [
            {"$ref": f"#/components/schemas/{model.__name__}"} for model in models
        ],
        "discriminator": {
            "propertyName": "type",
            "mapping": {
                model.model_fields["type"].default: (
                    f"#/components/schemas/{model.__name__}"
                )
                for model in models
            },
        },
    }
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
