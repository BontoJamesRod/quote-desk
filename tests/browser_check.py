"""Real browser test in the installed Microsoft Edge. Run: python tests/browser_check.py [screenshot folder]
Each width gets its own server and database, and both run at the same time."""
import concurrent.futures, os, pathlib, socket, subprocess, sys, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check(name, width, height):
    done, tmp, port = [], tempfile.mkdtemp(), free_port()
    env = {**os.environ, "QUOTEDESK_DB": f"{tmp}/t.db", "QUOTEDESK_CANDIDATES": f"{tmp}/c.jsonl", "QUOTEDESK_MODE": "replay", "PYTHONUTF8": "1"}
    srv = subprocess.Popen([sys.executable, "-m", "quotedesk.app", "--port", str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "api/emails", timeout=1); break
            except OSError:
                time.sleep(0.2)
        with sync_playwright() as p:
            b = p.chromium.launch(channel="msedge")
            pg = b.new_page(viewport={"width": width, "height": height}, has_touch=width < 760, is_mobile=width < 760)
            pg.set_default_timeout(8000)
            errors = []
            pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append(str(e)))
            phone = width < 760

            def ok(what, cond):
                assert cond, f"{name}: {what}"
                done.append(what)

            def fits(what):
                ok(f"no sideways scroll, {what}", pg.evaluate("document.documentElement.scrollWidth <= innerWidth"))

            def until(js):
                # wait_for_function needs eval, which the app's security policy rightly blocks
                for _ in range(80):
                    if pg.evaluate(js):
                        return
                    pg.wait_for_timeout(100)
                raise AssertionError(f"{name}: timed out waiting for {js}")

            def shot(n):
                pg.screenshot(path=str(SHOTS / f"{name}_{n}.png"), full_page=phone)

            pg.goto(url)
            pg.wait_for_selector(".list li")
            ok("12 emails listed", pg.locator(".list li").count() == 12)
            fits("list"); shot("1_list")
            if phone:
                pg.locator(".list button").first.click()
            pg.wait_for_selector("#replybox")
            ok("source words highlighted", pg.locator("#mailtext mark").count() >= 3)
            fits("email")
            shot("2_review")
            # correct the quantity from words selected in the email
            pg.get_by_role("button", name="Correct quantity").click()
            nums = pg.locator("#editor input[type=number]")
            nums.nth(0).fill("3"); nums.nth(1).fill("4")
            pg.locator("#editor .quote").fill("not in the email")
            pg.get_by_role("button", name="Save correction").click()
            pg.wait_for_selector("#editor .error:not(:empty)")
            ok("made-up source words refused", "not in the email" in pg.locator("#editor .error").inner_text())
            pg.evaluate("""() => { const w = document.createTreeWalker(document.querySelector('#mailtext'), 4); let n;
              while (n = w.nextNode()) { const i = n.data.indexOf('maybe 4'); if (i >= 0) { getSelection().setBaseAndExtent(n, i, n, i + 7); break; } } }""")
            until("document.querySelector('#editor .quote').value === 'maybe 4'")
            ok("selecting words in the email fills the source box", True)
            shot("3_correct")
            pg.get_by_role("button", name="Save correction").click()
            pg.wait_for_selector("#editor", state="detached")
            ok("reply asks about the range", "3 or 4" in pg.locator("#replybox").input_value())
            # a made-up price is refused
            pg.locator("#replybox").fill(pg.locator("#replybox").input_value() + "\nSpecial price PHP 1")
            pg.get_by_role("button", name="Approve reply").click()
            pg.wait_for_selector("#replyerror:not(:empty)")
            ok("price not from the rate table refused", "rate table" in pg.locator("#replyerror").inner_text())
            pg.goto(url + "#desk/2")
            until("document.querySelector('.top h2')?.textContent.includes('Manila to Cebu')")
            ok("price shown", "13,860.00" in pg.locator(".price").inner_text())
            shot("4_priced")
            if not phone:
                pg.keyboard.press("j"); pg.keyboard.press("j")
                ok("J moves the selection", "Quantity" in pg.locator(".field.on dt").inner_text())
                pg.keyboard.press("e")
                ok("E opens the editor", pg.locator("#editor").count() == 1)
                pg.keyboard.press("Escape")
                ok("Escape closes it", pg.locator("#editor").count() == 0)
                pg.keyboard.press("r")
                pg.keyboard.type("a")
                ok("typing A in the reply does not approve", pg.locator("#replybox").count() == 1 and "a" in pg.locator("#replybox").input_value())
                pg.keyboard.press("Backspace"); pg.keyboard.press("Escape")
                pg.keyboard.press("a")
            else:
                pg.get_by_role("button", name="Approve reply").click()
            until("location.hash === '#desk/3'")
            ok("approve moves to the next email", True)
            # a slow email must not overwrite the page the user moved to
            asked = []
            pg.route("**/api/emails/4", lambda route: asked.append(route))  # held until released below
            pg.evaluate("location.hash = 'desk/4'")
            for _ in range(50):
                if asked: break
                pg.wait_for_timeout(50)
            pg.evaluate("location.hash = 'sent'")
            pg.wait_for_selector("details")
            asked[0].continue_(); pg.wait_for_timeout(1500)
            ok("slow email does not replace a newer page", pg.locator("#replybox").count() == 0 and pg.locator("details").count() == 1)
            pg.unroute("**/api/emails/4")
            ok("one approved reply", pg.locator("details").count() == 1); fits("approved")
            pg.goto(url + "#desk/5"); until("document.querySelector('.top h2')?.textContent.includes('Solar')")
            fits("several shipments"); shot("5_multi")
            pg.goto(url + "#results"); pg.wait_for_selector(".page details")
            ok("Claude versions marked not run", "Not run" in pg.locator(".warn").inner_text())
            fits("results"); shot("6_results")
            pg.get_by_role("button", name="20 hidden emails").click(); fits("hidden results")
            pg.get_by_role("button", name="42 practice emails").click()
            pg.locator(".page details summary").first.click(); fits("open failure"); shot("7_failure")
            ok("no browser errors", [e for e in errors if "400" not in e] == [])
            b.close()
        return f"{name}: {len(done)} checks passed"
    finally:
        srv.terminate(); srv.wait(10)


if __name__ == "__main__":
    SHOTS.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor() as ex:
        for f in [ex.submit(check, "desktop", 1366, 850), ex.submit(check, "phone", 390, 844)]:
            print(f.result())
    print("Screenshots:", SHOTS)
