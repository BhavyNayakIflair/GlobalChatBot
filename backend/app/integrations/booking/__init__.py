"""Booking provider abstraction: link-only fallback and Cal.com API v2 integration."""

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def booking_details(config: dict) -> dict:
    """Return link-only booking details."""
    return {
        "ok": bool(config.get("booking_url")),
        "provider": "link",
        "booking_url": config.get("booking_url", ""),
        "instructions": config.get("instructions", ""),
    }


class BookingProvider:
    name = "link"

    def list_slots(self, *, start_date: str = "", end_date: str = "", time_zone: str = "UTC") -> dict[str, Any]:
        raise NotImplementedError

    def create_booking(
        self,
        *,
        slot_start: str,
        attendee_name: str,
        attendee_email: str,
        time_zone: str = "UTC",
        topic: str = "",
    ) -> dict[str, Any]:
        raise NotImplementedError


class LinkBookingProvider(BookingProvider):
    name = "link"

    def __init__(self, config: dict):
        self.config = config or {}

    def list_slots(self, *, start_date: str = "", end_date: str = "", time_zone: str = "UTC") -> dict[str, Any]:
        return booking_details(self.config)

    def create_booking(
        self,
        *,
        slot_start: str,
        attendee_name: str,
        attendee_email: str,
        time_zone: str = "UTC",
        topic: str = "",
    ) -> dict[str, Any]:
        return booking_details(self.config)


class CalComV2Provider(BookingProvider):
    name = "calcom"

    def __init__(self, api_key: str, event_type_id: str, *, base_url: str | None = None, booking_url: str = ""):
        self.api_key = api_key
        self.event_type_id = str(event_type_id)
        self.base_url = (base_url or settings.calcom_base_url).rstrip("/")
        self.booking_url = booking_url

    def _headers(self, version: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "cal-api-version": version,
            "Content-Type": "application/json",
        }

    def list_slots(self, *, start_date: str = "", end_date: str = "", time_zone: str = "UTC") -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        start = start_date or now.strftime("%Y-%m-%dT%H:%M:%SZ")
        end = end_date or (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        t0 = time.monotonic()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(
                    f"{self.base_url}/slots/available",
                    headers=self._headers("2024-09-04"),
                    params={
                        "eventTypeId": self.event_type_id,
                        "startTime": start,
                        "endTime": end,
                        "timeZone": time_zone or "UTC",
                    },
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code >= 400:
                return {
                    "ok": False,
                    "provider": "calcom",
                    "status_code": resp.status_code,
                    "latency_ms": latency_ms,
                    "error_code": f"http_{resp.status_code}",
                    "error": "Unable to fetch available calendar slots right now. Please try again later.",
                }
            body = resp.json()
            raw_slots = (body.get("data") or {}).get("slots") or body.get("slots") or {}
            flattened: list[str] = []
            if isinstance(raw_slots, dict):
                for day_slots in raw_slots.values():
                    for item in day_slots or []:
                        t_val = item.get("time") if isinstance(item, dict) else str(item)
                        if t_val:
                            flattened.append(t_val)
            elif isinstance(raw_slots, list):
                for item in raw_slots:
                    t_val = item.get("time") if isinstance(item, dict) else str(item)
                    if t_val:
                        flattened.append(t_val)
            slots = flattened[:3]
            return {
                "ok": True,
                "provider": "calcom",
                "status_code": resp.status_code,
                "latency_ms": latency_ms,
                "slots": slots,
                "time_zone": time_zone or "UTC",
                "booking_url": self.booking_url,
            }
        except httpx.HTTPError as exc:
            latency_ms = int((time.monotonic() - t0) * 1000)
            logger.warning("Cal.com slots request failed: %s", type(exc).__name__)
            return {
                "ok": False,
                "provider": "calcom",
                "latency_ms": latency_ms,
                "error_code": "calcom_unavailable",
                "error": "Could not reach the calendar service right now. Please try again shortly.",
            }

    def create_booking(
        self,
        *,
        slot_start: str,
        attendee_name: str,
        attendee_email: str,
        time_zone: str = "UTC",
        topic: str = "",
    ) -> dict[str, Any]:
        if not slot_start or not attendee_email:
            return {
                "ok": False,
                "provider": "calcom",
                "error_code": "invalid_args",
                "error": "Please provide a time slot and your email address to complete the booking.",
            }
        event_id: int | str = int(self.event_type_id) if self.event_type_id.isdigit() else self.event_type_id
        payload: dict[str, Any] = {
            "start": slot_start,
            "eventTypeId": event_id,
            "attendee": {
                "name": attendee_name or attendee_email.split("@")[0],
                "email": attendee_email,
                "timeZone": time_zone or "UTC",
            },
        }
        if topic:
            payload["metadata"] = {"topic": topic[:200]}

        t0 = time.monotonic()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{self.base_url}/bookings",
                    headers=self._headers("2024-08-13"),
                    json=payload,
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code >= 400:
                return {
                    "ok": False,
                    "provider": "calcom",
                    "status_code": resp.status_code,
                    "latency_ms": latency_ms,
                    "error_code": f"http_{resp.status_code}",
                    "error": "That time slot could not be booked (it may no longer be available). Please choose another slot.",
                }
            data = (resp.json().get("data") or resp.json())
            return {
                "ok": True,
                "provider": "calcom",
                "status_code": resp.status_code,
                "latency_ms": latency_ms,
                "booking_id": data.get("uid") or data.get("id"),
                "start": data.get("start") or slot_start,
                "message": f"Your appointment for {slot_start} ({time_zone or 'UTC'}) is confirmed!",
            }
        except httpx.HTTPError as exc:
            latency_ms = int((time.monotonic() - t0) * 1000)
            logger.warning("Cal.com create_booking failed: %s", type(exc).__name__)
            return {
                "ok": False,
                "provider": "calcom",
                "latency_ms": latency_ms,
                "error_code": "calcom_unavailable",
                "error": "Could not reach the calendar service to confirm your booking. Please try again shortly.",
            }


def get_booking_provider(config: dict | None) -> BookingProvider:
    cfg = config or {}
    provider_name = (cfg.get("provider") or settings.booking_provider or "link").strip().lower()
    api_key = (cfg.get("calcom_api_key") or settings.calcom_api_key or "").strip()
    event_type_id = str(cfg.get("calcom_event_type_id") or settings.calcom_event_type_id or "").strip()
    if provider_name == "calcom" and api_key and event_type_id:
        return CalComV2Provider(
            api_key=api_key,
            event_type_id=event_type_id,
            booking_url=cfg.get("booking_url", ""),
        )
    return LinkBookingProvider(cfg)
