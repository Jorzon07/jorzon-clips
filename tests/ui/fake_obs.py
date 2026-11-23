"""OBS falso para las pruebas: un servidor obs-websocket 5 mínimo.

Solo usa la biblioteca estándar (sin paquetes extra). Responde a las
peticiones que usa la app y envía niveles de audio 20 veces por
segundo, que la prueba cambia con set_levels().
"""

import base64
import hashlib
import json
import socket
import struct
import threading
import time

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class FakeObs:

    def __init__(self, replay_path="", record_path="", replay_seconds=60,
                 discord=False):
        self.replay_path = str(replay_path)
        self.record_path = str(record_path)
        self.replay_seconds = replay_seconds
        self.discord = discord
        self.replay_active = True
        self.recording = False
        self.levels = {"Mic/Aux": 0.04, "Audio del escritorio": 0.03}
        self.requests = []

        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(8)
        self.port = self._server.getsockname()[1]

        self._clients = []          # sockets suscritos a eventos
        self._lock = threading.Lock()
        self._running = True
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._meters, daemon=True).start()

    # -- API para las pruebas -------------------------------------------

    def set_levels(self, **db_by_name):
        """set_levels(**{"Mic/Aux": -8}) en dBFS."""
        self.levels = {
            name.replace("_", " "): 10 ** (db / 20) for name, db in db_by_name.items()
        }

    def stop_recording(self):
        self.recording = False
        self.event("RecordStateChanged", {
            "outputActive": False,
            "outputState": "OBS_WEBSOCKET_OUTPUT_STOPPED",
            "outputPath": self.record_path,
        })

    def event(self, event_type, data):
        message = json.dumps({
            "op": 5,
            "d": {"eventType": event_type, "eventIntent": 64, "eventData": data},
        })
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            try:
                self._send(client, message)
            except OSError:
                with self._lock:
                    if client in self._clients:
                        self._clients.remove(client)

    def close(self):
        self._running = False
        try:
            self._server.close()
        except OSError:
            pass
        with self._lock:
            for client in self._clients:
                try:
                    client.close()
                except OSError:
                    pass

    # -- WebSocket ------------------------------------------------------

    def _accept(self):
        while self._running:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    @staticmethod
    def _send(client, text):
        payload = text.encode("utf-8")
        header = bytes([0x81])
        if len(payload) < 126:
            header += bytes([len(payload)])
        elif len(payload) < 65536:
            header += bytes([126]) + struct.pack(">H", len(payload))
        else:
            header += bytes([127]) + struct.pack(">Q", len(payload))
        client.sendall(header + payload)

    @staticmethod
    def _recv_exact(client, size):
        data = b""
        while len(data) < size:
            chunk = client.recv(size - len(data))
            if not chunk:
                raise ConnectionError
            data += chunk
        return data

    def _recv(self, client):
        first, second = self._recv_exact(client, 2)
        opcode = first & 0x0F
        length = second & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._recv_exact(client, 2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._recv_exact(client, 8))[0]
        mask = self._recv_exact(client, 4) if second & 0x80 else b"\0\0\0\0"
        data = bytes(
            byte ^ mask[i % 4] for i, byte in enumerate(self._recv_exact(client, length))
        )
        if opcode == 0x8:
            raise ConnectionError
        if opcode == 0x9:     # ping
            client.sendall(bytes([0x8A, 0]))
            return None
        return data.decode("utf-8") if opcode == 0x1 else None

    def _serve(self, client):
        try:
            request = b""
            while b"\r\n\r\n" not in request:
                chunk = client.recv(4096)
                if not chunk:
                    return
                request += chunk
            headers = {}
            for line in request.decode("latin-1").split("\r\n")[1:]:
                if ":" in line:
                    key, value = line.split(":", 1)
                    headers[key.strip().lower()] = value.strip()
            accept = base64.b64encode(
                hashlib.sha1((headers["sec-websocket-key"] + GUID).encode()).digest()
            ).decode()
            response = (
                "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n"
            )
            if "sec-websocket-protocol" in headers:
                response += "Sec-WebSocket-Protocol: obswebsocket.json\r\n"
            client.sendall((response + "\r\n").encode())

            self._send(client, json.dumps(
                {"op": 0, "d": {"obsWebSocketVersion": "5.5.0", "rpcVersion": 1}}
            ))
            while self._running:
                text = self._recv(client)
                if text is None:
                    continue
                message = json.loads(text)
                if message["op"] == 1:
                    self._send(client, json.dumps(
                        {"op": 2, "d": {"negotiatedRpcVersion": 1}}
                    ))
                    if message["d"].get("eventSubscriptions"):
                        with self._lock:
                            self._clients.append(client)
                elif message["op"] == 6:
                    self._answer(client, message["d"])
        except (ConnectionError, OSError, ValueError, KeyError):
            pass
        finally:
            with self._lock:
                if client in self._clients:
                    self._clients.remove(client)
            try:
                client.close()
            except OSError:
                pass

    def _meters(self):
        while self._running:
            time.sleep(0.05)
            self.event("InputVolumeMeters", {"inputs": [
                {"inputName": name, "inputUuid": name,
                 "inputLevelsMul": [[value] * 3, [value] * 3]}
                for name, value in self.levels.items()
            ]})

    # -- Peticiones -----------------------------------------------------

    def _answer(self, client, request):
        kind = request["requestType"]
        self.requests.append(kind)
        data, ok = {}, True

        if kind == "GetVersion":
            data = {"obsVersion": "31.0.0", "obsWebSocketVersion": "5.5.0"}
        elif kind == "GetRecordStatus":
            data = {"outputActive": self.recording, "outputPaused": False,
                    "outputDuration": 0, "outputTimecode": "", "outputBytes": 0}
        elif kind == "GetReplayBufferStatus":
            data = {"outputActive": self.replay_active}
        elif kind == "StartReplayBuffer":
            self.replay_active = True
        elif kind == "SaveReplayBuffer":
            threading.Timer(0.3, lambda: self.event(
                "ReplayBufferSaved", {"savedReplayPath": self.replay_path}
            )).start()
        elif kind == "GetLastReplayBufferReplay":
            data = {"savedReplayPath": self.replay_path}
        elif kind == "GetSpecialInputs":
            data = {"desktop1": "Audio del escritorio", "desktop2": None,
                    "mic1": "Mic/Aux", "mic2": None, "mic3": None, "mic4": None}
        elif kind == "GetOutputSettings":
            data = {"outputSettings": {"max_time_sec": self.replay_seconds}}
        elif kind == "GetInputList":
            inputs = [
                {"inputName": "Mic/Aux", "inputKind": "wasapi_input_capture"},
                {"inputName": "Audio del escritorio",
                 "inputKind": "wasapi_output_capture"},
            ]
            if self.discord:
                inputs.append({"inputName": "Voces",
                               "inputKind": "wasapi_process_output_capture"})
            data = {"inputs": inputs}
        elif kind == "GetInputSettings":
            data = {"inputSettings": {"window": "Discord:Chrome_WidgetWin_1:Discord.exe"}}
        elif kind == "GetVideoSettings":
            data = {"baseWidth": 1920, "baseHeight": 1080,
                    "outputWidth": 1920, "outputHeight": 1080}
        elif kind == "GetCurrentProgramScene":
            data = {"currentProgramSceneName": "Directo", "sceneName": "Directo"}
        elif kind == "GetSceneItemList":
            data = {"sceneItems": []}
        else:
            ok = False

        response = {
            "requestType": kind,
            "requestId": request["requestId"],
            "requestStatus": {"result": ok, "code": 100 if ok else 204},
        }
        if data:
            response["responseData"] = data
        try:
            self._send(client, json.dumps({"op": 7, "d": response}))
        except OSError:
            pass
