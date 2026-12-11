"""Temporary: screenshots and videos of the touch pointer cases, so a person can look.

Not part of the pull request: this file lives on a throwaway branch and only draws the page,
saves a picture at each step and records the browser's screen, with a red dot where the
finger is. The assertions are the ones the real cases already make.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import Browser, expect

from e2e.web.doubles_browser import ENGINES, go, opened
from tests.integration.doubles_core import install
from tests.integration.doubles_web import served

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

pytestmark = [
    pytest.mark.parametrize("engine", ENGINES),
    pytest.mark.usefixtures("daemon"),
]

SHOTS = Path(os.environ.get("VISUAL_EVIDENCE_DIR", "visual-evidence"))
VIDEO_DIR = SHOTS / "videos"


@pytest.fixture(autouse=True)
def _loops_installed() -> None:
    """Overrides `e2e`'s: these cases install no flows, so nothing is fetched."""


_TOUCH_DOT = """(() => {
    const show = (e) => {
        if (e.pointerType !== 'touch') return;
        let dot = document.getElementById('evidence-dot');
        if (!dot) {
            dot = document.createElement('div');
            dot.id = 'evidence-dot';
            dot.style.cssText = 'position:fixed;left:0;top:0;width:28px;height:28px;'
                + 'margin:-14px 0 0 -14px;border-radius:50%;'
                + 'background:rgba(220,30,30,.55);border:2px solid rgba(220,30,30,.95);'
                + 'box-shadow:0 0 14px rgba(220,30,30,.85);z-index:2147483647;'
                + 'pointer-events:none;opacity:0;transition:opacity .12s;';
            document.documentElement.appendChild(dot);
        }
        dot.style.left = e.clientX + 'px';
        dot.style.top = e.clientY + 'px';
        dot.style.opacity = '1';
        if (e.type === 'pointerup' || e.type === 'pointercancel') {
            setTimeout(() => { dot.style.opacity = '0'; }, 300);
        }
    };
    for (const kind of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel']) {
        document.addEventListener(kind, show, true);
    }
})()"""

_new_context = Browser.new_context


def _recorded(self, **kwargs):
    """A context that records its screen and draws the finger where it touches."""
    kwargs["record_video_dir"] = str(VIDEO_DIR)
    context = _new_context(self, **kwargs)
    context.add_init_script(_TOUCH_DOT)
    return context


Browser.new_context = _recorded


def _videos() -> set[Path]:
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    return set(VIDEO_DIR.glob("*.webm"))


def _keep(before: set[Path], engine: str, name: str) -> None:
    """Waits for the context's video to be written, and gives it a name."""
    dest = VIDEO_DIR / f"{engine}-{name}.webm"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        new = _videos() - before
        if new:
            src = max(new, key=lambda one: one.stat().st_mtime)
            size = src.stat().st_size
            time.sleep(0.6)
            if src.exists() and src.stat().st_size == size:
                src.replace(dest)
                return
        time.sleep(0.2)
    raise AssertionError(f"no video was written for {engine} {name}")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, asking: None) -> Path:
    """The stand-in `claude` alone on PATH, a home of its own with folders in it, a project."""
    at = install(tmp_path, monkeypatch)
    home = tmp_path / "home"
    (home / "work" / "app").mkdir(parents=True)
    (home / ".ssh").mkdir()
    (home / ".ssh" / "id_ed25519").write_text("not a key\n")
    return at


def _folder(page: Page, project: Path) -> Locator:
    return page.locator(
        f"[data-hmz=workspace][data-path='{project.resolve()}'] .side-folder"
    )


def _touch_point(target: Locator) -> dict[str, float]:
    box = target.bounding_box()
    assert box is not None
    return {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}


_TOUCH = """(el, [kind, point, buttons]) => el.dispatchEvent(new PointerEvent(kind, {
    bubbles: true, cancelable: true, composed: true, pointerType: 'touch',
    pointerId: 1, isPrimary: true, button: 0, buttons,
    clientX: point.x, clientY: point.y}))"""


def _touch(target: Locator, kind: str, point: dict[str, float], buttons: int) -> None:
    target.evaluate(_TOUCH, [kind, point, buttons])


def _long_press(page: Page, target: Locator, hold: int = 550) -> None:
    point = _touch_point(target)
    _touch(target, "pointerdown", point, 1)
    page.wait_for_timeout(hold)
    _touch(target, "pointerup", point, 0)


def _caption(page: Page, text: str) -> None:
    page.evaluate(
        """(text) => {
            let el = document.getElementById('evidence-caption');
            if (!el) {
                el = document.createElement('div');
                el.id = 'evidence-caption';
                el.style.cssText = 'position:fixed;left:12px;bottom:12px;'
                    + 'z-index:2147483647;background:rgba(190,20,20,.94);color:#fff;'
                    + 'font:600 14px/1.4 system-ui,sans-serif;padding:6px 10px;'
                    + 'border-radius:6px;pointer-events:none;'
                    + 'max-width:calc(100vw - 24px);';
                document.body.appendChild(el);
            }
            el.textContent = text;
        }""",
        text,
    )


def _shot(page: Page, engine: str, name: str) -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / f"{engine}-{name}.png"))


_ITEM_CLICK = """() => {
    const item = [...document.querySelectorAll('.popover.context [role=menuitem]')]
        .find((one) => one.textContent.includes('Copy path'))
    item.click()
}"""


def test_long_press_opens_the_same_menu(project: Path, engine: str) -> None:
    before = _videos()
    with served() as site, opened(site, engine=engine, touch=True) as page:
        menu = page.locator(".popover.context")
        _long_press(page, _folder(page, project))
        expect(menu).to_be_visible()
        expect(menu.locator(".context-head")).to_have_text(str(project.resolve()))
        _caption(page, f"{engine}: hold 550 ms -> the same menu a right click opens")
        _shot(page, engine, "01-long-press-menu")
        page.wait_for_timeout(800)
    _keep(before, engine, "01-long-press-menu")


def test_move_cancels(project: Path, engine: str) -> None:
    before = _videos()
    with served() as site, opened(site, engine=engine, touch=True) as page:
        folder = _folder(page, project)
        point = _touch_point(folder)
        _touch(folder, "pointerdown", point, 1)
        page.wait_for_timeout(300)
        _touch(folder, "pointermove", {"x": point["x"] + 40, "y": point["y"]}, 1)
        page.wait_for_timeout(700)
        expect(page.locator(".popover.context")).to_have_count(0)
        _caption(page, f"{engine}: press, move 40 px, wait 500 ms -> no menu opens")
        _shot(page, engine, "02-move-cancelled")
        page.wait_for_timeout(600)
        _touch(folder, "pointerup", point, 0)
    _keep(before, engine, "02-move-cancelled")


def test_scroll_cancels(project: Path, engine: str) -> None:
    before = _videos()
    with served() as site, opened(site, engine=engine, touch=True) as page:
        folder = _folder(page, project)
        point = _touch_point(folder)
        _touch(folder, "pointerdown", point, 1)
        page.wait_for_timeout(300)
        folder.evaluate("(el) => el.dispatchEvent(new Event('scroll'))")
        page.wait_for_timeout(700)
        expect(page.locator(".popover.context")).to_have_count(0)
        _caption(page, f"{engine}: press, scroll, wait 500 ms -> no menu opens")
        _shot(page, engine, "03-scroll-cancelled")
        page.wait_for_timeout(600)
        _touch(folder, "pointerup", point, 0)
    _keep(before, engine, "03-scroll-cancelled")


def test_lift_click_is_eaten_then_the_tap_is_the_users(
    project: Path, engine: str
) -> None:
    before = _videos()
    with served() as site, opened(site, engine=engine, touch=True) as page:
        folder = _folder(page, project)
        point = _touch_point(folder)
        _touch(folder, "pointerdown", point, 1)
        page.wait_for_timeout(550)
        menu = page.locator(".popover.context")
        expect(menu).to_be_visible()
        _touch(folder, "pointerup", point, 0)
        page.evaluate(_ITEM_CLICK)
        expect(menu).to_be_visible()
        _caption(page, f"{engine}: the lift's click was eaten; the menu is still open")
        _shot(page, engine, "04-lift-click-eaten")
        page.wait_for_timeout(600)
        page.evaluate(_ITEM_CLICK)
        expect(menu).to_have_count(0)
        _caption(page, f"{engine}: a tap 300 ms after the lift chooses the item")
        _shot(page, engine, "05-tap-after-300ms-closes")
        page.wait_for_timeout(800)
    _keep(before, engine, "04-lift-click")


def test_320_pixel_menu_fits(project: Path, engine: str) -> None:
    before = _videos()
    with served() as site, opened(site, engine=engine, touch=True) as page:
        go(page, "/new?flow=chat")
        page.set_viewport_size({"width": 320, "height": 568})
        page.locator(".bar-side").click()
        expect(page.locator(".app")).to_have_class(re.compile(r"\bside-open\b"))
        page.wait_for_timeout(250)
        _long_press(page, _folder(page, project))
        menu = page.locator(".popover.context")
        expect(menu).to_be_visible()
        box = menu.bounding_box()
        assert box is not None
        assert box["x"] >= 0 and box["x"] + box["width"] <= 320
        assert box["y"] >= 0 and box["y"] + box["height"] <= 568
        _caption(page, f"{engine}: 320 px window -> the menu is drawn whole")
        _shot(page, engine, "06-320px-menu")
        page.wait_for_timeout(800)
    _keep(before, engine, "05-320px-menu")


def test_desktop_right_click_unchanged(project: Path, engine: str) -> None:
    before = _videos()
    with served() as site, opened(site, engine=engine) as page:
        _folder(page, project).click(button="right")
        menu = page.locator(".popover.context")
        expect(menu).to_be_visible()
        _caption(page, f"{engine}: desktop right click -> the menu, unchanged")
        _shot(page, engine, "07-desktop-right-click-menu")
        page.wait_for_timeout(800)
    _keep(before, engine, "06-desktop-right-click")


def test_text_area_keeps_the_browsers_own_menu(project: Path, engine: str) -> None:
    before = _videos()
    with served() as site, opened(site, engine=engine, touch=True) as page:
        go(page, "/new?flow=chat")
        composer = page.locator("[data-hmz=composer-text]")
        _long_press(page, composer)
        expect(page.locator(".popover.context")).to_have_count(0)
        _caption(
            page,
            f"{engine}: hold 550 ms on the composer -> no custom menu; "
            "the browser keeps its own",
        )
        _shot(page, engine, "08-text-area-no-custom-menu")
        page.wait_for_timeout(800)
    _keep(before, engine, "07-text-area")
