import pytest
from app.discovery import discover, vector, cosine


def report(*patterns):
    return {'providers': [{'provider': 'baseline', 'runs': [
        {'id': 'scenario-' + str(i), 'family': 'test', 'passed': not p,
         'findings': [{'layer': layer, 'fields': [field]} for layer, field in p]}
        for i, p in enumerate(patterns)]}]}


def test_cluster_and_novelty():
    known = report([('intent_extraction', 'party_size')])
    current = report([('intent_extraction', 'party_size')],
                     [('intent_extraction', 'party_size')],
                     [('booking_outcome', 'date')], [])
    result = discover(current, known)
    assert result['failure_runs'] == 3
    assert len(result['clusters']) == 2
    assert result['clusters'][0]['novel_candidates'] == 1
    assert result['clusters'][1]['size'] == 2
    assert result['review_queue'][-1]['reason'] == 'random_apparent_success'
    assert result == discover(current, known)


def test_no_reference_does_not_claim_novelty():
    result = discover(report([('response', 'required_notice')]))
    assert result['clusters'][0]['members'][0]['novel_candidate'] is None


def test_empty_failure_set():
    result = discover(report([], []), sample_size=1)
    assert not result['clusters']
    assert len(result['review_queue']) == 1


def test_reject_raw_text():
    with pytest.raises(ValueError):
        discover(report([('response', 'My name is Guest')]))


def test_normalization():
    a = vector(['intent_extraction:party_size'])
    assert cosine(a, a) == pytest.approx(1)
