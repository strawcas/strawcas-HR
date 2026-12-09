from collections.abc import Callable
from dataclasses import asdict, dataclass
from logging import getLogger

from langfuse import Langfuse

from backend.config import Settings

logger = getLogger(__name__)


@dataclass(frozen=True)
class Measurement:
    execution_id: str
    activity: str
    duration_ms: int
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: float | None = None
    status: int | None = None
    provider: str | None = None
    call_id: str | None = None


Record = Callable[[Measurement], None]


def discard(_measurement: Measurement) -> None:
    pass


def recorder(settings: Settings) -> Record:
    secret = settings.langfuse_secret_key.get_secret_value()
    if not (secret and settings.langfuse_public_key and settings.langfuse_base_url):
        return discard
    client = Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=secret,
        base_url=settings.langfuse_base_url,
        tracing_enabled=True,
    )

    def send(measurement: Measurement) -> None:
        data = asdict(measurement)
        try:
            client.start_observation(
                name=measurement.activity,
                trace_context={"trace_id": client.create_trace_id(seed=measurement.execution_id)},
                metadata=data,
            ).end()
        except Exception:
            logger.warning("Could not record AI execution measurements.")

    return send
