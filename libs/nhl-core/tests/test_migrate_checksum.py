import hashlib

from nhl_core.migrate import accepted_checksums, checksum

SQL_LF = b"CREATE TABLE t (id int);\nINSERT INTO t VALUES (1);\n"
SQL_CRLF = SQL_LF.replace(b"\n", b"\r\n")


def test_checksum_ignores_line_endings():
    assert checksum(SQL_LF) == checksum(SQL_CRLF)


def test_hashes_stored_by_older_runners_still_match():
    # Older runners stored sha256 of the raw file: LF on Linux, CRLF on a Windows checkout.
    old_lf = hashlib.sha256(SQL_LF).hexdigest()
    old_crlf = hashlib.sha256(SQL_CRLF).hexdigest()
    for current_file in (SQL_LF, SQL_CRLF):
        assert {old_lf, old_crlf} <= accepted_checksums(current_file)


def test_a_real_change_is_still_detected():
    edited = SQL_LF.replace(b"(1)", b"(2)")
    assert hashlib.sha256(SQL_LF).hexdigest() not in accepted_checksums(edited)
    assert checksum(SQL_LF) not in accepted_checksums(edited)
