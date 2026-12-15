from app.benchmark import benchmark
from app.conversation import DemoParser


def test_independent_intent_benchmark():
    result = benchmark({'baseline': DemoParser()}, repeats=2)['providers'][0]
    assert result['total'] == 18
    assert result['passed'] == result['total'], result['runs']
    assert result['failure_layers'] == {}
    assert result['cost_per_successful_task'] is None


def test_wrong_intent_detected_even_when_booking_succeeds():
    class WrongParty(DemoParser):
        name = 'wrong-party'
        def extract(self, text, now):
            result = super().extract(text, now)
            if result.party_size == 4:
                result.party_size = 2
            return result
    result = benchmark({'wrong': WrongParty()})['providers'][0]
    assert result['passed'] < result['total']
    assert result['failure_layers']['intent_extraction'] > 0
    assert result['failure_layers']['booking_outcome'] > 0
