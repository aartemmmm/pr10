"""Проверяем изоляцию запросов, транзакционный carrier и контекст настоящих ошибок."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

from app.core.correlation import (
    CorrelationMiddleware,
    operation_context,
    correlation_id,
    bind_order,
)
from app.core.tracing import message_headers, message_span
from app.core.sentry import capture_error, sanitize, sdk_options
from app.database import Base
from app.models import OutboxEvent


class CorrelationTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()

        @app.get("/id")
        def current():
            return {"id": correlation_id()}

        @app.get("/canonical")
        def canonical():
            bind_order(SimpleNamespace(correlation_id="original-order"))
            return {"id": correlation_id()}

        @app.get("/broken")
        def broken():
            raise RuntimeError("Учебный сбой")

        app.add_middleware(CorrelationMiddleware)
        self.client = TestClient(app)

    def test_valid_and_generated_id_and_reset(self):
        response = self.client.get("/id", headers={"X-Correlation-ID": "demo-42"})
        self.assertEqual(response.headers["X-Correlation-ID"], "demo-42")
        self.assertEqual(response.json()["id"], "demo-42")
        for header in ({}, {"X-Correlation-ID": " " * 130}):
            response = self.client.get("/id", headers=header)
            UUID(response.headers["X-Correlation-ID"])
        self.assertIsNone(correlation_id())

    def test_threadpool_canonical_id_reaches_response(self):
        response = self.client.get(
            "/canonical", headers={"X-Correlation-ID": "replacement"}
        )
        self.assertEqual(response.headers["X-Correlation-ID"], "original-order")
        self.assertEqual(response.json()["id"], "original-order")

    def test_error_keeps_context_and_captures_once(self):
        with patch(
            "app.core.sentry.capture_error", return_value="sentry-id"
        ) as capture:
            response = self.client.get(
                "/broken", headers={"X-Correlation-ID": "error-42"}
            )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.headers["X-Correlation-ID"], "error-42")
        self.assertEqual(response.json()["sentry_event_id"], "sentry-id")
        self.assertEqual(capture.call_count, 1)
        self.assertEqual(capture.call_args.args[1]["url"], "/broken")
        self.assertIsNone(correlation_id())

    def test_parallel_requests_do_not_mix_context(self):
        async def run(value):
            with operation_context(value):
                await asyncio.sleep(0.01)
                return correlation_id()

        async def both():
            return await asyncio.gather(run("first"), run("second"))

        self.assertEqual(asyncio.run(both()), ["first", "second"])
        self.assertIsNone(correlation_id())


class PropagationTest(unittest.TestCase):
    def test_carrier_persists_and_restores_parent_from_database(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        provider = TracerProvider()
        tracer = provider.get_tracer("test")
        with operation_context("saved-operation"), tracer.start_as_current_span(
            "HTTP"
        ) as parent:
            parent_id = parent.get_span_context().trace_id
            with Session(engine) as db:
                event = OutboxEvent(
                    id="test-event", routing_key="order.paid", payload={"order_id": 1}
                )
                db.add(event)
                db.commit()
                headers = dict(event.headers)
        self.assertEqual(headers["X-Correlation-ID"], "saved-operation")
        self.assertEqual(int(headers["traceparent"].split("-")[1], 16), parent_id)
        with operation_context(headers["X-Correlation-ID"]), patch(
            "app.core.tracing.trace.get_tracer", return_value=tracer
        ):
            with message_span("kitchen.consume", headers) as child:
                self.assertEqual(child.get_span_context().trace_id, parent_id)
                self.assertEqual(
                    child.parent.span_id, parent.get_span_context().span_id
                )
        self.assertIsNone(correlation_id())

    def test_explicit_outbox_headers_are_not_overwritten(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with operation_context("new-context"), Session(engine) as db:
            event = OutboxEvent(
                id="legacy",
                routing_key="order.paid",
                payload={},
                headers={"X-Correlation-ID": "saved"},
            )
            db.add(event)
            db.commit()
            self.assertEqual(event.headers["X-Correlation-ID"], "saved")


class SentryTest(unittest.TestCase):
    def test_payload_contains_stack_url_and_correlation_without_secrets(self):
        # In-memory transport проверяет настоящий SDK, но не выдаётся за облачную проверку.
        import sentry_sdk
        from sentry_sdk.transport import Transport

        events = []

        class MemoryTransport(Transport):
            def capture_envelope(self, envelope):
                for item in envelope.items:
                    if item.type == "event":
                        events.append(item.payload.json)

        with patch(
            "app.core.sentry.settings.SENTRY_DSN", "https://public@example.invalid/1"
        ), patch("app.core.sentry._initialized", True):
            with sentry_sdk.isolation_scope() as scope:
                client = sentry_sdk.Client(
                    dsn="https://public@example.invalid/1",
                    transport=MemoryTransport(),
                    **sdk_options(),
                )
                self.addCleanup(client.close)
                scope.set_client(client)
                try:
                    raise RuntimeError("Проверка стека")
                except RuntimeError as error:
                    result = capture_error(
                        error,
                        {
                            "correlation_id": "sentry-test",
                            "url": "/debug/error",
                            "user_id": 7,
                        },
                    )
        self.assertIsNotNone(result)
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["tags"]["correlation_id"], "sentry-test")
        self.assertEqual(event["request"]["url"], "/debug/error")
        self.assertEqual(event["user"], {"id": "7"})
        self.assertEqual(event["sdk"]["integrations"], [])
        for frame in event["exception"]["values"][0]["stacktrace"]["frames"]:
            self.assertNotIn("vars", frame)
        self.assertTrue(event["exception"]["values"][0]["stacktrace"]["frames"])
        sanitized = sanitize(
            {
                "request": {
                    "headers": {"Authorization": "secret"},
                    "data": "password",
                    "query_string": "token=secret",
                    "url": "/debug/error",
                },
                "user": {"id": "7", "email": "private"},
            },
            None,
        )
        self.assertNotIn("secret", json.dumps(sanitized))
        self.assertNotIn("private", json.dumps(sanitized))

    def test_missing_dsn_is_explicitly_disabled(self):
        with patch("app.core.sentry.settings.SENTRY_DSN", ""):
            self.assertIsNone(capture_error(RuntimeError("disabled"), {}))


class OutboxPublicationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from sqlalchemy.orm import sessionmaker

        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        with self.sessions.begin() as db:
            db.add(
                OutboxEvent(
                    id="payment",
                    routing_key="order.paid",
                    payload={"order_id": 42},
                    headers={"X-Correlation-ID": "publish-42"},
                )
            )

    async def test_success_logs_only_after_commit_without_expired_attribute_read(self):
        from unittest.mock import AsyncMock
        from app.workers.outbox_worker import publish_next

        with patch("app.workers.outbox_worker.SessionLocal", self.sessions), patch(
            "app.workers.outbox_worker.publish_event", new_callable=AsyncMock
        ) as publish, patch("app.workers.outbox_worker.get_logger") as logger:
            self.assertTrue(await publish_next())
            self.assertFalse(await publish_next())
            self.assertEqual(
                publish.await_args.kwargs["headers"]["X-Correlation-ID"], "publish-42"
            )
            logger.return_value.info.assert_called_once_with(
                "event_published",
                order_id=42,
                event_id="payment",
                routing_key="order.paid",
            )
        with self.sessions() as db:
            self.assertTrue(db.get(OutboxEvent, "payment").published)
        self.assertIsNone(correlation_id())

    async def test_broker_failure_preserves_unpublished_record(self):
        from unittest.mock import AsyncMock
        from app.workers.outbox_worker import publish_next

        with patch("app.workers.outbox_worker.SessionLocal", self.sessions), patch(
            "app.workers.outbox_worker.publish_event",
            new_callable=AsyncMock,
            side_effect=ConnectionError("Брокер недоступен"),
        ):
            with self.assertRaises(ConnectionError):
                await publish_next()
        with self.sessions() as db:
            self.assertFalse(db.get(OutboxEvent, "payment").published)
        self.assertIsNone(correlation_id())
