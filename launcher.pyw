"""Konsol penceresi olmadan başlatıcı (çift tıklama, otomatik başlatma ve PyInstaller giriş noktası)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nso_presence.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
