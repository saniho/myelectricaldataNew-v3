"""Relais des tests de comptes en mode serveur (même mécanique que MED-163).

`test_accounts.py` exige `SERVER_MODE=true` au chargement de `src.main` (montage des routeurs
d'authentification), alors que la suite tourne en mode client par défaut : sans ce relais, un
`pytest` ordinaire IGNORERAIT ces tests et la preuve n'aurait pas lieu. Le sous-processus reçoit
aussi une `DATABASE_URL` isolée pour ne jamais écrire dans la base de développement.

Lancement direct (même résultat) :
    SERVER_MODE=true DATABASE_URL=sqlite+aiosqlite:///<tmp>.db python -m pytest tests/integration/test_accounts.py
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from src.config import settings

API_DIR = Path(__file__).resolve().parents[2]
FICHIERS = ("tests/integration/test_accounts.py",)

pytestmark = pytest.mark.skipif(settings.SERVER_MODE, reason="déjà en mode serveur : les fichiers tournent en direct")


def test_comptes_rejoues_en_mode_serveur() -> None:
    base = tempfile.mkdtemp(prefix="med-accounts-")
    env = {
        **os.environ,
        "SERVER_MODE": "true",
        "DEBUG": "true",
        "SECRET_KEY": "Ue3vJq0sTzWxYb6rPn1aKc4Md5Lg8Hf2",
        "DATABASE_URL": f"sqlite+aiosqlite:///{base}/accounts.db",
    }
    termine = subprocess.run(
        [sys.executable, "-m", "pytest", *FICHIERS, "-q", "--tb=short", "-p", "no:cacheprovider"],
        cwd=API_DIR, env=env, capture_output=True, text=True, timeout=600,
    )
    assert termine.returncode == 0, termine.stdout[-4000:] + termine.stderr[-1000:]
    assert " skipped" not in termine.stdout.splitlines()[-1], "tests ignorés : la preuve n'a pas eu lieu"
