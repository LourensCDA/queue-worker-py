import controllers


def test_new_id_not_sent(db):
    assert controllers.checkSent(db, "abc") is False


def test_insert_then_check(db):
    assert controllers.insertSent(
        db, {"id": "abc", "channel": "sms", "recipient": "27000000001"}
    )
    assert controllers.checkSent(db, "abc") is True


def test_insert_twice_is_ignored(db):
    data = {"id": "abc", "channel": "sms", "recipient": "27000000001"}
    assert controllers.insertSent(db, data) is True
    assert controllers.insertSent(db, data) is False


def test_same_number_different_id_is_not_a_duplicate(db):
    # the old design keyed on cell number and blocked every later SMS
    controllers.insertSent(db, {"id": "m1", "channel": "sms", "recipient": "27000000001"})
    assert controllers.checkSent(db, "m2") is False
