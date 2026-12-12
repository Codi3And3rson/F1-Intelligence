"""Optional desktop server. Only start it for Ask, and own only our child."""
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import socket
import subprocess
import time


class LocalServer:
    process = None

    def start(self):
        if self.process and self.process.poll() is None:
            return
        server, model = os.environ['F1_ASK_SERVER'], os.environ['F1_ASK_MODEL']
        if not Path(server).is_file() or not Path(model).is_file():
            raise FileNotFoundError('Ask F1 needs the local model and server. Check local.json.')
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = str(probe.getsockname()[1])
        self.process = subprocess.Popen(
            [server, '-m', model, '--host', '127.0.0.1', '--port', port, '-c', '4096',
             '-np', '1', '--reasoning', 'off', '-ngl', '4'],
            creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.environ['F1_ASK_PORT'] = port

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=5)


def wait_for_model():
    """Run in the worker so loading never blocks the window."""
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        client = HTTPConnection('127.0.0.1', int(os.environ['F1_ASK_PORT']), timeout=2)
        try:
            client.request('GET', '/props')
            response = client.getresponse()
            if response.status == 200:
                return Path(json.loads(response.read())['model_path']) == Path(os.environ['F1_ASK_MODEL'])
        except (HTTPException, OSError):
            pass
        finally:
            client.close()
        time.sleep(.25)
    return False
