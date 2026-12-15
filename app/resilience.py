"""Async booking adapter lab. An unknown write is never reported as a failure or success."""
import asyncio
from dataclasses import dataclass
from time import monotonic
from typing import Protocol
from app.reservations import ReservationError

class TransientFailure(Exception):
    """Adapter guarantees no side effect occurred."""

class UnknownOutcome(Exception):
    """Request may have committed."""

@dataclass(frozen=True)
class BookingRequest:
    day: str
    slot: str
    party: int
    guest: str
    notes: str
    request_id: str
    confirmed: bool

class BookingProvider(Protocol):
    idempotent_writes: bool
    async def create(self, request: BookingRequest) -> dict: ...
    async def lookup(self, request_id: str) -> dict | None: ...

class LocalProvider:
    idempotent_writes = True
    def __init__(self, service):
        self.service = service

    async def create(self, r):
        return await asyncio.to_thread(self.service.book, r.day, r.slot, r.party,
                                       r.guest, r.notes, r.request_id, r.confirmed)

    async def lookup(self, request_id):
        def read():
            with self.service.connect() as db:
                row = db.execute('SELECT token,day,slot,party,guest,cancelled FROM bookings WHERE request_id=?',
                                 (request_id,)).fetchone()
            if row is None or row[5]:
                return None
            return self.service.receipt(*row[:5])
        return await asyncio.to_thread(read)

class FaultProvider:
    """Scripted, local faults; no network traffic."""
    def __init__(self, provider, faults=()):
        self.provider = provider
        self.idempotent_writes = provider.idempotent_writes
        self.faults = list(faults)
        self.attempts = 0

    async def create(self, request):
        self.attempts += 1
        fault = self.faults.pop(0) if self.faults else 'ok'
        if fault == 'before':
            raise TransientFailure()
        if fault == 'timeout':
            await asyncio.sleep(3600)
        receipt = await self.provider.create(request)
        if fault == 'after':
            raise UnknownOutcome()
        if fault == 'wrong':
            return {**receipt, 'time': '00:00'}
        return receipt

    async def lookup(self, request_id):
        return await self.provider.lookup(request_id)

class CircuitBreaker:
    """Single-event-loop breaker with one half-open probe."""
    def __init__(self, threshold=3, cooldown=10, clock=monotonic):
        if threshold < 1 or cooldown < 0:
            raise ValueError('Invalid circuit configuration')
        self.threshold, self.cooldown, self.clock = threshold, cooldown, clock
        self.failures = 0
        self.opened = None
        self.probing = False

    def admit(self):
        if self.opened is None:
            return True
        if self.clock() - self.opened < self.cooldown or self.probing:
            return False
        self.probing = True
        return True

    def success(self):
        self.failures = 0
        self.opened = None
        self.probing = False

    def failure(self):
        self.failures += 1
        if self.probing or self.failures >= self.threshold:
            self.opened = self.clock()
        self.probing = False

def valid_receipt(receipt, r):
    return isinstance(receipt, dict) and bool(receipt.get('confirmation')) and all(
        receipt.get(k) == v for k, v in {
            'date': r.day, 'time': r.slot, 'party_size': r.party,
            'guest_name': r.guest.strip(), 'status': 'confirmed'}.items())

class BookingExecutor:
    def __init__(self, provider, breaker=None, timeout=1, attempts=3, backoff=.05):
        if timeout <= 0 or attempts < 1 or backoff < 0:
            raise ValueError('Invalid retry configuration')
        self.provider = provider
        self.breaker = breaker or CircuitBreaker()
        self.timeout, self.attempts, self.backoff = timeout, attempts, backoff

    async def reconcile(self, request):
        try:
            result = await asyncio.wait_for(self.provider.lookup(request.request_id), self.timeout)
        except (TimeoutError, OSError, TransientFailure, UnknownOutcome, ReservationError):
            result = None
        return result if valid_receipt(result, request) else None

    async def execute(self, request, on_pending=None):
        if request.confirmed is not True:
            return {'status': 'rejected', 'reason': 'confirmation_required'}
        uncertain = False
        for attempt in range(self.attempts):
            if not self.breaker.admit():
                break
            try:
                result = await asyncio.wait_for(self.provider.create(request), self.timeout)
                if not valid_receipt(result, request):
                    raise UnknownOutcome()
                self.breaker.success()
                return {'status': 'confirmed', 'receipt': result}
            except ReservationError:
                self.breaker.success()
                if not uncertain:
                    return {'status': 'rejected', 'reason': 'business_rule'}
                break
            except TransientFailure:
                self.breaker.failure()
            except (TimeoutError, OSError, UnknownOutcome):
                uncertain = True
                self.breaker.failure()
                found = await self.reconcile(request)
                if found:
                    return {'status': 'confirmed', 'receipt': found, 'reconciled': True}
                if not self.provider.idempotent_writes:
                    break
            except asyncio.CancelledError:
                self.breaker.failure()
                raise
            if attempt + 1 < self.attempts:
                if on_pending:
                    await on_pending('pending')
                await asyncio.sleep(self.backoff * 2 ** attempt)
        if uncertain:
            found = await self.reconcile(request)
            if found:
                return {'status': 'confirmed', 'receipt': found, 'reconciled': True}
            return {'status': 'unknown', 'reason': 'verify_before_retry', 'handoff_required': True}
        return {'status': 'unavailable', 'reason': 'provider_unavailable', 'handoff_required': True}
