import asyncio
from datetime import datetime
from uuid import uuid4
from app.reservations import Reservations, ZONE
from app.resilience import BookingRequest, BookingExecutor, CircuitBreaker, FaultProvider, LocalProvider

def fixture(tmp_path):
    service = Reservations(tmp_path / 'resilience.sqlite3', clock=lambda: datetime(2026,11,15,12,tzinfo=ZONE))
    request = BookingRequest('2026-11-16','18:30',4,'Guest','',str(uuid4()),True)
    return service, request

def test_lost_response_reconciles_without_duplicate(tmp_path):
    service, request = fixture(tmp_path)
    provider = FaultProvider(LocalProvider(service), ['after'])
    result = asyncio.run(BookingExecutor(provider).execute(request))
    assert result['status'] == 'confirmed' and result['reconciled']
    assert provider.attempts == 1
    with service.connect() as db:
        assert db.execute('SELECT count(*) FROM bookings').fetchone()[0] == 1

def test_retry_and_wrong_receipt(tmp_path):
    service, request = fixture(tmp_path)
    provider = FaultProvider(LocalProvider(service), ['before','wrong'])
    result = asyncio.run(BookingExecutor(provider, backoff=0).execute(request))
    assert result['status'] == 'confirmed' and result['reconciled']
    assert result['receipt']['time'] == '18:30'
    assert provider.attempts == 2

def test_unknown_non_idempotent_never_retries(tmp_path):
    service, request = fixture(tmp_path)
    provider = FaultProvider(LocalProvider(service), ['timeout'])
    provider.idempotent_writes = False
    result = asyncio.run(BookingExecutor(provider, timeout=.01).execute(request))
    assert result['status'] == 'unknown' and result['handoff_required']
    assert provider.attempts == 1

def test_circuit_and_half_open():
    now = [0]
    breaker = CircuitBreaker(threshold=2,cooldown=5,clock=lambda:now[0])
    assert breaker.admit()
    breaker.failure()
    assert breaker.admit()
    breaker.failure()
    assert not breaker.admit()
    now[0] = 5
    assert breaker.admit()
    assert not breaker.admit()
    breaker.success()
    assert breaker.admit()

def test_pending_callback_and_recovery(tmp_path):
    service, request = fixture(tmp_path)
    seen = []
    async def pending(event):
        seen.append(event)
    provider = FaultProvider(LocalProvider(service), ['before'])
    result = asyncio.run(BookingExecutor(provider,backoff=0).execute(request,pending))
    assert result['status'] == 'confirmed'
    assert seen == ['pending']
