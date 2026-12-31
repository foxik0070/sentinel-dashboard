"""Public mode: a Sentinel made of marks. No answer to a public display and no log may hold any of them."""
import json
import logging

from demo.fake_sentinel import World
from tests.conftest import cookie

MARK = "zzMARK"


class Marked(World):
    """Every name, address, person, path and text is a mark, also in fields nobody knows."""

    def overview(self):
        out = super().overview()
        for item in out["todo"]["items"]:
            item.update(kind=f"{MARK}kind", detector=f"{MARK}detector", ip=f"{MARK}ip", extra={"a": f"{MARK}extra"})
        out["od_posledne"]["polozky"] = [dict(out["todo"]["items"][0])]
        out["new_field"] = f"{MARK}field"
        return out

    def agents(self):
        out = super().agents()
        for agent in out["agents"]:
            agent.update(web_ui_url=f"http://{MARK}url", address=f"{MARK}address", cluster=f"{MARK}cluster", new=f"{MARK}new")
            agent["load"]["disk_path"] = f"/{MARK}path"
        return out

    def plan(self, month):
        out = super().plan(month)
        for duty in [out["current"], *out["days"]]:
            duty.update(l1={"name": f"{MARK}person"}, l2={"name": f"{MARK}person2"}, note=f"{MARK}note")
        out.update(link=f"http://{MARK}table", sheet=f"{MARK}sheet")
        return out


def world(**options):
    w = Marked([f"{MARK}host{i}" for i in range(5)],
               [("critical", f"{MARK}title", f"{MARK}host1", "disk", 5), ("high", f"{MARK}other", f"{MARK}host2", "files", 9)],
               {f"{MARK}host1": "critical", f"{MARK}host3": "off"}, **options)
    return w


async def test_public_state_holds_no_mark(setup, caplog):
    caplog.set_level(logging.DEBUG)
    w = world()
    await setup.start(w, names=[(f"{MARK}institution", "Síť A")], home="50.1234, 14.5678")
    await setup.read()
    key, _ = setup.pair("public")
    w.add("critical", f"{MARK}fresh", f"{MARK}host4", "attack")
    for reader in setup.readers:
        reader.due.clear()
    await setup.read()
    r = await setup.client.get("/v1/state?mode=full", headers=cookie(key))            # there is no such switch
    body = await r.text()
    state = json.loads(body)
    assert state["mode"] == "public" and state["alarm"]["n"] == 1
    assert MARK not in body
    assert "home" not in state and "50.1" not in body and "14.5" not in body
    assert state["findings"][0]["kind"] == "other"                  # an unknown kind is not passed on
    assert state["machines"]["total"] == 5 and set(state["machines"]["list"][0]) == {"state"}
    assert state["services"] == {"up": 5, "total": 6}
    assert state["duty"] == [{"s": 0, "filled": False, "read": True}]        # a note of the day is nobody
    assert all(set(d) == {"v"} for d in state["disks"] + state["temps"])
    assert MARK not in caplog.text


async def test_full_display_sees_the_same_sentinel(setup):
    """Proof that the marks really travel, so that the test above tests something."""
    await setup.start(world(), names=[(f"{MARK}institution", "Síť A")])
    await setup.read()
    key, _ = setup.pair("full")
    body = await (await setup.client.get("/v1/state", headers=cookie(key))).text()
    for part in ("institution", "title", "host1", "note", "path"):
        assert MARK + part in body
    for never in ("url", "address", "cluster", "new\"", "field", "extra", "detector", "table", "sheet", "ip\""):
        assert MARK + never not in body, never


async def test_broken_answers_do_not_reach_the_log(setup, caplog):
    w = world()
    w.overview = lambda: {"issues": f"{MARK}broken"}
    w.agents = lambda: {"agents": f"{MARK}broken"}
    await setup.start(w)
    caplog.set_level(logging.DEBUG)
    await setup.read()
    key, _ = setup.pair("public")
    body = await (await setup.client.get("/v1/state", headers=cookie(key))).text()
    assert MARK not in body and MARK not in caplog.text


async def test_types_are_forced(setup):
    """A text where a number belongs must not travel to a public display."""
    w = world()
    original = w.agents

    def agents():
        out = original()
        for agent in out["agents"]:
            agent["load"] = {"disk": f"{MARK}disk", "temp_cpu": f"{MARK}temp"}
        return out
    w.agents = agents
    await setup.start(w)
    await setup.read()
    key, _ = setup.pair("public")
    body = await (await setup.client.get("/v1/state", headers=cookie(key))).text()
    assert MARK not in body and json.loads(body)["disks"] == []
