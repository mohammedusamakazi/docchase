from app.documents.confidence import Evidence, score


def test_full_evidence_reaches_the_critical_threshold():
    assert score(Evidence(True, True, True, True)) >= 0.98


def test_without_track_record_a_field_stays_below_critical():
    assert score(Evidence(True, True, True, False)) < 0.98


def test_failed_check_caps_confidence():
    assert score(Evidence(True, True, False, True)) == 0.30


def test_ungrounded_value_is_never_accepted():
    assert score(Evidence(False, True, True, True)) < 0.90
