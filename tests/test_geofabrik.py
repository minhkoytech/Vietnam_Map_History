from datetime import UTC, date, datetime

from maphist import geofabrik


def test_a_change_file_number_is_split_into_three_folders():
    assert geofabrik.change_url(4999).endswith("/vietnam/updates/000/004/999.osc.gz")
    assert geofabrik.change_url(12, ".state.txt").endswith("/vietnam/updates/000/000/012.state.txt")
    assert geofabrik.snapshot_url(date(2026, 10, 1)).endswith("/asia/vietnam/vietnam-261001.osm.pbf")


def test_a_state_file_gives_the_number_and_the_time():
    text = """# original OSM minutely replication sequence number 7413883
timestamp=2026-12-13T21\\:20\\:59Z
sequenceNumber=4999
"""
    assert geofabrik.parse_state(text) == (4999, datetime(2026, 12, 13, 21, 20, 59, tzinfo=UTC))


def test_the_copies_are_read_from_the_page_of_vietnam():
    page = b"""<a href="https://download.geofabrik.de/asia/vietnam/vietnam-261213.osm.pbf">x</a>
    <a href="https://download.geofabrik.de/asia/vietnam/vietnam-140101.osm.pbf">x</a>
    <a href="https://download.geofabrik.de/asia/vietnam/vietnam-140101.osm.pbf.md5">md5</a>
    <a href="https://download.geofabrik.de/asia/vietnam/vietnam-latest.osm.pbf">x</a>"""
    assert geofabrik.copies(lambda url: page) == [date(2014, 1, 1), date(2026, 12, 13)]


def test_a_copy_ends_at_the_change_file_of_its_day():
    newest = (5000, datetime(2026, 12, 14, 21, 21, 21, tzinfo=UTC))
    # Read from the headers of the real copies.
    assert geofabrik.sequence_of(date(2026, 10, 1), newest) == 4926
    assert geofabrik.sequence_of(date(2026, 12, 13), newest) == 4999
    assert geofabrik.sequence_of(date(2026, 12, 14), newest) == 5000
