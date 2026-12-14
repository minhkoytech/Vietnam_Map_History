from datetime import UTC, date, datetime

from maphist import geofabrik


def test_a_change_file_number_is_split_into_three_folders():
    assert geofabrik.change_url(4999).endswith("/vietnam/updates/000/004/999.osc.gz")
    assert geofabrik.change_url(12, ".state.txt").endswith("/vietnam/updates/000/000/012.state.txt")
    assert geofabrik.snapshot_url(date(2026, 10, 1)).endswith("/asia/vietnam-261001.osm.pbf")


def test_a_state_file_gives_the_number_and_the_time():
    text = """# original OSM minutely replication sequence number 7413883
timestamp=2026-12-13T21\\:20\\:59Z
sequenceNumber=4999
"""
    assert geofabrik.parse_state(text) == (4999, datetime(2026, 12, 13, 21, 20, 59, tzinfo=UTC))
