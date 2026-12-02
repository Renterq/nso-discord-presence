"""Sistem tepsisi arayüzü (pystray) + küçük tkinter diyalogları."""
from __future__ import annotations

import logging
import os
import queue
import threading
import webbrowser

import pystray
from PIL import Image, ImageDraw
from pystray import Menu, MenuItem as Item

from . import APP_NAME, REPO_URL, __version__, autostart
from .config import CONFIG_DIR, Config
from .engine import Engine
from .providers import PROVIDERS
from .coral import build_login_url, exchange_session_token, parse_redirect

log = logging.getLogger(__name__)


def make_icon_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 8, 30, 56), 10, fill=(0, 171, 232))    # sol joy-con
    d.rounded_rectangle((34, 8, 62, 56), 10, fill=(255, 60, 40))   # sağ joy-con
    d.ellipse((11, 18, 21, 28), fill="white")
    d.ellipse((43, 36, 53, 46), fill="white")
    return img


class Dialogs:
    """Tüm tkinter işlerini TEK bir iş parçacığında sırayla çalıştırır (Tk thread-safe değil)."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self._loop, daemon=True, name="dialogs").start()

    def _loop(self):
        while True:
            fn = self.q.get()
            try:
                fn()
            except Exception:
                log.exception("Diyalog hatası")

    def run(self, fn):
        self.q.put(fn)

    # Aşağıdakiler yalnızca run() içinden çağrılmalı
    @staticmethod
    def _root():
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        return root

    def ask(self, title, prompt, initial=""):
        from tkinter import simpledialog
        root = self._root()
        try:
            return simpledialog.askstring(title, prompt, initialvalue=initial, parent=root)
        finally:
            root.destroy()

    def info(self, title, msg, error=False):
        from tkinter import messagebox
        root = self._root()
        try:
            (messagebox.showerror if error else messagebox.showinfo)(title, msg, parent=root)
        finally:
            root.destroy()


class TrayApp:
    def __init__(self):
        self.cfg = Config()
        self.dialogs = Dialogs()
        self.icon = pystray.Icon("nso_discord_presence", make_icon_image(), APP_NAME, menu=self._menu())
        self.engine = Engine(self.cfg, on_change=self._refresh, notify=self._notify)

    def run(self):
        try:
            autostart.refresh()  # uygulama taşındıysa başlangıç kaydını güncelle
        except OSError:
            log.warning("Otomatik başlatma kaydı güncellenemedi")
        self.engine.start()
        if not self.cfg.get("discord_client_id"):
            self.dialogs.run(self._ask_client_id_dialog)
        self.icon.run()

    # ------------------------------------------------------------ glue -----
    def _refresh(self):
        try:
            self.icon.title = f"{APP_NAME}\n{self.engine.status}"[:127]
            self.icon.update_menu()
        except Exception:
            pass  # simge henüz çizilmemiş olabilir

    def _notify(self, title, msg):
        try:
            self.icon.notify(msg, title)
        except Exception:
            log.warning("Bildirim gösterilemedi: %s - %s", title, msg)

    # ------------------------------------------------------------ menu -----
    def _menu(self) -> Menu:
        cfg = self.cfg
        return Menu(
            Item(lambda item: self.engine.status[:60], None, enabled=False),
            Menu.SEPARATOR,
            Item("Mod", Menu(
                Item("Otomatik – Nintendo arkadaş takibi", self._mode_action("coral"),
                     checked=lambda item: cfg.get("mode") == "coral", radio=True),
                Item("Manuel – Hızlı Oyun Seçici", self._mode_action("local"),
                     checked=lambda item: cfg.get("mode") == "local", radio=True),
            )),
            Item("Takip edilen hesap", Menu(lambda: list(self._friend_items()))),
            Item("Hızlı Oyun Seçici", Menu(lambda: list(self._game_items()))),
            Item(lambda item: "Paylaşıma devam et" if self.engine.paused else "Paylaşımı duraklat",
                 self._toggle_pause),
            Menu.SEPARATOR,
            Item("Ayarlar", Menu(
                Item(lambda item: "Nintendo hesabı: bağlı ✓ (değiştir…)" if cfg.get("session_token")
                     else "Nintendo hesabına giriş yap…", self._login),
                Item(lambda item: "Discord uygulaması: tanımlı ✓ (değiştir…)" if cfg.get("discord_client_id")
                     else "Discord Application ID…", lambda: self.dialogs.run(self._ask_client_id_dialog)),
                Item(lambda item: "nxapi-auth istemcisi: tanımlı ✓ (değiştir…)"
                     if cfg.get("nxapi_auth_client_id") else "nxapi-auth Client ID…",
                     lambda: self.dialogs.run(self._ask_nxapi_client_dialog)),
                Menu.SEPARATOR,
                Item("Windows ile birlikte başlat", self._toggle_autostart,
                     checked=lambda item: autostart.is_enabled()),
                Item("Gelişmiş", Menu(
                    Item("f-token sağlayıcısı", Menu(lambda: list(self._provider_items()))),
                    Item("Yapılandırma dosyasını aç", self._open_config),
                    Item("Yapılandırmayı yeniden yükle", self._reload_config),
                    Item("Günlük kaydını aç", self._open_log),
                )),
            )),
            Item(f"Hakkında (v{__version__})", lambda: webbrowser.open(REPO_URL)),
            Item("Çıkış", self._quit),
        )

    def _mode_action(self, mode):
        def act(icon, item):
            self.engine.send("mode", mode)
        return act

    def _friend_items(self):
        friends = self.engine.friends
        if not friends:
            yield Item("(liste boş – Coral modunda yenileyin)", None, enabled=False)
        tracked = self.cfg.get("tracked_nsa_id")
        for f in friends:
            label = f"{f.name} — {f.game_name}" if f.is_playing else f"{f.name} ({f.state.lower()})"
            yield Item(label[:60], self._track_action(f.nsa_id, f.name),
                       checked=(lambda item, i=f.nsa_id: i == tracked), radio=True)
        yield Menu.SEPARATOR
        yield Item("Listeyi yenile", lambda: self.engine.send("refresh"))

    def _track_action(self, nsa_id, name):
        def act(icon, item):
            self.engine.send("track", nsa_id, name)
        return act

    def _game_items(self):
        games = self.cfg.get("local_games") or []
        cur = self.cfg.get("current_local_game")
        is_local = self.cfg.get("mode") == "local"
        for i, g in enumerate(games):
            yield Item(g["name"][:60], self._game_action(i),
                       checked=(lambda item, i=i: is_local and i == cur), radio=True)
        yield Menu.SEPARATOR
        yield Item("Oyun ekle…", lambda: self.dialogs.run(self._add_game_dialog))
        yield Item("Seçili oyunun görselini değiştir…", lambda: self.dialogs.run(self._edit_image_dialog),
                   enabled=cur is not None)
        yield Item("Seçili oyunu listeden sil", self._remove_game, enabled=cur is not None)

    def _game_action(self, idx):
        def act(icon, item):
            self.engine.send("local_game", idx)
        return act

    def _provider_items(self):
        current = self.cfg.get("f_provider")
        for name in PROVIDERS:
            yield Item(name, self._provider_action(name),
                       checked=(lambda item, n=name: n == current), radio=True)

    def _provider_action(self, name):
        def act(icon, item):
            self.cfg.set("f_provider", name)
            self.engine.send("reset_client")
        return act

    # ------------------------------------------------------------ actions --
    def _toggle_pause(self):
        self.engine.send("resume" if self.engine.paused else "pause")

    def _toggle_autostart(self):
        autostart.disable() if autostart.is_enabled() else autostart.enable()
        self.icon.update_menu()

    def _open_config(self):
        os.startfile(self.cfg.path)

    def _open_log(self):
        log_path = CONFIG_DIR / "app.log"
        if log_path.exists():
            os.startfile(log_path)

    def _reload_config(self):
        self.cfg.load()
        self.engine.send("reset_client")

    def _remove_game(self):
        games = self.cfg.get("local_games")
        cur = self.cfg.get("current_local_game")
        if cur is not None and 0 <= cur < len(games):
            games.pop(cur)
            self.cfg.set("local_games", games, save=False)
            self.cfg.set("current_local_game", None)
            self.engine.send("local_game", None)

    def _quit(self):
        self.engine.send("stop")
        self.engine.join(timeout=3)
        self.icon.stop()

    def _login(self):
        self.dialogs.run(self._login_dialog)

    # ------------------------------------------------------------ dialogs (dialog thread) --
    def _login_dialog(self):
        url, verifier, state = build_login_url()
        webbrowser.open(url)
        link = self.dialogs.ask(
            "Nintendo hesabına giriş",
            "Tarayıcıda açılan sayfada giriş yapın.\n\n"
            "'Bu kişiyi seç' (Select this account) butonuna SAĞ tıklayın,\n"
            "'Bağlantı adresini kopyala' deyin ve buraya yapıştırın:")
        if not link:
            return
        try:
            token = exchange_session_token(parse_redirect(link, state), verifier)
        except Exception as e:
            self.dialogs.info("Giriş tamamlanamadı", str(e), error=True)
            return
        self.cfg.set("session_token", token, save=False)
        self.cfg.set("mode", "coral")
        self.engine.send("reset_client")
        self.dialogs.info("Giriş başarılı", "Nintendo hesabınız bağlandı.\n\n"
                                            "Şimdi 'Takip edilen hesap' menüsünden oyununu paylaşmak\n"
                                            "istediğiniz hesabı seçin.")

    def _ask_client_id_dialog(self):
        cid = self.dialogs.ask("Discord Application ID",
                               "discord.com/developers/applications adresinde bir uygulama oluşturun\n"
                               "(adı Discord'da 'Oynuyor: <ad>' olarak görünür, örn. 'Nintendo Switch')\n"
                               "ve Application ID'yi yapıştırın:",
                               self.cfg.get("discord_client_id"))
        if cid and cid.strip().isdigit():
            self.cfg.set("discord_client_id", cid.strip())
            self.engine.send("refresh")
        elif cid:
            self.dialogs.info("Geçersiz", "Application ID yalnızca rakamlardan oluşur.", error=True)

    def _ask_nxapi_client_dialog(self):
        webbrowser.open("https://nxapi-auth.fancy.org.uk/oauth/clients")
        cid = self.dialogs.ask("nxapi-auth Client ID",
                               "Açılan sayfada yeni bir istemci oluşturun. İstemci sayfasında:\n"
                               " • Allowed grant types: 'Client credentials' ve 'Refresh token'\n"
                               " • Scope → nxapi-znca-api: 'f-generation', 'Request encryption',\n"
                               "   'Response decryption'\n"
                               "işaretleyip kaydedin, ardından Client ID'yi buraya yapıştırın:",
                               self.cfg.get("nxapi_auth_client_id"))
        if cid is None:
            return
        self.cfg.set("f_provider", "nxapi", save=False)
        self.cfg.set("nxapi_auth_client_id", cid.strip())
        self.engine.send("reset_client")

    def _add_game_dialog(self):
        name = self.dialogs.ask("Oyun ekle", "Oyun adı:")
        if not name or not name.strip():
            return
        image = self.dialogs.ask("Oyun ekle", "Kapak görseli URL'si (https://...) veya Discord asset anahtarı\n"
                                              "(boş bırakılabilir):") or ""
        games = self.cfg.get("local_games") or []
        games.append({"name": name.strip(), "image": image.strip()})
        self.cfg.set("local_games", games)
        self.engine.send("local_game", len(games) - 1)

    def _edit_image_dialog(self):
        games = self.cfg.get("local_games")
        cur = self.cfg.get("current_local_game")
        if cur is None or not (0 <= cur < len(games)):
            return
        image = self.dialogs.ask("Görsel", f"'{games[cur]['name']}' için görsel URL'si:", games[cur].get("image", ""))
        if image is None:
            return
        games[cur]["image"] = image.strip()
        self.cfg.set("local_games", games)
        self.engine.send("local_game", cur)
