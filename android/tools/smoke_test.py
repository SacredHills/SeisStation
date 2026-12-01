"""Drive the installed app on an emulator (rootable image) and check what is on screen.

Usage: python smoke_test.py SeisStation.apk
"""
import io
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from PIL import Image

PACKAGE = "net.seisstation.android"
STATION = re.compile(r"^[A-Z0-9]{1,2}\.[A-Z0-9]{3,5}$")


def adb(*args, check=True, binary=False):
    result = subprocess.run(["adb", *args], capture_output=True, timeout=180)
    if check and result.returncode:
        raise SystemExit(f"adb {' '.join(args)} failed: {result.stderr.decode(errors='replace')}")
    return result.stdout if binary else result.stdout.decode(errors="replace")


def nodes():
    """(text, centre) of everything on screen that has text."""
    for _ in range(5):
        adb("shell", "rm", "-f", "/sdcard/ui.xml")
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", check=False)
        xml = adb("shell", "cat", "/sdcard/ui.xml", check=False)
        if xml.startswith("<?xml"):
            found = []
            for node in ET.fromstring(xml).iter("node"):
                text = node.get("text") or ""
                if text:
                    x0, y0, x1, y1 = map(int, re.findall(r"-?\d+", node.get("bounds")))
                    found.append((text, ((x0 + x1) // 2, (y0 + y1) // 2)))
            return found
        time.sleep(2)
    raise SystemExit("cannot read the screen")


def wait_for(pattern, seconds=60):
    deadline = time.time() + seconds
    seen = []
    while time.time() < deadline:
        alive()
        seen = nodes()
        for text, centre in seen:
            if re.search(pattern, text):
                # a system dialog from the slow emulator itself must not count as the app
                print(f"  found {text!r}")
                return centre
        for text, centre in seen:
            if text == "Wait":
                tap(centre)
                start()
        time.sleep(3)
    raise SystemExit(f"never saw {pattern!r}; on screen: {[t for t, _ in seen]}")


def tap(centre):
    adb("shell", "input", "tap", str(centre[0]), str(centre[1]))
    time.sleep(2)


def open_tab(name):
    print(f"tab {name}")
    matches = [c for t, c in nodes() if t == name]
    if not matches:
        wait_for(f"^{name}$", 20)
        matches = [c for t, c in nodes() if t == name]
    # the navigation bar is lowest on a phone, the rail leftmost on a tablet (where the map
    # also has a "Stations" button)
    width, height = screen_size()
    if min(width, height) >= 1200:
        tap(min(matches, key=lambda c: c[0]))
    else:
        tap(max(matches, key=lambda c: c[1] - c[0]))


def alive():
    crashes = adb("logcat", "-d", "-b", "crash")
    if PACKAGE in crashes:
        print(crashes[-8000:])
        raise SystemExit("the app crashed")


def area(name):
    """Screen rectangle of the chart with this description."""
    for _ in range(10):
        nodes()
        for node in ET.fromstring(adb("shell", "cat", "/sdcard/ui.xml")).iter("node"):
            if node.get("content-desc") == name:
                return tuple(map(int, re.findall(r"-?\d+", node.get("bounds"))))
        time.sleep(3)
    raise SystemExit(f"no {name!r} on screen")


def share(name, colour, tolerance, middle=1.0):
    """Part of a chart's pixels (or of its middle) close to a colour."""
    x0, y0, x1, y1 = area(name)
    dx, dy = int((x1 - x0) * (1 - middle) / 2), int((y1 - y0) * (1 - middle) / 2)
    box = (x0 + dx, y0 + dy, x1 - dx, y1 - dy)
    image = Image.open(io.BytesIO(adb("exec-out", "screencap", "-p", binary=True))).convert("RGB").crop(box)
    # one colour, or several of which any counts
    wanted = colour if isinstance(colour[0], tuple) else (colour,)
    hits = sum(1 for p in image.getdata()
               if any(abs(p[0] - r) + abs(p[1] - g) + abs(p[2] - b) <= tolerance for r, g, b in wanted))
    return hits / max(1, image.width * image.height)


def need(name, what, colour, least, seconds=60, tolerance=45, middle=1.0):
    deadline = time.time() + seconds
    while True:
        got = share(name, colour, tolerance, middle)
        if got >= least:
            print(f"  {what}: {got:.2%} of the {name.lower()}")
            return
        if time.time() > deadline:
            raise SystemExit(f"{what} is missing: {got:.2%} of the {name.lower()}, expected {least:.2%}")
        time.sleep(5)


WAVE, PAPER, LAND, SPECTRUM = (90, 169, 255), (242, 236, 221), (29, 36, 48), (74, 12, 107)
INK = ((20, 36, 92), (140, 29, 29))     # the flat drum's lines alternate between two inks


def tap_description(name):
    x0, y0, x1, y1 = area(name)
    tap(((x0 + x1) // 2, (y0 + y1) // 2))


def screen_size():
    """Width and height as the screen is shown now."""
    image = Image.open(io.BytesIO(adb("exec-out", "screencap", "-p", binary=True)))
    return image.width, image.height


def swipe(x0, y0, x1, y1):
    adb("shell", "input", "swipe", str(int(x0)), str(int(y0)), str(int(x1)), str(int(y1)), "500")
    time.sleep(2)


def scroll_to(label, up=False):
    """Scrolls a settings page until a text shows, and returns where it is."""
    width, height = screen_size()
    for _ in range(25):
        # keep clear of the bars at the top and bottom
        found = [c for t, c in nodes() if t == label and height * 0.1 < c[1] < height * 0.86]
        if found:
            return found[0]
        low, high = height * 0.72, height * 0.42
        # swipe along the edge, where there is no slider or chip row to take the gesture
        swipe(width * 0.02, high if up else low, width * 0.02, low if up else high)
    raise SystemExit(f"cannot scroll to {label!r}")


def settings_page(name):
    """The General or Drum tab at the top of Settings."""
    open_tab("Settings")
    matches = [c for t, c in nodes() if t == name]
    tap(min(matches, key=lambda c: c[1]))


def absent(*labels):
    seen = {t for t, _ in nodes()}
    for label in labels:
        if label in seen:
            raise SystemExit(f"{label!r} should not be on this screen")


def look(when):
    got = share("Earthquake map", LAND, 12, 0.5)
    notes = [t for t, _ in nodes() if re.search("wave|earthquake|Watching", t)]
    print(f"  {when}: land {got:.2%} in the middle of {area('Earthquake map')}; notes {notes}")
    return got


def steady(name, colour, tolerance, before, what, allowed=0.08, middle=1.0):
    time.sleep(3)
    now = share(name, colour, tolerance, middle)
    print(f"  {what}: {before:.2%} before, {now:.2%} after changing tabs")
    if abs(now - before) > allowed:
        raise SystemExit(f"{what} did not stay as it was left")


PAPER_3D, DARK_INK = (243, 237, 221), (16, 24, 40)


def start():
    adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity")


def main(apk):
    adb("root")
    adb("wait-for-device")
    time.sleep(5)
    for scale in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        adb("shell", "settings", "put", "global", scale, "0")
    # a freshly booted emulator is slow enough for its own launcher to be reported as not responding
    adb("shell", "settings", "put", "global", "hide_error_dialogs", "1")
    # Android's one-off "you are in full screen" notice would hide the app from the screen reader
    adb("shell", "settings", "put", "secure", "immersive_mode_confirmations", "confirmed")
    time.sleep(30)
    adb("shell", "am", "broadcast", "-a", "android.intent.action.CLOSE_SYSTEM_DIALOGS", check=False)
    adb("install", "-r", apk)
    adb("shell", "pm", "grant", PACKAGE, "android.permission.POST_NOTIFICATIONS")
    adb("logcat", "-c")

    print("first start, nothing set up")
    start()
    wait_for("Your Shake is not set up", 90)
    open_tab("Stations")
    wait_for("Set your home location first")
    open_tab("Settings")
    wait_for("My Raspberry Shake")
    adb("shell", "am", "force-stop", PACKAGE)

    print("with a home location")
    prefs = ('<?xml version="1.0" encoding="utf-8"?><map><string name="homeLat">34.0</string>'
             '<string name="homeLon">-117.5</string><string name="radiusKm">200.0</string>'
             '<boolean name="showFaults" value="true" /><boolean name="alertsOn" value="true" /></map>')
    with open("settings.xml", "w") as handle:
        handle.write(prefs)
    folder = f"/data/data/{PACKAGE}/shared_prefs"
    adb("shell", "mkdir", "-p", folder)
    adb("push", "settings.xml", f"{folder}/settings.xml")
    owner = adb("shell", "stat", "-c", "%u", f"/data/data/{PACKAGE}").strip()
    adb("shell", "chown", "-R", f"{owner}:{owner}", folder)
    adb("shell", "restorecon", "-R", folder)
    start()
    open_tab("Quakes")
    wait_for(r"in the last 24 h", 90)
    tap(wait_for("^Home$"))
    need("Earthquake map", "land", LAND, 0.03, 120, 12)

    open_tab("Stations")
    wait_for(r"\d+ stations streaming within", 180)
    candidates = [(t, c) for t, c in nodes() if STATION.match(t)]
    if not candidates:
        raise SystemExit("no station rows")
    # some listed stations are not streaming at the moment: try a few
    for attempt in range(4):
        name, centre = [(t, c) for t, c in nodes() if STATION.match(t)][attempt]
        print(f"station {name}")
        tap(centre)
        try:
            wait_for(f"^Receiving {re.escape(name)}", 90)
            break
        except SystemExit as problem:
            if attempt == 3:
                raise
            print(problem)
            open_tab("Stations")
    need("Waveform", "trace", WAVE, 0.005)
    need("Spectrogram", "signal colours", SPECTRUM, 0.01, 90, 60)
    open_tab("Drum")
    need("Drum chart", "paper", PAPER, 0.4, 60, 12)
    need("Drum chart", "trace", INK, 0.003, 60, 60)

    absent("Flat", "3D", "Trace height", "Filter")
    print("drum settings")
    settings_page("Drum")
    wait_for("^Trace \\(both drums\\)$", 20)
    scroll_to("Grid opacity 100%")
    scroll_to("3D", up=True)
    tap(wait_for("^3D$", 20))
    tap(scroll_to("Front"))
    tap(scroll_to("Fill with earlier data"))
    scroll_to("Restore drum defaults")
    alive()
    open_tab("Live")
    # the settings page is where it was left
    open_tab("Settings")
    wait_for("^Restore drum defaults$", 20)

    print("3D drum")
    open_tab("Drum")
    area("3D drum")
    absent("Front", "Angle", "New sheet", "Fill with earlier data", "3D")
    # the sheet was filled with history, so a good part of the middle is ink and ruling
    need("3D drum", "paper", PAPER_3D, 0.2, 60, 30, 0.4)
    need("3D drum", "trace", DARK_INK, 0.01, 90, 90, 0.4)
    front = share("3D drum", PAPER_3D, 30)
    # turn it with a finger; it must stay turned after looking at something else
    x0, y0, x1, y1 = area("3D drum")
    # sideways only: dragging upward would look from under the base, where no paper shows
    swipe(x0 + (x1 - x0) * 0.75, (y0 + y1) // 2, x0 + (x1 - x0) * 0.25, (y0 + y1) // 2)
    time.sleep(3)
    turned = share("3D drum", PAPER_3D, 30)
    print(f"  paper facing the front {front:.2%}, turned {turned:.2%}")
    if abs(front - turned) < 0.02 or turned < 0.005:
        raise SystemExit("dragging did not turn the drum")
    open_tab("Live")
    open_tab("Drum")
    steady("3D drum", PAPER_3D, 30, turned, "drum view", 0.02)
    alive()

    # put the view back, so that later checks see the paper again
    settings_page("Drum")
    tap(scroll_to("Reset the view", up=True))
    open_tab("Drum")
    need("3D drum", "paper after resetting the view", PAPER_3D, front - 0.04, 30, 30)

    print("rainbow spectrogram")
    settings_page("General")
    tap(scroll_to("Rainbow"))
    open_tab("Live")
    need("Spectrogram", "rainbow colours", ((0, 80, 255), (0, 200, 200), (48, 208, 48), (232, 232, 0)),
         0.05, 90, 90)

    print("map stays as left")
    open_tab("Quakes")
    # switch following on, then off again: after that nothing but you moves the map
    tap(wait_for("^Follow$", 20))
    tap(wait_for("^Follow$", 20))
    tap(wait_for("^World$", 20))
    time.sleep(5)
    # the middle only: notices and the wave legend come and go along the edges
    world = look("world view")
    open_tab("Live")
    open_tab("Quakes")
    steady("Earthquake map", LAND, 12, world, "map view", 0.04, 0.5)
    look("after changing tabs")

    print("watching for waves")
    open_tab("Quakes")
    wait_for(r"Watching \d+ stations, [1-9]\d* sending data", 180)
    seen = [t for t, _ in nodes() if "P wave" in t or "Possible earthquake" in t]
    print(f"  waves on the map at this moment: {seen or 'none'}")
    tap(wait_for("^Home$", 20))
    need("Earthquake map", "land", LAND, 0.03, 90, 12)
    open_tab("Drum")

    print("away and back")
    adb("shell", "input", "keyevent", "KEYCODE_HOME")
    time.sleep(8)
    start()
    area("3D drum")
    need("3D drum", "paper", PAPER_3D, 0.15, 90, 30, 0.6)
    alive()

    print("phone on its side")
    adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
    adb("shell", "settings", "put", "system", "user_rotation", "1")
    time.sleep(5)
    for tab in ("Live", "Drum", "Quakes", "Stations", "Settings", "Live"):
        open_tab(tab)
        time.sleep(3)
        alive()
    open_tab("Drum")
    adb("shell", "settings", "put", "system", "user_rotation", "1")
    time.sleep(5)
    area("3D drum")
    alive()
    adb("shell", "settings", "put", "system", "user_rotation", "0")
    time.sleep(5)
    settings_page("Drum")
    tap(scroll_to("Flat", up=True))
    open_tab("Drum")
    need("Drum chart", "trace", INK, 0.003, 90, 60)
    open_tab("Live")

    print("tablet")
    adb("shell", "wm", "size", "2560x1600")
    adb("shell", "wm", "density", "320")
    time.sleep(8)
    open_tab("Dashboard")
    wait_for(r"in the last 24 h", 90)
    wait_for("^Receiving ", 120)
    tap(wait_for("^Home$"))
    need("Drum chart", "paper", PAPER, 0.4, 90, 12)
    need("Drum chart", "trace", INK, 0.003, 90, 60)
    need("Earthquake map", "land", LAND, 0.03, 90, 12)
    need("Waveform", "trace", WAVE, 0.005, 90)
    print("side bar")
    left = area("Drum chart")[0]
    tap_description("Hide side bar")
    area("Show side bar")
    absent("Dashboard", "Settings")
    wider = area("Drum chart")[0]
    print(f"  drum chart starts at {left}, then {wider}")
    if wider >= left:
        raise SystemExit("hiding the side bar did not give the screen more room")
    tap_description("Show side bar")
    open_tab("Settings")
    settings_page("Drum")
    tap(wait_for("^3D$", 20))
    open_tab("Dashboard")
    need("3D drum", "paper", PAPER_3D, 0.15, 90, 30, 0.6)
    print("dividers")
    before = area("Earthquake map")
    x0, y0, x1, y1 = area("Divider side")
    swipe((x0 + x1) // 2, (y0 + y1) // 2, (x0 + x1) // 2 - 400, (y0 + y1) // 2)
    wider = area("Earthquake map")
    x0, y0, x1, y1 = area("Divider map")
    swipe((x0 + x1) // 2, (y0 + y1) // 2, (x0 + x1) // 2, (y0 + y1) // 2 + 250)
    taller = area("Earthquake map")
    print(f"  map {before}, then {wider}, then {taller}")
    if wider[2] - wider[0] < before[2] - before[0] + 200 or taller[3] - taller[1] < wider[3] - wider[1] + 100:
        raise SystemExit("dragging the dividers did not make the map bigger")
    open_tab("Drum")
    open_tab("Dashboard")
    if max(abs(a - b) for a, b in zip(area("Earthquake map"), taller)) > 60:
        raise SystemExit("the dividers did not stay where they were dragged")
    need("Earthquake map", "land", LAND, 0.03, 90, 12)
    alive()

    print("map tab and drum tab")
    open_tab("Map")
    whole = area("Earthquake map")
    print(f"  map tab {whole}")
    if (whole[2] - whole[0]) * (whole[3] - whole[1]) <= (taller[2] - taller[0]) * (taller[3] - taller[1]):
        raise SystemExit("the map tab is no bigger than the dashboard's map")
    need("Earthquake map", "land", LAND, 0.03, 90, 12)
    open_tab("Drum")
    drum = area("3D drum")
    need("3D drum", "paper", PAPER_3D, 0.15, 90, 30, 0.6)

    print("full screen")
    tap_description("Full screen")
    time.sleep(3)
    alive()
    # that notice again, in case the setting above did not take
    for text, centre in nodes():
        if text.lower() == "got it":
            tap(centre)
    big = area("3D drum")
    absent("Dashboard", "Settings")
    print(f"  drum {drum}, then {big}")
    if (big[2] - big[0]) * (big[3] - big[1]) <= (drum[2] - drum[0]) * (drum[3] - drum[1]):
        raise SystemExit("full screen did not give the drum more room")
    need("3D drum", "paper", PAPER_3D, 0.15, 90, 30, 0.6)
    tap_description("Exit full screen")
    wait_for("^Dashboard$", 20)
    open_tab("Map")
    tap_description("Full screen")
    absent("Dashboard", "Settings")
    need("Earthquake map", "land", LAND, 0.03, 90, 12)
    adb("shell", "input", "keyevent", "KEYCODE_BACK")
    time.sleep(2)
    wait_for("^Dashboard$", 20)
    print("watched stations")
    open_tab("Watch")
    tap(wait_for("^Add station$", 20))
    wait_for("nearest first", 180)
    for _ in range(3):
        wait_for(STATION.pattern, 30)
        tap([c for t, c in nodes() if STATION.match(t)][0])
    wait_for(r"^Add stations \(3 of 10\)$", 20)
    tap(wait_for("^Done$", 20))
    wait_for("^3 of 10 ", 20)
    need("Watched waveform", "trace", WAVE, 0.005, 150)
    tap(wait_for("^All spectrograms$", 20))
    need("Watched spectrogram", "signal colours", ((0, 80, 255), (0, 200, 200), (48, 208, 48), (232, 232, 0)),
         0.05, 150, 90)
    open_tab("Dashboard")
    open_tab("Watch")
    wait_for("^3 of 10 ", 20)
    tap(wait_for("^Remove$", 20))
    wait_for("^2 of 10 ", 20)
    alive()
    open_tab("Dashboard")
    alive()

    print("tablet upright")
    adb("shell", "wm", "size", "1600x2560")
    time.sleep(8)
    wait_for(r"in the last 24 h", 90)
    for tab in ("Stations", "Settings", "Dashboard"):
        open_tab(tab)
    time.sleep(10)
    alive()
    print("all checks passed")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except SystemExit:
        print(adb("logcat", "-d", "-t", "200", "*:W", check=False)[-12000:])
        raise
