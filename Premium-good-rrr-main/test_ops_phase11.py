import logging, os, subprocess, sys, textwrap
import main


def test_redact_filter_hides_secrets():
    f = main._RedactFilter()
    rec = logging.LogRecord("x", logging.INFO, "", 0,
        "GET https://rpc.example/?api-key=SECRET123&x=1 bot123456789:AAAAAAAAAAAAAAAAAAAAAAAAAA", (), None)
    f.filter(rec)
    assert "SECRET123" not in rec.msg and "AAAAAAAAAAAAAAAAAAAA" not in rec.msg


def test_redact_filter_hides_base58_key():
    f = main._RedactFilter()
    key = "5" + "K" * 86
    rec = logging.LogRecord("x", logging.INFO, "", 0, "key " + key, (), None)
    f.filter(rec)
    assert key not in rec.msg


def test_second_instance_refused(tmp_path):
    main.acquire_instance_lock(str(tmp_path))
    code = textwrap.dedent(f"""
        import sys; sys.path.insert(0, {os.path.dirname(main.__file__)!r})
        import main
        try:
            main.acquire_instance_lock({str(tmp_path)!r})
        except RuntimeError:
            sys.exit(7)
    """)
    assert subprocess.run([sys.executable, "-c", code]).returncode == 7
