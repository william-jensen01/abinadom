"""The builds pair each result of ordered_map with its input by position."""
from utils.parallel import MIN_ITEMS, ordered_map


def test_results_come_back_in_input_order():
    """Out of order, talks would be stored with other talks' text and kickers."""
    words = [f"talk {i} " * (1 + 5000 * (i % 7 == 0)) for i in range(MIN_ITEMS * 2)]   # some take far longer
    with ordered_map(len(words)) as pmap:
        assert list(pmap(str.upper, words)) == [w.upper() for w in words]
