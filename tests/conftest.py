import os
import sys
import tempfile

# Testler gerçek kullanıcı ayarlarına asla dokunmasın: APPDATA'yı geçici klasöre yönlendir
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="nso-presence-test-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
