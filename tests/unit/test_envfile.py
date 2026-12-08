from sei.envfile import load_dotenv


def test_dotenv_sets_missing_variables_and_never_overrides_the_environment(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text('# comment\nA_KEY="quoted value"\nexport B_KEY=plain\nC_KEY = spaced \n\nbroken line\nSET_ALREADY=from-file\n', encoding="utf-8")
    for k in ("A_KEY", "B_KEY", "C_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SET_ALREADY", "from-shell")
    import os

    assert sorted(load_dotenv(f)) == ["A_KEY", "B_KEY", "C_KEY"]
    assert (os.environ["A_KEY"], os.environ["B_KEY"], os.environ["C_KEY"]) == ("quoted value", "plain", "spaced")
    assert os.environ["SET_ALREADY"] == "from-shell"
    for k in ("A_KEY", "B_KEY", "C_KEY"):
        monkeypatch.delenv(k)
