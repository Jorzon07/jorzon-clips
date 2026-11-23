import json

from src.infrastructure.config.settings_store import AppSettings, SettingsStore


class FakeStore:
    def __init__(self):
        self.data = {}

    def get(self, name):
        return self.data.get(name)

    def set(self, name, value):
        if value:
            self.data[name] = value
        else:
            self.data.pop(name, None)


class BrokenStore:
    def get(self, name):
        raise OSError("sin acceso")

    def set(self, name, value):
        raise OSError("sin acceso")


def test_la_clave_no_se_escribe_en_el_json(tmp_path):
    path = tmp_path / "settings.json"
    store = FakeStore()
    SettingsStore(path, secrets=store).save(AppSettings(gemini_api_key="clave-123"))

    assert json.loads(path.read_text())["gemini_api_key"] == ""
    assert store.data["gemini_api_key"] == "clave-123"
    assert SettingsStore(path, secrets=store).load().gemini_api_key == "clave-123"


def test_clave_antigua_del_json_se_mueve_al_almacen(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"gemini_api_key": "vieja", "obs_port": 4455}))
    store = FakeStore()

    settings = SettingsStore(path, secrets=store).load()

    assert settings.gemini_api_key == "vieja"
    assert store.data["gemini_api_key"] == "vieja"
    assert json.loads(path.read_text())["gemini_api_key"] == ""


def test_si_el_almacen_falla_la_clave_sigue_en_el_json(tmp_path):
    path = tmp_path / "settings.json"
    SettingsStore(path, secrets=BrokenStore()).save(AppSettings(gemini_api_key="k"))
    assert json.loads(path.read_text())["gemini_api_key"] == "k"
    assert SettingsStore(path, secrets=BrokenStore()).load().gemini_api_key == "k"


def test_sin_almacen_funciona_como_antes(tmp_path):
    path = tmp_path / "settings.json"
    SettingsStore(path, secrets=None).save(AppSettings(gemini_api_key="k"))
    assert json.loads(path.read_text())["gemini_api_key"] == "k"
