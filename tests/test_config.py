import pytest

from sentinel_dashboard import __main__ as program
from sentinel_dashboard import config
from sentinel_dashboard.store import Store

KEY = "test~key~0000000"


def write(tmp_path, sentinel="", main="", url="https://sentinel.example.org"):
    (tmp_path / "k").write_text(KEY)
    path = tmp_path / "c.conf"
    path.write_text(f"[dashboard]\ndata_dir = {tmp_path}\n{main}\n[sentinel:a]\nname = Jméno\nurl = {url}\n"
                    f"key_file = {tmp_path}/k\n{sentinel}\n", encoding="utf-8")
    return str(path)


def test_load(tmp_path):
    cfg = config.load(write(tmp_path))
    assert cfg.port == 5059 and cfg.sentinels[0].public_name == "Sentinel 1"          # never the name by itself
    assert KEY not in repr(cfg)


@pytest.mark.parametrize("options", [{"url": "http://sentinel.example.org"}, {"url": "ftp://x"}, {"sentinel": "kye_file = x"},
                                     {"main": "listen = 8.8.8.8"}, {"main": "home = 95, 0"}, {"main": "nonsense = 1"},
                                     {"sentinel": "ca_bundle = /nowhere"}, {"sentinel": "[sentinel:Bad Id]"}])
def test_refused(tmp_path, options):
    with pytest.raises(config.ConfigError):
        config.load(write(tmp_path, **options))


def test_command_line(tmp_path, capsys):
    path = write(tmp_path)
    store = Store(str(tmp_path / "dashboard.db"))
    code, poll = store.open_code("192.0.2.1")
    with pytest.raises(SystemExit):
        program.main(["--config", path, "pair", code, "--name", "tv"])                # the mode has no default
    assert program.main(["--config", path, "pair", code, "--name", "tv", "--mode", "public", "--sentinels", "b"]) == 1
    assert program.main(["--config", path, "pair", code, "--name", "tv", "--mode", "public"]) == 0
    assert store.poll(poll)
    assert program.main(["--config", path, "displays"]) == 0
    display = store.displays()[0]["id"]
    assert f"{display}  public" in capsys.readouterr().out
    assert program.main(["--config", path, "revoke", display]) == 0 and program.main(["--config", path, "revoke", display]) == 1
    assert program.main(["--config", str(tmp_path / "none"), "displays"]) == 2
    store.close()
