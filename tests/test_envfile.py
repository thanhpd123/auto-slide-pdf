from autoslide.envfile import load_env


def test_load_env_sets_missing_only(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text('# comment\nGEMINI_API_KEY="abc"\nANTHROPIC_API_KEY=\nAUTOSLIDE_X = y z \n', encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AUTOSLIDE_X", "keep")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    load_env(f)
    import os
    assert os.environ["GEMINI_API_KEY"] == "abc"
    assert os.environ["AUTOSLIDE_X"] == "keep"
    assert "ANTHROPIC_API_KEY" not in os.environ


def test_load_env_missing_file_is_noop(tmp_path):
    load_env(tmp_path / "nope.env")
