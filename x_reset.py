#!/usr/bin/env python3
"""
x-reset: Free, API-free CLI tool to reset an X (Twitter) account.
Bulk-deletes posts, replies, reposts, likes, bookmarks, following, and followers
by automating your own logged-in Chromium session via Playwright.

Usage:
  pip install -r requirements.txt && playwright install chromium
  python x_reset.py --user your_handle --all
  python x_reset.py --user your_handle --posts --likes
"""
import argparse
import random
import re
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

R = lambda p: re.compile(p, re.I)

DELETE_RE = R(r"^(delete|supprimer)\b")
MORE_RE = R(r"^(more|plus|autres|more options)$")
UNREPOST_RE = R(r"(undo repost|undo retweet|annuler le repost|annuler le retweet|reposted|repost[eé])")
UNREPOST_MENU_RE = R(r"^(undo repost|undo retweet|annuler le repost|annuler le retweet)")
REMOVE_FOLLOWER_RE = R(r"(remove this follower|supprimer cet abonn|retirer cet abonn)")
UNFOLLOW_BTN_RE = R(r"^(following|abonn[eé]|abonnement|suivi)\b")
UNFOLLOW_CONFIRM_RE = R(r"^(unfollow|se d[eé]sabonner|ne plus suivre)")
UNLIKE_RE = R(r"(unlike|liked|aim[eé]|j.aime d[eé]j[aà]|ne plus aimer)")
RATE_LIMIT_RE = R(r"(rate limit|try again later|limite atteinte|r[eé]essayez plus tard|something went wrong)")


def pause(a=0.8, b=1.6):
    time.sleep(random.uniform(a, b))


def esc(page):
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    pause(0.3, 0.6)


class Runner:
    def __init__(self, page, user, max_fail=8):
        self.p = page
        self.user = user
        self.max_fail = max_fail

    def goto(self, path):
        self.p.goto(f"https://x.com/{path}", wait_until="domcontentloaded")
        pause(2.5, 3.5)

    def scroll(self):
        self.p.mouse.wheel(0, 2200)
        pause(1.2, 2.0)

    def check_rate_limit(self):
        toast = self.p.locator('[role="alert"], [data-testid="toast"]')
        if toast.count():
            txt = toast.first.inner_text()
            if RATE_LIMIT_RE.search(txt):
                print(f"  ! Rate limit detected ({txt.strip()[:80]}). Cooling down for 60s...")
                time.sleep(60)
                return True
        return False

    def click_confirm(self, fallback_re):
        btn = self.p.locator('[data-testid="confirmationSheetConfirm"]')
        if btn.count():
            btn.first.click(timeout=3000)
            return True
        btn = self.p.get_by_role("button", name=fallback_re)
        if btn.count():
            btn.last.click(timeout=3000)
            return True
        return False

    def article_key(self, a):
        link = a.locator('a[href*="/status/"]')
        if link.count():
            href = link.first.get_attribute("href")
            if href:
                return href.split("?")[0]
        return a.inner_text()[:120]

    def find_menu_btn(self, container):
        for sel in (
            '[data-testid="caret"]',
            'button[aria-haspopup="menu"]',
            '[role="button"][aria-haspopup="menu"]',
        ):
            loc = container.locator(sel)
            if loc.count():
                return loc.first
        loc = container.get_by_role("button", name=MORE_RE)
        if loc.count():
            return loc.first
        return None

    def loop(self, name, step):
        done = fails = idle = 0
        try:
            while idle < 6 and fails < self.max_fail:
                try:
                    ok = step()
                except PWTimeout:
                    ok = False
                    fails += 1
                    esc(self.p)
                except Exception as e:
                    print(f"  ! {e.__class__.__name__}: {str(e)[:120]}")
                    fails += 1
                    esc(self.p)
                    ok = False

                if self.check_rate_limit():
                    fails = 0
                    continue

                if ok:
                    done += 1
                    idle = fails = 0
                    if done % 25 == 0:
                        print(f"  [{name}] {done} removed...")
                        pause(4.0, 8.0)
                else:
                    idle += 1
                    self.scroll()
        except KeyboardInterrupt:
            print(f"\n[{name}] interrupted by user after {done} items.")
            raise
        print(f"[{name}] done: {done} items removed")
        return done

    def delete_posts(self, tab=""):
        self.goto(f"{self.user}{tab}")
        skipped = set()

        def step():
            arts = self.p.locator("article")
            n = arts.count()
            for i in range(n):
                a = arts.nth(i)
                key = self.article_key(a)
                if key in skipped:
                    continue
                a.scroll_into_view_if_needed(timeout=3000)

                unrt = a.locator('[data-testid="unretweet"]')
                if not unrt.count():
                    unrt = a.get_by_role("button", name=UNREPOST_RE)
                if unrt.count():
                    unrt.first.click(timeout=3000)
                    pause(0.4, 0.8)
                    conf = self.p.locator('[data-testid="unretweetConfirm"]')
                    if not conf.count():
                        conf = self.p.get_by_role("menuitem", name=UNREPOST_MENU_RE)
                    if conf.count():
                        conf.first.click(timeout=3000)
                        pause(0.9, 1.5)
                        return True
                    esc(self.p)

                menu = self.find_menu_btn(a)
                if not menu:
                    skipped.add(key)
                    continue
                menu.click(timeout=3000)
                pause(0.4, 0.8)
                item = self.p.get_by_role("menuitem", name=DELETE_RE)
                if not item.count():
                    esc(self.p)
                    skipped.add(key)
                    continue
                item.first.click(timeout=3000)
                pause(0.4, 0.8)
                if self.click_confirm(DELETE_RE):
                    pause(1.0, 1.8)
                    return True
                esc(self.p)
                skipped.add(key)
            return False

        return self.loop("posts" + (tab or ""), step)

    def unlike_all(self):
        self.goto(f"{self.user}/likes")

        def step():
            btn = self.p.locator('main [data-testid="unlike"]')
            if not btn.count():
                btn = self.p.locator("main article").get_by_role("button", name=UNLIKE_RE)
            if not btn.count():
                return False
            btn.first.scroll_into_view_if_needed(timeout=3000)
            btn.first.click(timeout=3000)
            pause(0.7, 1.4)
            return True

        return self.loop("likes", step)

    def clear_bookmarks(self):
        self.goto("i/bookmarks")
        try:
            menu = self.find_menu_btn(self.p.locator("main"))
            if not menu:
                print("[bookmarks] menu not found (already empty?)")
                return
            menu.click(timeout=4000)
            pause(0.5, 1.0)
            self.p.get_by_role(
                "menuitem",
                name=R(r"(clear all bookmarks|supprimer tous les signets|effacer)"),
            ).first.click(timeout=4000)
            pause(0.5, 1.0)
            self.click_confirm(R(r"^(clear|supprimer|effacer)"))
            print("[bookmarks] cleared")
        except PWTimeout:
            print("[bookmarks] nothing to clear or menu not found")

    def unfollow_all(self):
        self.goto(f"{self.user}/following")

        def step():
            btn = self.p.locator("main").get_by_role("button", name=UNFOLLOW_BTN_RE)
            if not btn.count():
                return False
            btn.first.scroll_into_view_if_needed(timeout=3000)
            btn.first.click(timeout=3000)
            pause(0.4, 0.8)
            if self.click_confirm(UNFOLLOW_CONFIRM_RE):
                pause(0.8, 1.5)
                return True
            esc(self.p)
            return False

        return self.loop("following", step)

    def remove_followers(self):
        self.goto(f"{self.user}/followers")

        def step():
            menus = self.p.locator('main button[aria-haspopup="menu"], main [role="button"][aria-haspopup="menu"]')
            for i in range(menus.count()):
                menus.nth(i).scroll_into_view_if_needed(timeout=3000)
                menus.nth(i).click(timeout=3000)
                pause(0.4, 0.8)
                item = self.p.get_by_role("menuitem", name=REMOVE_FOLLOWER_RE)
                if item.count():
                    item.first.click(timeout=3000)
                    pause(0.4, 0.8)
                    if self.click_confirm(R(r"^(remove|supprimer|retirer)")):
                        pause(1.0, 1.8)
                        return True
                esc(self.p)
            return False

        return self.loop("followers", step)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="Free, API-free CLI tool to completely reset an X (Twitter) account."
    )
    ap.add_argument("--user", required=True, help="Your X handle (with or without @)")
    ap.add_argument("--all", action="store_true", help="Run all cleanup actions")
    for f in ("posts", "replies", "likes", "bookmarks", "following", "followers"):
        ap.add_argument(f"--{f}", action="store_true", help=f"Clear {f}")
    ap.add_argument(
        "--profile-dir",
        default=str(Path.home() / ".x-reset-profile"),
        help="Persistent Chromium profile directory",
    )
    ap.add_argument("--headless", action="store_true", help="Run headless (not recommended)")
    a = ap.parse_args(argv)
    a.user = a.user.strip().lstrip("@")
    return a


def main():
    a = parse_args()
    if not any([a.all, a.posts, a.replies, a.likes, a.bookmarks, a.following, a.followers]):
        sys.exit(
            "Select at least one action: --all, --posts, --replies, --likes, --bookmarks, --following, or --followers."
        )

    print(f"WARNING: Irreversible actions on @{a.user}. Download your X data archive first.")
    if input(f"Type '{a.user}' to confirm: ").strip().lstrip("@") != a.user:
        sys.exit("Aborted.")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            a.profile_dir,
            headless=a.headless,
            viewport={"width": 1280, "height": 900},
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(5000)
        page.goto("https://x.com/login")
        input("Log in to X in the browser window, then press Enter here... ")

        r = Runner(page, a.user)
        try:
            if a.all or a.posts:
                r.delete_posts("")
            if a.all or a.replies:
                r.delete_posts("/with_replies")
            if a.all or a.likes:
                r.unlike_all()
            if a.all or a.bookmarks:
                r.clear_bookmarks()
            if a.all or a.following:
                r.unfollow_all()
            if a.all or a.followers:
                r.remove_followers()
            print("All done. Check your profile.")
        except KeyboardInterrupt:
            print("Stopped cleanly.")
        finally:
            ctx.close()


if __name__ == "__main__":
    main()
