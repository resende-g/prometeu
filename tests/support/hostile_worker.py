"""Worker hostil para testar supervisores. Executado com `python -m`."""

import json
import os
import subprocess
import sys
import time


def main() -> None:
    request = json.loads(sys.stdin.buffer.read())
    mode = request["mode"]
    if mode == "alloc":  # estoura memória (blocos pequenos: o pico chega perto do limite)
        blocks = []
        while True:
            blocks.append(bytearray(4 * 1024 * 1024))
    if mode == "spin":  # laço de CPU
        while True:
            pass
    if mode == "cpu_limit":  # impõe RLIMIT_CPU a si mesmo e gira: o kernel envia SIGXCPU
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (1, 2))
        while True:
            pass
    if mode == "sleep":  # prende o worker e informa o pid
        # escrita atômica: quem espera o arquivo nunca lê um pid vazio
        partial = request["pid_file"] + ".parcial"
        with open(partial, "w", encoding="ascii") as stream:
            stream.write(str(os.getpid()))
        os.replace(partial, request["pid_file"])
        time.sleep(120)
    if mode == "flood":  # resposta além do teto de IPC
        chunk = b"x" * (1024 * 1024)
        for _ in range(200):
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()
        return
    if mode == "spawn":  # tenta criar filho
        try:
            subprocess.run([sys.executable, "-c", "pass"], check=True)
            spawned = True
        except (OSError, subprocess.SubprocessError):
            spawned = False
        sys.stdout.write(json.dumps({"ok": True, "result": {"spawned": spawned}}))
        return
    sys.stdout.write(json.dumps({"ok": True, "result": {"mode": mode}}))


if __name__ == "__main__":
    main()
