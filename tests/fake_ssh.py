"""A stand-in for ``ssh -N -L 127.0.0.1:<port>:<host>:<rport> <dest>`` in tests: forwards the
local port to host:rport on this machine. Destination "fail" exits like a failed ssh."""

import socket
import sys
import threading


def pump(a: socket.socket, b: socket.socket) -> None:
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def main(argv: list[str]) -> int:
    dest = argv[-1]
    if dest == "fail":
        print("ssh: connect to host fail port 22: Connection refused", file=sys.stderr)
        return 255
    spec = argv[argv.index("-L") + 1]
    bind, port, host, rport = spec.split(":")
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((bind, int(port)))
    server.listen()
    while True:
        client, _ = server.accept()
        try:
            upstream = socket.create_connection((host, int(rport)))
        except OSError:
            client.close()
            continue
        threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
        threading.Thread(target=pump, args=(upstream, client), daemon=True).start()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
