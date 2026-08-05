import os
import time
import random
import logging

from flask import Flask, jsonify

from opentelemetry import trace, metrics
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.instrumentation.flask import FlaskInstrumentor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("demo-app")

OTEL_ENDPOINT = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
SERVICE_NAME = os.environ.get("OTEL_SERVICE_NAME", "python-demo-app")

resource = Resource.create({"service.name": SERVICE_NAME})

# ---- Tracing setup ----
tracer_provider = TracerProvider(resource=resource)
span_exporter = OTLPSpanExporter(endpoint=OTEL_ENDPOINT, insecure=True)
tracer_provider.add_span_processor(BatchSpanProcessor(span_exporter))
trace.set_tracer_provider(tracer_provider)
tracer = trace.get_tracer(__name__)

# ---- Metrics setup ----
metric_exporter = OTLPMetricExporter(endpoint=OTEL_ENDPOINT, insecure=True)
metric_reader = PeriodicExportingMetricReader(metric_exporter, export_interval_millis=5000)
meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
metrics.set_meter_provider(meter_provider)
meter = metrics.get_meter(__name__)

request_counter = meter.create_counter(
    "app_requests_total",
    description="Total number of requests handled",
)
request_latency = meter.create_histogram(
    "app_request_duration_seconds",
    description="Request latency in seconds",
)

app = Flask(__name__)
FlaskInstrumentor().instrument_app(app)


@app.route("/")
def index():
    return jsonify({"service": SERVICE_NAME, "status": "ok"})


@app.route("/work")
def do_work():
    start = time.time()
    with tracer.start_as_current_span("do_work") as span:
        delay = random.uniform(0.05, 0.4)
        span.set_attribute("work.simulated_delay_seconds", delay)
        time.sleep(delay)
        with tracer.start_as_current_span("sub_step"):
            time.sleep(random.uniform(0.01, 0.05))
    duration = time.time() - start
    request_counter.add(1, {"route": "/work"})
    request_latency.record(duration, {"route": "/work"})
    logger.info("handled /work in %.3fs", duration)
    return jsonify({"result": "done", "duration_seconds": duration})


@app.route("/healthz")
def healthz():
    return jsonify({"status": "healthy"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)

