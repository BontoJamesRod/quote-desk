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


def check(name, width, height, reader="rules"):
    done, tmp, port = [], tempfile.mkdtemp(), free_port()
    env = {**os.environ, "QUOTEDESK_DB": f"{tmp}/t.db", "QUOTEDESK_CANDIDATES": f"{tmp}/c.jsonl", "QUOTEDESK_MODE": "replay", "QUOTEDESK_READER": reader, "PYTHONUTF8": "1"}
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

            pg.goto(url, timeout=30000)  # the first load can be slow on a busy computer
            pg.wait_for_selector(".list li")
            if reader != "rules":  # the inbox as a visitor first sees it, with Claude's saved readings
                pg.wait_for_selector("#replybox")
                ok("says how Claude read it", "Claude Code agent, not by the paid API" in pg.locator(".reader").inner_text())
                ok("Claude's range is in the reply", "3 or 4" in pg.locator("#replybox").input_value()); shot("1_inbox")
                pg.goto(url + "#desk/5"); until("document.querySelectorAll('.ship').length === 3")
                ok("three shipments, each priced", pg.locator(".price tfoot").count() == 3); shot("2_three")
                pg.goto(url + "#desk/3"); until("document.querySelector('.top h2')?.textContent.includes('Rate request')")
                ok("trick email flagged", "instructions to the AI" in pg.locator(".warn").first.inner_text()); shot("3_trick")
                # a pasted email is read by the rules first, then by the user's own Claude app through the connector
                pg.goto(url + "#new"); pg.wait_for_selector(".newmail")
                pg.get_by_label("From").fill("Ana"); pg.get_by_label("Subject").fill("Quote")
                pg.get_by_label("Email text").fill("4 pallets from Manila to Cebu, 350 kg each, by sea, fragile, ready Nov 16.")
                pg.get_by_role("button", name="Read this email").click(); until("location.hash === '#desk/13'")
                pg.get_by_role("button", name="Check for a Claude reading").click()
                until("document.querySelector('#toast').textContent.includes('No Claude reading yet')")
                ok("says it was read without AI", "no-AI rules" in pg.locator(".reader").first.inner_text()); shot("6_before")
                subprocess.run([sys.executable, "-c", "from quotedesk import store; from tests.test_core import api_answer; store.save_reading(13, 1, api_answer())"],
                               cwd=ROOT, env=env, check=True)
                pg.get_by_role("button", name="Check for a Claude reading").click()
                until("document.querySelector('.reader')?.textContent.includes('your own Claude app')")
                until("document.querySelector('#toast').textContent.includes('reading is in')")
                ok("Claude's reading appears", pg.locator(".again").count() == 0)
                ok("a person still has to approve", pg.get_by_role("button", name="Approve reply").count() == 1); fits("own Claude"); shot("7_after")
                pg.goto(url + "#results"); pg.wait_for_selector(".page details")
                ok("results say it was not the API", "not made with the paid API" in pg.locator(".warn").first.inner_text())
                ok("cost and speed not claimed", pg.get_by_text("Not measured").count() >= 4); shot("4_results")
                for b_name in ("20 hidden emails", "24 harder emails"):
                    pg.get_by_role("button", name=b_name).click(); fits(b_name); shot("5_" + b_name[:2])
                ok("no browser errors", errors == [])
                b.close()
                return f"{name}: {len(done)} checks passed"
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
            # unused words have to be read before approving
            pg.goto(url + "#desk/8"); until("document.querySelector('.top h2')?.textContent.includes('8 cartons')")
            ok("price marked as uncertain", "may be wrong" in pg.locator(".price").inner_text())
            ok("unused words shown", pg.locator("#mailtext mark.loose").count() >= 1 and pg.locator(".unused li").count() >= 1)
            fits("unused words"); shot("8_unused")
            press = (lambda: pg.keyboard.press("a")) if not phone else (lambda: pg.get_by_role("button", name="Approve reply").click())
            press(); pg.wait_for_selector("#replyerror:not(:empty)")
            ok("approval waits for the tick", pg.evaluate("document.activeElement.id") == "checked")
            pg.keyboard.press("Space"); press()
            until("location.hash !== '#desk/8'")
            ok("approved after the tick", True)
            pg.goto(url + "#desk/8"); pg.get_by_role("button", name="Undo approval").click()
            pg.wait_for_selector("#replybox")
            ok("approval undone", pg.locator("#checked").count() == 1)
            # edits survive leaving the email, and a rewritten reply can be put back
            pg.locator("#replybox").fill("My own words")
            pg.evaluate("location.hash = 'usage'"); pg.wait_for_selector(".page table")
            ok("pilot use counts the undo", "1" in pg.get_by_role("row", name="Decisions undone").inner_text()); fits("pilot use"); shot("9_usage")
            pg.go_back(); pg.wait_for_selector("#replybox")
            ok("unsaved reply kept", pg.locator("#replybox").input_value() == "My own words")
            pg.get_by_role("button", name="Correct destination").click()
            pg.locator("#editor input").first.fill("Davao"); pg.get_by_role("button", name="Save correction").click()
            pg.get_by_role("button", name="Bring back my version").click()
            ok("own version brought back", pg.locator("#replybox").input_value() == "My own words")
            # add an email that tries to run code
            pg.goto(url + "#new"); pg.wait_for_selector(".newmail")
            pg.get_by_label("From").fill("Ben"); pg.get_by_label("Subject").fill("Quote \U0001F4E6")
            pg.get_by_label("Email text").fill("3 pallets from Manila to Cebu <img src=x onerror=alert(1)>, or maybe 5")
            fits("add email"); shot("10_new")
            pg.get_by_role("button", name="Read this email").click()
            until("location.hash === '#desk/13'"); pg.wait_for_selector("#mailtext")
            ok("pasted email shown as plain text", "<img src=x" in pg.locator("#mailtext").inner_text() and pg.locator("#mailtext img").count() == 0)
            ok("unused words marked in the right place", "maybe 5" in pg.locator("#mailtext mark.loose").all_inner_texts())
            pg.goto(url + "#results"); pg.wait_for_selector(".page details")
            ok("results say it was not the API", "not made with the paid API" in pg.locator(".warn").first.inner_text())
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
        for f in [ex.submit(check, "desktop", 1366, 850), ex.submit(check, "phone", 390, 844),
                  ex.submit(check, "claude", 1366, 850, "claude")]:
            print(f.result())
    print("Screenshots:", SHOTS)
