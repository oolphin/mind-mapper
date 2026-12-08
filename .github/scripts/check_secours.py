"""Vérifie l'accès de secours sur une installation réelle, dans un vrai terminal (pty).

1. L'assistant : retour arrière puis abandon, rien ne doit changer.
2. L'assistant jusqu'au bout avec un mot de passe saisi sans affichage.

Lancé en root dans la machine de test, après check_server.py.
"""

import os
import pty
import re
import select
import sys
import time

CMD = os.environ.get("MM_SECOURS_CMD", "/usr/local/sbin/mind-mapper-secours")
PASSWORD = "Brise-Glace-Secours-2026"


class Term:
    def __init__(self):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execv(CMD, [CMD])
        self.buf = ""
        self.all = ""

    def expect(self, pattern: str, timeout: float = 60) -> str:
        end = time.time() + timeout
        while time.time() < end:
            m = re.search(pattern, self.buf)
            if m:
                self.buf = self.buf[m.end() :]
                return m.group(0)
            r, _, _ = select.select([self.fd], [], [], 0.5)
            if r:
                try:
                    data = os.read(self.fd, 4096).decode(errors="replace")
                except OSError:
                    break
                self.buf += data
                self.all += data
        sys.exit(f"Attendu {pattern!r}, reçu :\n{self.all}")

    def send(self, text: str) -> None:
        os.write(self.fd, (text + "\n").encode())

    def close(self) -> int:
        _, status = os.waitpid(self.pid, 0)
        return os.waitstatus_to_exitcode(status)


def optional(t: Term, final: str) -> str:
    """Répond non aux questions qui dépendent de l'état du compte, jusqu'à `final`."""
    while True:
        got = t.expect(rf"{final}|Retirer la double authentification|Adresses IP bloquées")
        if re.fullmatch(final, got):
            return got
        t.send("n")


# 1. Retour arrière puis abandon
t = Term()
t.expect("Numéro ou adresse")
t.send("")
t.expect("Votre choix")
t.send("2")
t.expect(r"Mot de passe \(vide pour revenir\)")
t.send("")  # retour au choix du mode
t.expect("Votre choix")
t.send("<")  # retour au choix du compte
t.expect("Numéro ou adresse")
t.send("1")
t.expect("Votre choix")
t.send("1")
optional(t, "Valider")
t.send("q")
t.expect("rien n'a été modifié")
assert t.close() == 0
print("Abandon après retours arrière : OK")

# 2. Mot de passe saisi, gardé définitif
t = Term()
t.expect("Numéro ou adresse")
t.send("")
t.expect("Votre choix")
t.send("2")
t.expect(r"Mot de passe \(vide pour revenir\)")
t.send(PASSWORD)
t.expect("Confirmation")
t.send(PASSWORD)
t.expect("L'obliger à changer")
t.send("n")
optional(t, "Valider")
t.send("o")
t.expect("C'est fait")
assert t.close() == 0
assert PASSWORD not in t.all, "le mot de passe saisi ne doit jamais s'afficher"
print("Mot de passe saisi sans affichage : OK")
