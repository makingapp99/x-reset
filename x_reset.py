#!/usr/bin/env python3
"""
x-reset : remet un compte X (Twitter) a zero, gratuitement, sans API.
Supprime posts, reponses, reposts, likes, signets, abonnements et abonnes.
Agit dans TA session de navigateur. Tu te connectes toi-meme.

Mode recommande (evite le blocage de connexion) :
  1) Start-Process msedge -ArgumentList "--remote-debugging-port=9222","--user-data-dir=C:/x-reset-edge"
  2) connecte-toi a X dans cette fenetre Edge (ou Chrome)
  3) python x_reset.py --user ton_pseudo --all --cdp http://localhost:9222

Conseils :
  --dry-run   compte ce qui serait traite sans rien modifier
  --limit 3   ne traite que 3 elements par etape (pour tester)
  Plafonds quotidiens (--max-unfollow, --max-followers, --max-likes, --max-posts)
  sauvegardes dans un fichier d'etat : relance le script le lendemain pour continuer.
"""
import argparse
import datetime
import json
import random
import re
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

R = lambda p: re.compile(p, re.I)

DELETE_RE = R(r"^(delete|supprimer)\b")
UNREPOST_RE = R(r"(undo repost|undo retweet|annuler le repost|annuler le retweet|you reposted|vous avez repost)")
UNREPOST_MENU_RE = R(r"^(undo repost|undo retweet|annuler le repost|annuler le retweet)")
REMOVE_FOLLOWER_RE = R(r"(remove this follower|supprimer cet abonn|retirer cet abonn)")
UNFOLLOW_BTN_RE = R(r"^(following|abonn[eé]|suivi)\b")
UNFOLLOW_CONFIRM_RE = R(r"^(unfollow|se d[eé]sabonner|ne plus suivre)")
UNLIKE_RE = R(r"^(liked|unlike|aim[eé]|j.aime d[eé]j[aà]|ne plus aimer)")
MORE_RE = R(r"^(more|plus|autres|more options)$")
SOFT_LIMIT_RE = R(r"(rate limit|try again later|limite atteinte|r[eé]essayez plus tard|too many requests|trop de requ)")
HARD_LIMIT_RE = R(
    r"(temporarily limited|account (is )?(temporarily )?(locked|restricted|suspended)"
    r"|has been locked|verify you are human|unusual activity|automated behavior"
    r"|compte (est )?(temporairement )?(verrouill|limit|suspendu)|activit[eé] inhabituelle)"
)

ERROR_RE = R(r"(something went wrong|une erreur s.est produite|quelque chose s.est mal pass)")
RETRY_BTN_RE = R(r"^(retry|r[eé]essayer)")

SPEED = 1.0
LOGFILE = Path("x-reset.log")


class Restricted(Exception):
    pass


def log(msg):
    line = f"{datetime.datetime.now():%H:%M:%S} {msg}"
    print(line, flush=True)
    try:
        with LOGFILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def pause(a=0.8, b=1.6):
    time.sleep(random.uniform(a, b) * SPEED)


def slow_down():
    global SPEED
    SPEED = min(SPEED * 1.4, 4.0)


def speed_up():
    global SPEED
    SPEED = max(1.0, SPEED * 0.92)


class State:
    """Compteurs par jour pour respecter les plafonds quotidiens."""

    def __init__(self, path):
        self.path = Path(path)
        self.data = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.data = {}
        today = datetime.date.today().isoformat()
        if self.data.get("date") != today:
            self.data = {"date": today, "counts": {}}

    def count(self, key):
        return self.data["counts"].get(key, 0)

    def add(self, key):
        self.data["counts"][key] = self.count(key) + 1
        self.save()

    def save(self):
        try:
            self.path.write_text(json.dumps(self.data), encoding="utf-8")
        except OSError:
            pass


class Runner:
    def __init__(self, page, user, state, caps, dry=False, limit=0, max_fail=10, error_wait=30):
        self.p = page
        self.user = user
        self.state = state
        self.caps = caps
        self.dry = dry
        self.limit = limit
        self.max_fail = max_fail
        self.soft_hits = 0
        self.err_hits = 0
        self.error_wait = error_wait
        self.skipped = set()

    # ---------- utilitaires ----------
    def goto(self, path):
        self.p.goto(f"https://x.com/{path}", wait_until="domcontentloaded")
        pause(2.5, 3.5)
        self.guard()
        try:
            self.p.locator("main").first.wait_for(state="visible", timeout=10000)
        except PWTimeout:
            log("! la page ne s'est pas chargee correctement")

    def scroll(self):
        self.p.mouse.wheel(0, 2200)
        pause(1.2, 2.0)

    def esc(self):
        try:
            self.p.keyboard.press("Escape")
        except Exception:
            pass
        pause(0.3, 0.6)

    def guard(self):
        """Arrete tout si X affiche un blocage ou si on est deconnecte."""
        url = self.p.url
        if "account/access" in url or "/i/flow/login" in url or url.rstrip("/").endswith("/login"):
            raise Restricted(f"Session bloquee ou deconnectee ({url})")
        alerts = self.p.locator('[role="alert"], [role="alertdialog"], [data-testid="toast"]')
        if not self.p.locator("main article").count():
            try:
                if ERROR_RE.search(self.p.locator("main").first.inner_text(timeout=1500)):
                    self.handle_error()
                    return
            except Exception:
                pass
        for i in range(min(alerts.count(), 5)):
            try:
                txt = alerts.nth(i).inner_text(timeout=1000)
            except Exception:
                continue
            if HARD_LIMIT_RE.search(txt):
                raise Restricted(txt.strip()[:160])
            if ERROR_RE.search(txt):
                self.handle_error()
                return
            if SOFT_LIMIT_RE.search(txt):
                self.soft_hits += 1
                wait = min(60 * (2 ** (self.soft_hits - 1)), 480)
                if self.soft_hits > 4:
                    raise Restricted("Limite repetee : " + txt.strip()[:120])
                log(f"! limite detectee, pause de {wait}s")
                slow_down()
                time.sleep(wait)
                return

    def handle_error(self):
        """Message 'Une erreur s'est produite' : attend, puis recharge et re-essaie."""
        self.err_hits += 1
        if self.err_hits > 6:
            raise Restricted("Erreurs X repetees (Something went wrong)")
        wait = min(self.error_wait * (2 ** (self.err_hits - 1)), 600)
        log(f"! erreur X detectee, nouvel essai dans {wait}s (tentative {self.err_hits}/6)")
        slow_down()
        time.sleep(wait)
        try:
            retry = self.p.locator("main").get_by_role("button", name=RETRY_BTN_RE)
            if retry.count():
                retry.first.click(timeout=3000)
                time.sleep(3)
            else:
                self.p.reload(wait_until="domcontentloaded")
                time.sleep(4)
        except Exception:
            pass
        self.skipped.clear()

    def open_menu(self, btn):
        btn.click(timeout=3000)
        menu = self.p.locator('[role="menu"]').last
        menu.wait_for(state="visible", timeout=3000)
        return menu

    def confirm_dialog(self, name_re):
        dlg = self.p.locator('[data-testid="confirmationSheetDialog"], [role="alertdialog"], [role="dialog"]').last
        dlg.wait_for(state="visible", timeout=3000)
        btn = dlg.locator('[data-testid="confirmationSheetConfirm"]')
        if not btn.count():
            btn = dlg.get_by_role("button", name=name_re)
        if not btn.count():
            return False
        btn.last.click(timeout=3000)
        return True

    def gone(self, handle, timeout=5000):
        try:
            self.p.wait_for_function("el => !el.isConnected", arg=handle, timeout=timeout)
            return True
        except PWTimeout:
            self.guard()
            return False

    @staticmethod
    def menu_button(container):
        for sel in (
            '[data-testid="caret"]',
            'button[aria-haspopup="menu"]',
            '[role="button"][aria-haspopup="menu"]',
        ):
            loc = container.locator(sel)
            if loc.count():
                return loc.first
        loc = container.get_by_role("button", name=MORE_RE)
        return loc.first if loc.count() else None

    def article_key(self, a):
        try:
            href = a.locator('a[href*="/status/"]').first.get_attribute("href", timeout=1500)
            if href:
                return href.split("?")[0]
        except Exception:
            pass
        try:
            return a.inner_text(timeout=1500)[:100]
        except Exception:
            return None

    # ---------- boucle generique ----------
    def loop(self, name, cap_key, step):
        done = fails = idle = 0
        while idle < 6 and fails < self.max_fail:
            if self.caps.get(cap_key) and self.state.count(cap_key) >= self.caps[cap_key] and not self.dry:
                log(f"[{name}] plafond quotidien atteint ({self.caps[cap_key]}). Relance demain pour continuer.")
                break
            if self.limit and done >= self.limit:
                log(f"[{name}] limite --limit atteinte ({self.limit})")
                break
            try:
                res = step()
            except Restricted:
                raise
            except PWTimeout:
                res = None
                self.esc()
            except Exception as e:
                log(f"  ! {e.__class__.__name__}: {str(e)[:140]}")
                res = None
                self.esc()
            self.guard()
            if res is True:
                done += 1
                idle = fails = 0
                self.err_hits = 0
                speed_up()
                if not self.dry:
                    self.state.add(cap_key)
                if done % 25 == 0:
                    log(f"  [{name}] {done} traites")
                    pause(4.0, 8.0)
            elif res is None:
                fails += 1
                slow_down()
                idle += 1
                self.scroll()
            else:
                idle += 1
                self.scroll()
        verb = "comptes (dry-run)" if self.dry else "traites"
        log(f"[{name}] termine : {done} elements {verb}")
        return done

    # ---------- posts, reponses, reposts ----------
    def delete_posts(self, tab="", cap_key="posts"):
        self.goto(f"{self.user}{tab}")
        skipped = self.skipped = set()
        own = f'a[href^="/{self.user}/status/" i]'

        def step():
            arts = self.p.locator("main article")
            failed = False
            for i in range(arts.count()):
                a = arts.nth(i)
                key = self.article_key(a)
                if key is None or key in skipped:
                    continue
                handle = a.element_handle(timeout=2000)
                if handle is None:
                    continue
                a.scroll_into_view_if_needed(timeout=3000)

                unrt = a.locator('[data-testid="unretweet"]')
                if not unrt.count():
                    unrt = a.get_by_role("button", name=UNREPOST_RE)
                if unrt.count():
                    skipped.add(key)
                    if self.dry:
                        return True
                    unrt.first.click(timeout=3000)
                    pause(0.4, 0.8)
                    conf = self.p.locator('[data-testid="unretweetConfirm"]')
                    if not conf.count():
                        conf = self.p.get_by_role("menuitem", name=UNREPOST_MENU_RE)
                    if not conf.count():
                        self.esc()
                        failed = True
                        continue
                    conf.first.click(timeout=3000)
                    if self.gone(handle, 4000) or not a.locator('[data-testid="unretweet"]').count():
                        pause(0.9, 1.5)
                        return True
                    failed = True
                    continue

                if not a.locator(own).count():
                    skipped.add(key)
                    continue
                menu_btn = self.menu_button(a)
                if not menu_btn:
                    skipped.add(key)
                    continue
                skipped.add(key)
                if self.dry:
                    return True
                menu = self.open_menu(menu_btn)
                item = menu.get_by_role("menuitem", name=DELETE_RE)
                if not item.count():
                    self.esc()
                    continue
                item.first.click(timeout=3000)
                pause(0.4, 0.8)
                if not self.confirm_dialog(DELETE_RE):
                    self.esc()
                    failed = True
                    continue
                if self.gone(handle, 5000):
                    pause(1.0, 1.8)
                    return True
                log("  ! suppression non confirmee par la page, on passe au suivant")
                failed = True
            return None if failed else False

        return self.loop("posts" + (tab or ""), cap_key, step)

    # ---------- likes ----------
    def unlike_all(self):
        self.goto(f"{self.user}/likes")
        skipped = self.skipped = set()

        def find_btn(a):
            loc = a.locator('[data-testid="unlike"]')
            if loc.count():
                return loc.first
            loc = a.get_by_role("button", name=UNLIKE_RE)
            return loc.first if loc.count() else None

        def state_of(bh):
            try:
                return (bh.get_attribute("data-testid"), bh.get_attribute("aria-label"))
            except Exception:
                return None

        def step():
            arts = self.p.locator("main article")
            failed = False
            for i in range(arts.count()):
                a = arts.nth(i)
                key = self.article_key(a)
                if key is None or key in skipped:
                    continue
                btn = find_btn(a)
                if not btn:
                    skipped.add(key)
                    continue
                skipped.add(key)
                if self.dry:
                    return True
                a.scroll_into_view_if_needed(timeout=3000)
                bh = btn.element_handle(timeout=2000)
                before = state_of(bh)
                btn.click(timeout=3000)
                pause(0.7, 1.3)
                after = state_of(bh)
                if after != before:
                    return True
                failed = True
            return None if failed else False

        return self.loop("likes", "likes", step)

    # ---------- signets ----------
    def clear_bookmarks(self):
        self.goto("i/bookmarks")
        if self.dry:
            log("[signets] dry-run : rien a compter")
            return 0
        try:
            btn = self.menu_button(self.p.locator("main"))
            if not btn:
                log("[signets] menu introuvable (deja vide ?)")
                return 0
            menu = self.open_menu(btn)
            item = menu.get_by_role("menuitem", name=R(r"(clear all bookmarks|supprimer tous les signets|effacer)"))
            if not item.count():
                self.esc()
                log("[signets] option 'tout supprimer' introuvable")
                return 0
            item.first.click(timeout=3000)
            pause(0.5, 1.0)
            if self.confirm_dialog(R(r"^(clear|supprimer|effacer)")):
                log("[signets] vides")
                return 1
        except PWTimeout:
            log("[signets] rien a vider ou menu introuvable")
        return 0

    # ---------- abonnements ----------
    def unfollow_all(self):
        self.goto(f"{self.user}/following")
        skipped = self.skipped = set()

        def step():
            btns = self.p.locator("main").get_by_role("button", name=UNFOLLOW_BTN_RE)
            failed = False
            for i in range(btns.count()):
                btn = btns.nth(i)
                try:
                    label = btn.get_attribute("aria-label", timeout=1500) or btn.inner_text(timeout=1500)
                except Exception:
                    continue
                if label in skipped:
                    continue
                skipped.add(label)
                if self.dry:
                    return True
                btn.scroll_into_view_if_needed(timeout=3000)
                bh = btn.element_handle(timeout=2000)
                btn.click(timeout=3000)
                pause(0.4, 0.8)
                if not self.confirm_dialog(UNFOLLOW_CONFIRM_RE):
                    self.esc()
                    failed = True
                    continue
                pause(0.8, 1.4)
                try:
                    now = bh.get_attribute("aria-label") or bh.inner_text()
                except Exception:
                    now = None
                if now != label:
                    return True
                failed = True
            return None if failed else False

        return self.loop("abonnements", "unfollow", step)

    # ---------- abonnes ----------
    def remove_followers(self):
        self.goto(f"{self.user}/followers")
        skipped = self.skipped = set()
        row_key = """b => {
            const c = b.closest('[data-testid="UserCell"]') || b.parentElement.parentElement.parentElement;
            const a = c && c.querySelector('a[href^="/"]');
            return a ? a.getAttribute('href') : '';
        }"""

        def step():
            btns = self.p.locator('main button[aria-haspopup="menu"], main [role="button"][aria-haspopup="menu"]')
            failed = False
            for i in range(btns.count()):
                btn = btns.nth(i)
                bh = btn.element_handle(timeout=2000)
                key = bh.evaluate(row_key)
                if not key or key in skipped:
                    continue
                skipped.add(key)
                if self.dry:
                    return True
                btn.scroll_into_view_if_needed(timeout=3000)
                menu = self.open_menu(btn)
                item = menu.get_by_role("menuitem", name=REMOVE_FOLLOWER_RE)
                if not item.count():
                    self.esc()
                    continue
                item.first.click(timeout=3000)
                pause(0.4, 0.8)
                if not self.confirm_dialog(R(r"^(remove|supprimer|retirer)")):
                    self.esc()
                    failed = True
                    continue
                pause(0.8, 1.4)
                try:
                    still = bh.evaluate("b => b.isConnected") and bh.evaluate(row_key) == key
                except Exception:
                    still = False
                if not still or self.gone(bh, 3000):
                    return True
                failed = True
            return None if failed else False

        return self.loop("abonnes", "followers", step)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Remet un compte X a zero (gratuit, sans API).")
    ap.add_argument("--user", required=True, help="pseudo X (avec ou sans @)")
    ap.add_argument("--all", action="store_true", help="tout nettoyer")
    for f in ("posts", "replies", "likes", "bookmarks", "following", "followers"):
        ap.add_argument(f"--{f}", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="compte sans rien modifier")
    ap.add_argument("--limit", type=int, default=0, help="max d'elements par etape (test)")
    ap.add_argument("--max-unfollow", type=int, default=150, help="plafond quotidien de desabonnements")
    ap.add_argument("--max-followers", type=int, default=300, help="plafond quotidien d'abonnes retires")
    ap.add_argument("--max-likes", type=int, default=600, help="plafond quotidien de likes retires")
    ap.add_argument("--max-posts", type=int, default=2000, help="plafond quotidien posts/reponses/reposts")
    ap.add_argument("--error-wait", type=int, default=30, help="secondes avant de re-essayer apres une erreur X (double a chaque echec)")
    ap.add_argument("--state-file", default="x-reset-state.json")
    ap.add_argument("--profile-dir", default=str(Path.home() / ".x-reset-profile"))
    ap.add_argument("--headless", action="store_true", help="deconseille (X peut bloquer)")
    ap.add_argument("--cdp", default=None, help="URL d'un Chrome/Edge deja ouvert et connecte, ex: http://localhost:9222")
    a = ap.parse_args(argv)
    a.user = a.user.strip().lstrip("@")
    return a


def check_identity(page, user):
    page.goto("https://x.com/home", wait_until="domcontentloaded")
    time.sleep(3)
    btn = page.locator('[data-testid="SideNav_AccountSwitcher_Button"]')
    if btn.count():
        txt = btn.first.inner_text()
        if f"@{user}".lower() not in txt.lower():
            sys.exit(f"ERREUR : le navigateur est connecte avec un autre compte ({txt.strip()!r}), pas @{user}. Rien n'a ete modifie.")
        log(f"Compte verifie : @{user}")
    else:
        log("! impossible de verifier le compte connecte, verifie-le toi-meme avant de continuer.")


def main():
    a = parse_args()
    if not any([a.all, a.posts, a.replies, a.likes, a.bookmarks, a.following, a.followers]):
        sys.exit("Choisis au moins une action (--all, --posts, --replies, --likes, --bookmarks, --following, --followers).")

    mode = "SIMULATION (dry-run)" if a.dry_run else "ACTIONS IRREVERSIBLES"
    print(f"{mode} sur @{a.user}. Telecharge ton archive avant.")
    if input(f"Tape le pseudo '{a.user}' pour confirmer : ").strip().lstrip("@") != a.user:
        sys.exit("Annule.")

    state = State(a.state_file)
    caps = {"unfollow": a.max_unfollow, "followers": a.max_followers, "likes": a.max_likes, "posts": a.max_posts, "replies": a.max_posts}

    with sync_playwright() as pw:
        if a.cdp:
            browser = pw.chromium.connect_over_cdp(a.cdp)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            page.set_default_timeout(5000)
            check_identity(page, a.user)
            input("Verifie que la fenetre est bien sur ton compte, puis appuie sur Entree ici... ")
        else:
            ctx = pw.chromium.launch_persistent_context(
                a.profile_dir, headless=a.headless, viewport={"width": 1280, "height": 900}
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(5000)
            page.goto("https://x.com/login")
            input("Connecte-toi dans la fenetre, puis appuie sur Entree ici... ")
            check_identity(page, a.user)

        r = Runner(page, a.user, state, caps, dry=a.dry_run, limit=a.limit, error_wait=a.error_wait)
        code = 0
        try:
            if a.all or a.posts:
                r.delete_posts("", "posts")
            if a.all or a.replies:
                r.delete_posts("/with_replies", "replies")
            if a.all or a.likes:
                r.unlike_all()
            if a.all or a.bookmarks:
                r.clear_bookmarks()
            if a.all or a.following:
                r.unfollow_all()
            if a.all or a.followers:
                r.remove_followers()
            log("Fini. Verifie ton profil.")
        except Restricted as e:
            log(f"ARRET : X a restreint le compte ou la session. Ne relance pas tout de suite. Detail : {e}")
            code = 2
        except KeyboardInterrupt:
            log("Arret propre demande par l'utilisateur.")
        finally:
            state.save()
            if not a.cdp:
                ctx.close()
        sys.exit(code)


if __name__ == "__main__":
    main()
