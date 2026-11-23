"""Регрессии для публикации после коммита, прав и фильтров поиска."""
import json
import unittest
from unittest.mock import Mock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.jwt import create_access_token, create_refresh_token
from app.database import Base
from app.models import Delivery, MenuItem, Order, Role, User
from app.modules.search.service import SearchService
from app.modules.tracking.repository import TrackingRepository
from app.modules.tracking.service import TrackingDenied, TrackingService


class PracticeTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.addCleanup(self.engine.dispose)
        self.publisher = patch("app.core.order_updates.publisher").start()
        self.addCleanup(patch.stopall)
        with self.sessions.begin() as db:
            db.add(Role(id=1, name="student"))
            db.add_all([
                User(id=1, email="one@example.com", password_hash="test", role_id=1),
                User(id=2, email="two@example.com", password_hash="test", role_id=1),
                MenuItem(id=1, name="Борщ", price=100),
            ])
        with self.sessions.begin() as db:
            db.add(Order(id=1, item_id=1, user_id=1, quantity=1, status="processing"))
        self.publisher.reset_mock()

    def test_commit_and_rollback(self):
        with self.sessions() as db:
            order = db.get(Order, 1)
            order.status = "paid"
            db.flush()
            self.publisher.publish.assert_not_called()
            db.rollback()
        self.publisher.publish.assert_not_called()
        with self.sessions.begin() as db:
            db.get(Order, 1).status = "paid"
        snapshot = json.loads(self.publisher.publish.call_args.args[1])
        self.assertEqual(snapshot["status"], "paid")
        self.assertEqual(snapshot["version"], 2)

    def test_delivery_changes_version_without_order_status_change(self):
        with self.sessions.begin() as db:
            db.add(Delivery(order_id=1, courier_id=2, status="in_progress"))
        snapshot = json.loads(self.publisher.publish.call_args.args[1])
        self.assertEqual(snapshot["delivery_status"], "in_progress")
        self.assertEqual(snapshot["version"], 2)

    def test_access_to_own_order_and_refresh_rejected(self):
        with self.sessions() as db:
            service = TrackingService(TrackingRepository(db))
            user, expiry, snapshot = service.authenticate(create_access_token(1), 1)
            self.assertEqual(user, 1)
            self.assertEqual(snapshot["order_id"], 1)
            for token in (create_access_token(2), create_refresh_token(1), "wrong"):
                with self.assertRaises(TrackingDenied):
                    service.authenticate(token, 1)

    def test_blocked_user_rejected(self):
        with self.sessions.begin() as db:
            db.get(User, 1).is_blocked = True
        with self.sessions() as db:
            with self.assertRaises(TrackingDenied):
                TrackingService(TrackingRepository(db)).authenticate(create_access_token(1), 1)

    def test_search_range_and_window(self):
        repository = Mock()
        service = SearchService(repository)
        with self.assertRaises(ValueError):
            service.search(minimum=200, maximum=100)
        with self.assertRaises(ValueError):
            service.search(page=500, size=50)
        repository.search.assert_not_called()
        service.search(q="  сырники ", category=" Десерты ")
        self.assertEqual(repository.search.call_args.args[:2], ("сырники", "Десерты"))

    def test_hub_keeps_latest_snapshot_for_slow_connection(self):
        from app.modules.tracking.hub import TrackingHub
        hub = TrackingHub()
        queue = hub.add(1)
        other = hub.add(2)
        for version in range(40):
            hub.dispatch({"order_id": 1, "version": version})
        self.assertLessEqual(queue.qsize(), 32)
        self.assertTrue(other.empty())
        self.assertEqual(queue.get_nowait()["type"], "resync")
        hub.remove(queue)
        self.assertNotIn(queue, hub.connections)
