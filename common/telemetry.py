"""OpenTelemetry spans stub for ArchGuard."""
from __future__ import annotations

import contextlib
import logging
from typing import Generator, Optional

logger = logging.getLogger(__name__)

try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor, ConsoleSpanExporter

    _provider = TracerProvider()
    _provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(_provider)
    _tracer = trace.get_tracer("archguard")
    _otel_available = True
except Exception:
    _otel_available = False
    _tracer = None  # type: ignore[assignment]


@contextlib.contextmanager
def span(name: str, attributes: Optional[dict] = None) -> Generator[None, None, None]:
    """Context manager that wraps a block in an OTel span when available."""
    if _otel_available and _tracer is not None:
        with _tracer.start_as_current_span(name) as s:
            if attributes:
                for k, v in attributes.items():
                    s.set_attribute(k, str(v))
            yield
    else:
        logger.debug("span: %s attrs=%s", name, attributes)
        yield
