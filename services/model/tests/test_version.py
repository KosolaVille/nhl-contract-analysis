from nhl_model.version import model_version


def test_same_files_same_version_whatever_the_line_endings(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "gar.py").write_bytes(b"x = 1\ny = 2\n")
    (tmp_path / "b" / "gar.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    (tmp_path / "b" / "notes.txt").write_text("not part of the model")
    assert model_version(tmp_path / "a") == model_version(tmp_path / "b")


def test_code_data_and_file_names_all_count(tmp_path):
    (tmp_path / "gar.py").write_text("x = 1\n")
    seen = [model_version(tmp_path)]
    (tmp_path / "gar.py").write_text("x = 2\n")
    seen.append(model_version(tmp_path))
    (tmp_path / "talks.json").write_text("{}")
    seen.append(model_version(tmp_path))
    (tmp_path / "talks.json").rename(tmp_path / "fade.json")
    seen.append(model_version(tmp_path))
    assert len(set(seen)) == 4


def test_the_package_has_a_version():
    assert len(model_version()) == 12
