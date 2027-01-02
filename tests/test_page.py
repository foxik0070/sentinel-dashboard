"""The real page in a headless Chrome. Skipped where there is no Chrome."""
import asyncio
import json

import pytest

from demo.fake_sentinel import demo_worlds
from tests.browser import CHROME, PROBLEMS, browser

pytestmark = pytest.mark.skipif(not CHROME, reason="no Chrome")

TV, TABLET, TABLET_UP, UP = (1920, 1080), (1280, 800), (800, 1280), (1080, 1920)
READY = "!!document.querySelector('.hd .t') && document.querySelector('.hd .t').textContent !== ''"


async def approve(setup, **options):
    """What the administrator does at the command line, as soon as the page has its code."""
    for _ in range(100):
        row = setup.store.db.execute("SELECT code FROM codes WHERE display IS NULL").fetchone()
        if row:
            return setup.store.approve(row["code"], name="screen", sentinels=[r.cfg.id for r in setup.readers], **options)
        await asyncio.sleep(0.1)
    raise AssertionError("the page asked for no code")


async def show(setup, size, worlds=None, **options):
    worlds = worlds or demo_worlds()
    await setup.start(*worlds)
    await setup.read()
    options.setdefault("mode", "full")
    options.setdefault("night", "off")
    url = str(setup.client.make_url("/")).replace("127.0.0.1", "localhost")          # the cookie is Secure
    return browser(url, setup.tmp_path / "chrome", *size), options


async def shown(setup, page, options):
    await approve(setup, **options)
    try:
        await page.wait(READY)
    except TimeoutError:
        print("DIAG", repr(await page.text()), page.errors, [dict(r) for r in setup.store.db.execute("SELECT code, display, address FROM codes")],
              [(d["id"], d["last_seen"]) for d in setup.store.displays()],
              await page.evaluate("JSON.stringify({pairing, data: !!data, night: data && data.night, etag, cls: document.getElementById('stage').className})"))
        raise
    await page.evaluate("document.fonts.ready.then(() => 1)")


@pytest.mark.parametrize("size", [TV, TABLET, TABLET_UP, UP, (1280, 720), (2560, 1440), (3840, 2160), (1366, 768), (390, 844)], ids=lambda s: "x".join(map(str, s)))
async def test_full_picture(setup, size):
    chrome, options = await show(setup, size)
    async with chrome as page:
        await shown(setup, page, options)
        words = await page.text()
        for expected in ("Disk /var je plný na 93 %", "Stroj build-03 neodpovídá", "Vážné nálezy", "Služba dnes",
                         "J. Priklad", "útoků dnes", "db-01", "Služby"):
            assert expected in words
        assert await page.evaluate(PROBLEMS) == []
        assert page.errors == []


@pytest.mark.parametrize("case", ["public", "ok", "today", "weak", "weak-portrait", "english", "night", "long", "many", "no-alert", "no-alert-portrait"])
async def test_other_pictures(setup, case):
    options, worlds = {}, demo_worlds("ok" if case == "ok" else "normal", old=case == "today")
    home, work = worlds
    if case == "public":
        options["mode"] = "public"
    if case == "weak":
        options["weak"] = True
    if case == "english":
        options["lang"] = "en"
    if case == "night":
        hour = __import__("datetime").datetime.now().hour
        options["night"] = f"{hour}-{(hour + 2) % 24}"
    if case == "long":
        for n in range(3):
            home.add("critical", "Velmi dlouhý název nálezu " * 8, "a-very-long-machine-name." * 3 + str(n), "disk")
        work.hosts += ["x" * 60]
        work.states["x" * 60] = "off"
    if case == "many":
        work.hosts += [f"n{i}" for i in range(600)]
    if case.startswith("no-alert"):
        home.alert = False
    size = TV
    if case == "weak-portrait":
        options["weak"], size = True, UP
    if case == "no-alert-portrait":
        size = UP
    chrome, options = await show(setup, size, worlds, **options)
    async with chrome as page:
        await shown(setup, page, options)
        words = await page.text()
        assert await page.evaluate(PROBLEMS) == []
        assert page.errors == []
        expected = {"public": "Plný disk", "ok": "v pořádku", "today": "Vážné nálezy", "weak": "Odkud", "weak-portrait": "Odkud", "english": "Serious findings",
                    "night": "Vážné nálezy", "long": "kritických", "many": "Stroje", "no-alert": "Stroje", "no-alert-portrait": "Stroje"}[case]
        assert expected in words
        if case == "public":
            for secret in ("db-01", "build-03", "web-a", "Priklad", "Domov", "Práce", "/var", "Zálohování", "openssl"):
                assert secret not in words


async def test_hostile_text_is_only_text(setup):
    home, work = demo_worlds()
    home.add("critical", '<img src=x onerror="window.owned=1">', "<b>host</b>", "disk")
    chrome, options = await show(setup, TV, (home, work))
    async with chrome as page:
        await shown(setup, page, options)
        assert "<img src=x" in await page.text()
        assert not await page.evaluate("window.owned || document.querySelector('#stage img')")


async def test_pairing_screen_and_revoking(setup):
    chrome, _ = await show(setup, TV)
    async with chrome as page:
        await page.wait("!!document.querySelector('.pair .code')")
        assert await page.evaluate(PROBLEMS) == []
        display = await approve(setup, mode="full", night="off")
        await page.wait(READY)
        setup.store.revoke(display)
        # within one question the picture is gone and a new code is offered
        await page.wait("!!document.querySelector('.pair .code')", 15)
        assert "db-01" not in await page.text()


async def test_a_lost_question_keeps_the_code(setup):
    """One request that fails on the way must not replace the code: the approval of it would be lost."""
    chrome, _ = await show(setup, TV)
    async with chrome as page:
        await page.wait("!!document.querySelector('.pair .code')")
        await page.evaluate("""(() => { const real = window.fetch; window.fetch = (url, ...rest) => {
          if (url !== '/v1/pair/poll' || window.lost) return real(url, ...rest);
          window.lost = true;
          return Promise.reject(new TypeError('Failed to fetch'));
        }; })()""")
        await approve(setup, mode="full", night="off")
        await page.wait(READY)
        assert await page.evaluate("window.lost")


# CSS size and device scale factor of a mobile viewport, as the WebView of a television or a phone has it
@pytest.mark.parametrize("view", [(960, 540, 2), (1280, 720, 1.5), (1920, 1080, 1), (1366, 768, 1), (540, 960, 2), (390, 844, 3)],
                         ids=lambda v: "{}x{}@{}".format(*v))
async def test_pairing_screen_is_whole_in_a_mobile_viewport(setup, view):
    await setup.start()
    url = str(setup.client.make_url("/")).replace("127.0.0.1", "localhost")
    async with browser(url, setup.tmp_path / "chrome", *view, mobile=True) as page:
        await page.wait("!!document.querySelector('.pair .code')")
        outside = await page.evaluate(f"""[...document.querySelectorAll('.pair, .pair *')].filter(e => {{
          const b = e.getBoundingClientRect();
          return b.left < -1 || b.top < -1 || b.right > {view[0]} + 1 || b.bottom > {view[1]} + 1;
        }}).map(e => e.tagName + ' ' + e.textContent.slice(0, 30))""")
        assert outside == []


@pytest.mark.parametrize("view", [(3840, 2160, 1), (960, 540, 2), (2560, 1440, 1), (1366, 768, 1), (390, 844, 3)],
                         ids=lambda v: "{}x{}@{}".format(*v))
async def test_drawn_at_the_pixels_of_the_screen(setup, view):
    width, height, dpr = view
    await setup.start(*demo_worlds())
    await setup.read()
    url = str(setup.client.make_url("/")).replace("127.0.0.1", "localhost")
    # backing store against the pixels the canvas covers on the screen (its box is after the scaling of the stage)
    blurry = """[...document.querySelectorAll('canvas')].filter(c => c.getBoundingClientRect().width).filter(c =>
      Math.abs(c.width - c.getBoundingClientRect().width * devicePixelRatio) > 2).map(c => c.className + ' ' + c.width)"""
    async with browser(url, setup.tmp_path / "chrome", width, height, dpr, mobile=True) as page:
        await page.wait("!!document.querySelector('.pair .qr, .pair .code')")
        assert await page.evaluate(blurry) == []
        # the QR code (only shown for a network address): whole screen pixels for every module
        await page.evaluate("offerScreen('x', qrPicture('https://192.0.2.5:5059/p#v=1&s=' + 'a'.repeat(32) + '&c=ABCDEFGH')); 1")
        assert await page.evaluate(blurry) == []
        assert await page.evaluate("stage.querySelector('.qr').width > 0")
        await shown(setup, page, {"mode": "full", "night": "off"})
        await page.wait("frames > 0 && !!document.querySelector('.sky').width")
        assert await page.evaluate("document.querySelectorAll('canvas').length") >= 2
        assert await page.evaluate(blurry) == []
        assert await page.evaluate(PROBLEMS) == []
        # no bars: the stage has the shape of the screen
        box = await page.evaluate("(b => [b.width, b.height])(stage.getBoundingClientRect())")
        assert abs(box[0] - width) < 10 and abs(box[1] - height) < 10        # 8 units of drift and rounding


async def test_new_finding_and_silent_sentinel(setup):
    home, work = demo_worlds()
    chrome, options = await show(setup, TV, (home, work))
    async with chrome as page:
        await shown(setup, page, options)
        work.add("critical", "Zneužívaná zranitelnost v openssl", "web1", "vulnerability")
        for reader in setup.readers:
            reader.due.clear()
        await setup.read()
        await page.wait("!!document.querySelector('.alarm')", 25)
        assert await page.evaluate(PROBLEMS) == []
        # the next drawing must not fade the band in again (no flashing) nor draw the globe anew
        await page.evaluate("window.canvas = document.querySelector('canvas'); render(); 1")
        assert await page.evaluate("!document.querySelector('.alarm.in') && window.canvas === document.querySelector('canvas')")
        work.down = True
        for _ in range(3):
            setup.readers[1].due.clear()
            await setup.readers[1].poll(setup.session)
        await page.wait("document.body.innerText.includes('neodpovídá od')", 25)
        words = await page.text()
        assert "Práce: stav ze" in words and "poslední stav ze" in words and "v pořádku\n" not in words.split("Stroje")[0]
        assert await page.evaluate(PROBLEMS) == []
        assert page.errors == []


async def test_alarm_of_another_sentinel_sounds_at_night(setup):
    """The controlling Sentinel says night and no sound; the other one's new critical still shows and sounds."""
    home, work = demo_worlds()
    home.settings = {"sound": False, "night": "0-23", "hide": ["findings"]}
    chrome, options = await show(setup, TV, (home, work), sound=True, night="0-23")
    await setup.read()
    async with chrome as page:
        await approve(setup, **options)
        await page.wait("!!data")
        await page.evaluate("window.tones = 0; window.AudioContext = class { constructor() { window.tones++; throw new Error(); } }; 1")
        work.add("critical", "Zneužívaná zranitelnost v openssl", "web1", "vulnerability")
        for reader in setup.readers:
            reader.due.clear()
        await setup.read()
        await page.wait("!!document.querySelector('.alarm') || !!document.querySelector('.night')", 25)
        await page.wait("window.tones === 1", 25)
        await page.wait("!!document.querySelector('.alarm')", 5)
        assert await page.evaluate("data.sound === false && !isNight() && !!document.querySelector('.f')")
        assert page.errors == []


async def test_globe_turns_only_when_it_is_seen(setup):
    chrome, options = await show(setup, TV)
    async with chrome as page:
        await shown(setup, page, options)
        picture = "document.querySelector('.sky').toDataURL()"
        first = await page.evaluate(picture)
        await page.wait(f"{picture} !== {json.dumps(first)}", 5)
        # the frame rate is capped
        before = await page.evaluate("frames")
        await asyncio.sleep(2)
        assert 0 < await page.evaluate("frames") - before <= 35
        # the list names the countries with their counts, the one in front is marked
        assert "Nizozemsko\n96" in await page.text() and "Indie\n27" in await page.text()
        assert await page.evaluate("document.querySelector('.from.on').dataset.code === front")
        for hidden in (True, False):
            await page.evaluate(f"Object.defineProperty(document, 'hidden', {{ get: () => {str(hidden).lower()}, configurable: true }});"
                                "document.dispatchEvent(new Event('visibilitychange'))")
            await asyncio.sleep(0.5)
            before = await page.evaluate("frames")
            await asyncio.sleep(1)
            assert (await page.evaluate("frames") == before) is hidden
        await page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        await asyncio.sleep(0.5)
        before = await page.evaluate("frames")
        await asyncio.sleep(1)
        assert await page.evaluate("frames") == before
        # at night there is no globe and nothing is drawn
        await page.call("Emulation.setEmulatedMedia", features=[])
        await page.evaluate("isNight = () => true; render(); 1")
        await asyncio.sleep(0.5)
        before = await page.evaluate("frames")
        await asyncio.sleep(1)
        assert await page.evaluate("frames") == before and not await page.evaluate("document.querySelector('.sky')")
        assert page.errors == []


@pytest.mark.parametrize("size", ["larger", "smaller"])
async def test_settings_of_sentinel(setup, size):
    worlds = demo_worlds()
    for world in worlds:
        world.settings = {}
    worlds[0].settings = {"size": size, "hide": ["duty", "details", "clock"], "globe": False, "pulses": False}
    chrome, options = await show(setup, TV, worlds)
    await setup.read()                                          # the display is paired later, the settings are kept
    async with chrome as page:
        await shown_settings(setup, page, options, size)


async def shown_settings(setup, page, options, size):
    await approve(setup, **options)
    await page.wait("!!document.querySelector('.f') && document.getElementById('stage').classList.contains('text-%s')" % size)
    await page.evaluate("document.fonts.ready.then(() => 1)")
    words = await page.text()
    assert "Služba dnes" not in words and "Služby" not in words and "Vážné nálezy" in words
    assert await page.evaluate("document.querySelector('.hd .t').offsetParent === null && !document.querySelector('.tabs')")
    assert await page.evaluate("globeTimer") in (0, None)
    assert await page.evaluate(PROBLEMS) == []
    assert page.errors == []


@pytest.mark.parametrize("lang", ["cs", "en"])
@pytest.mark.parametrize("count", [9, 36, 240])
async def test_headline_of_many_high_findings_is_not_cut(setup, count, lang):
    home, work = demo_worlds()
    for world in (home, work):
        world.findings = [f for f in world.findings if f[0] != "critical"]
    home.findings = [f for f in home.findings if f[0] != "high"]
    work.findings = [f for f in work.findings if f[0] != "high"]
    for n in range(count):
        home.add("high", f"finding {n}", f"host-{n}", "disk")
    chrome, options = await show(setup, TV, (home, work), lang=lang)
    async with chrome as page:
        await shown(setup, page, options)
        box = "(e => [e.scrollWidth - e.clientWidth, Math.round(e.querySelector('.w').getBoundingClientRect().right - e.closest('.p').getBoundingClientRect().right)])(document.querySelector('.big'))"
        overflow, beyond = await page.evaluate(box)
        assert overflow <= 0 and beyond <= 0
