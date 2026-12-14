#!/usr/bin/env python3
"""
x-reset : remet un compte X (Twitter) a zero, gratuitement, sans API.
Supprime posts, reponses, reposts, likes, signets, abonnements et abonnes.
Pilote un vrai navigateur (Playwright) dans TA session. Tu te connectes toi-meme.

Usage :
  pip install -r requirements.txt && playwright install chromium
  python x_reset.py --user ton_pseudo --all
  python x_reset.py --user ton_pseudo --posts --likes

Mode recommande (evite le blocage de connexion) :
  1) Start-Process msedge -ArgumentList "--remote-debugging-port=9222","--user-data-dir=C:/x-reset-edge"
  2) connecte-toi a X dans cette fenetre Edge (ou Chrome)
  3) python x_reset.py --user ton_pseudo --all --cdp http://localhost:9222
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
                print(f"  ! Limite detectee ({txt.strip()[:80]}). Pause de 60s...")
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
                        print(f"  [{name}] {done} supprimes...")
                        pause(4.0, 8.0)
                else:
                    idle += 1
                    self.scroll()
        except KeyboardInterrupt:
            print(f"\n[{name}] interrompu par l'utilisateur apres {done} elements.")
            raise
        print(f"[{name}] termine : {done} elements")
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
                print("[signets] aucun menu trouve (peut-etre deja vide)")
                return
            menu.click(timeout=4000)
            pause(0.5, 1.0)
            self.p.get_by_role(
                "menuitem",
                name=R(r"(clear all bookmarks|supprimer tous les signets|effacer)"),
            ).first.click(timeout=4000)
            pause(0.5, 1.0)
            self.click_confirm(R(r"^(clear|supprimer|effacer)"))
            print("[signets] vides")
        except PWTimeout:
            print("[signets] rien a vider ou menu introuvable")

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

        return self.loop("abonnements", step)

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

        return self.loop("abonnes", step)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Remet un compte X a zero (gratuit, sans API).")
    ap.add_argument("--user", required=True, help="pseudo X (avec ou sans @)")
    ap.add_argument("--all", action="store_true", help="tout nettoyer")
    for f in ("posts", "replies", "likes", "bookmarks", "following", "followers"):
        ap.add_argument(f"--{f}", action="store_true")
    ap.add_argument("--profile-dir", default=str(Path.home() / ".x-reset-profile"))
    ap.add_argument("--headless", action="store_true", help="deconseille (X peut bloquer)")
    ap.add_argument("--cdp", default=None, help="URL d'un Chrome/Edge deja ouvert et connecte, ex: http://localhost:9222")
    a = ap.parse_args(argv)
    a.user = a.user.strip().lstrip("@")
    return a


def main():
    a = parse_args()
    if not any([a.all, a.posts, a.replies, a.likes, a.bookmarks, a.following, a.followers]):
        sys.exit("Choisis au moins une action (--all, --posts, --replies, --likes, --bookmarks, --following, --followers).")

    print(f"ATTENTION : actions irreversibles sur @{a.user}. Telecharge ton archive avant.")
    if input(f"Tape le pseudo '{a.user}' pour confirmer : ").strip().lstrip("@") != a.user:
        sys.exit("Annule.")

    with sync_playwright() as pw:
        if a.cdp:
            browser = pw.chromium.connect_over_cdp(a.cdp)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            page.set_default_timeout(5000)
            page.goto("https://x.com/home")
            input("Verifie que tu es bien connecte a X dans cette fenetre, puis appuie sur Entree ici... ")
        else:
            ctx = pw.chromium.launch_persistent_context(
                a.profile_dir,
                headless=a.headless,
                viewport={"width": 1280, "height": 900},
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(5000)
            page.goto("https://x.com/login")
            input("Connecte-toi dans la fenetre, puis appuie sur Entree ici... ")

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
            print("Fini. Verifie ton profil.")
        except KeyboardInterrupt:
            print("Arret propre.")
        finally:
            if not a.cdp:
                ctx.close()


if __name__ == "__main__":
    main()
