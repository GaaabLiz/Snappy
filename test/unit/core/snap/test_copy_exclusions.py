from pylizlib.core.os.filesystem.tree import exclude_source_directories

from snappy.core.snap import SequentialFileCopyStrategy


def test_exact_source_exclusions_skip_registered_entries_and_keep_similar_names(tmp_path):
    """Only exact registered recovery entries disappear from scans and copies."""
    source = tmp_path / "source"
    source.mkdir()
    registered_file = source / "settings.txt_bck_ABC123"
    registered_file.write_text("retained original", encoding="utf-8")
    registered_directory = source / "assets_bck_DEF456"
    registered_directory.mkdir()
    (registered_directory / "old.bin").write_bytes(b"old")
    user_file = source / "manual_bck_notes.txt"
    user_file.write_text("user data", encoding="utf-8")
    copied = tmp_path / "copy"
    copied_manifest = {}

    with exclude_source_directories(
        (source,), (), exact_paths=(registered_file, registered_directory)
    ):
        SequentialFileCopyStrategy().copy_directory(source, copied, manifest=copied_manifest)

    assert set(item.name for item in copied.iterdir()) == {"manual_bck_notes.txt"}
    assert set(copied_manifest) == {".", "manual_bck_notes.txt"}
