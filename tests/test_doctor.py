from desktop_mcp import doctor


def test_check_statuses():
    assert doctor._check("x", True)["status"] == "pass"
    assert doctor._check("x", False)["status"] == "fail"
    assert doctor._check("x", False, required=False)["status"] == "warn"
    assert "fix" not in doctor._check("x", True, fix="do something")


def test_binary_reports_path_and_missing(monkeypatch):
    monkeypatch.setattr(
        doctor.shutil, "which", lambda name: "/usr/bin/grim" if name == "grim" else None
    )
    found = doctor._binary("grim")
    missing = doctor._binary("nope", fix="install nope")
    assert found["ok"] is True and found["detail"] == "/usr/bin/grim"
    assert missing["status"] == "fail" and missing["fix"] == "install nope"


def test_credentials_reports_only_the_generic_source(monkeypatch):
    monkeypatch.setattr(
        doctor.config,
        "key_status",
        lambda: {"configured": True, "source": "command", "command_configured": True},
    )
    check = doctor._credentials()
    assert check["status"] == "pass"
    assert "command" in check["detail"]
    assert "secret" not in str(check).lower()


def test_credentials_warns_when_the_provider_returns_nothing(monkeypatch):
    monkeypatch.setattr(
        doctor.config,
        "key_status",
        lambda: {"configured": False, "source": "none", "command_configured": True},
    )
    check = doctor._credentials()
    assert check["status"] == "warn"
    assert "returned no value" in check["detail"]


def test_config_permissions_warns_for_a_readable_secret(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    directory = tmp_path / "desktop-mcp"
    directory.mkdir()
    path = directory / "config.json"
    path.write_text("{}")
    path.chmod(0o644)
    checks = doctor._config_permissions()
    assert checks[0]["status"] == "warn"
    assert "chmod 600" in checks[0]["fix"]

    path.chmod(0o600)
    assert doctor._config_permissions()[0]["status"] == "pass"


def _stub_checks(monkeypatch, failed: bool = False):
    def check(name, ok=True, **kwargs):
        return doctor._check(name, ok, **kwargs)

    monkeypatch.setattr(doctor, "_python_version", lambda: check("python", not failed))
    monkeypatch.setattr(doctor, "_module", lambda name, **kwargs: check(name, True))
    monkeypatch.setattr(doctor, "_atspi", lambda: check("atspi", True))
    monkeypatch.setattr(doctor, "_hyprland", lambda: check("hyprland", True))
    monkeypatch.setattr(doctor, "_binary", lambda name, **kwargs: check(name, True))
    monkeypatch.setattr(doctor, "_ydotool_daemon", lambda: check("ydotool", True))
    monkeypatch.setattr(doctor, "_ydotool_version", lambda: check("ydotool version", True))
    monkeypatch.setattr(doctor, "_uinput_access", lambda: check("uinput", True))
    monkeypatch.setattr(doctor, "_image_support", lambda: check("image", True, required=False))
    monkeypatch.setattr(doctor, "_credentials", lambda: check("credentials", True, required=False))
    monkeypatch.setattr(doctor, "_config_permissions", lambda: [])
    monkeypatch.setattr(doctor, "_session", lambda: [])
    monkeypatch.setattr(doctor, "_optional_binaries", lambda: [])
    monkeypatch.setattr(doctor.config, "get", lambda key: "value")
    monkeypatch.setattr(
        doctor.config,
        "key_status",
        lambda: {"configured": True, "source": "environment", "command_configured": False},
    )


def test_run_checks_is_green_when_required_checks_pass(monkeypatch):
    _stub_checks(monkeypatch)
    result = doctor.run_checks()
    assert result["ok"] is True
    assert result["summary"]["failed"] == 0
    assert result["config"]["key"]["source"] == "environment"


def test_run_checks_fails_on_a_required_check(monkeypatch):
    _stub_checks(monkeypatch, failed=True)
    result = doctor.run_checks()
    assert result["ok"] is False
    assert result["summary"]["failed"] == 1


def test_run_checks_initializes_session_env_before_hyprland(monkeypatch):
    _stub_checks(monkeypatch)
    calls = []
    monkeypatch.setattr(doctor, "ensure_session_env", lambda: calls.append("env"))
    monkeypatch.setattr(
        doctor,
        "_hyprland",
        lambda: calls.append("hyprland") or doctor._check("hyprland", True),
    )
    doctor.run_checks(session=True)
    assert calls == ["env", "hyprland"]


def test_run_checks_no_session_skips_live_checks(monkeypatch):
    _stub_checks(monkeypatch)
    calls = []
    monkeypatch.setattr(
        doctor, "_atspi", lambda: calls.append("atspi") or doctor._check("atspi", True)
    )
    monkeypatch.setattr(
        doctor, "_gi_import", lambda: calls.append("gi") or doctor._check("gi", True)
    )
    monkeypatch.setattr(
        doctor,
        "_hyprland",
        lambda: calls.append("hyprland") or doctor._check("hyprland", True),
    )
    monkeypatch.setattr(
        doctor, "_session", lambda: calls.append("session") or []
    )
    result = doctor.run_checks(session=False)
    assert result["session"] is False
    assert calls == ["gi"]


def test_uinput_access_reports_write(monkeypatch):
    class Stat:
        st_gid = 995
        st_mode = 0o660

    class Group:
        gr_name = "input"

    monkeypatch.setattr(doctor.os.path, "exists", lambda path: True)
    monkeypatch.setattr(doctor.os, "access", lambda path, mode: True)
    monkeypatch.setattr(doctor.os, "stat", lambda path: Stat())
    monkeypatch.setattr(doctor.grp, "getgrgid", lambda gid: Group())
    check = doctor._uinput_access()
    assert check["ok"] is True
    assert "input" in check["detail"]


def test_ydotool_version_rejects_old_ubuntu_package(monkeypatch):
    class Result:
        stdout = "0.1.8-3build1"

    monkeypatch.setattr(
        doctor.shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in ("ydotool", "dpkg-query") else None,
    )
    monkeypatch.setattr(doctor.subprocess, "run", lambda *args, **kwargs: Result())
    check = doctor._ydotool_version()
    assert check["ok"] is False
    assert "0.1.8" in check["detail"]


def test_ydotool_version_accepts_1_0(monkeypatch):
    class Result:
        stdout = "1.0.4-3"

    monkeypatch.setattr(
        doctor.shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in ("ydotool", "dpkg-query") else None,
    )
    monkeypatch.setattr(doctor.subprocess, "run", lambda *args, **kwargs: Result())
    assert doctor._ydotool_version()["ok"] is True
