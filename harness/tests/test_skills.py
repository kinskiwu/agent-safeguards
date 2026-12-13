from pathlib import Path

import pytest
from agentic import skills

KIT_SKILLS = ["conventions", "tdd", "zoom-out"]


def make_kit(root: Path) -> Path:
    for name in KIT_SKILLS:
        folder = root / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    (root / "skills" / "__pycache__").mkdir()
    (root / "skills" / ".DS_Store").write_text("")
    return root


def test_linking_twice_leaves_one_link_per_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    kit = make_kit(Path("kit dir"))
    dest = tmp_path / "agents" / "skills"
    assert skills.unlinked(kit, dest) == KIT_SKILLS
    assert skills.link_skills(kit, dest) == []

    for name, target in [("tdd", tmp_path / "old kit" / "skills" / "tdd"), ("zoom-out", kit)]:
        (dest / name).unlink()
        (dest / name).symlink_to(target)
    (dest / "owner-skill").symlink_to(tmp_path)
    assert skills.unlinked(kit, dest) == ["tdd", "zoom-out"]

    for _ in range(2):
        assert skills.link_skills(kit, dest) == []

    assert sorted(entry.name for entry in dest.iterdir()) == sorted([*KIT_SKILLS, "owner-skill"])
    assert all((dest / name).readlink() == tmp_path / kit / "skills" / name for name in KIT_SKILLS)
    assert (dest / "owner-skill").readlink() == tmp_path
    assert skills.unlinked(kit, dest) == []


def test_real_folder_is_reported_and_kept(tmp_path: Path) -> None:
    kit = make_kit(tmp_path / "kit")
    dest = tmp_path / "skills"
    (dest / "tdd").mkdir(parents=True)
    (dest / "tdd" / "SKILL.md").write_text("owner's tdd\n")

    assert skills.link_skills(kit, dest) == [dest / "tdd"]

    assert (dest / "tdd" / "SKILL.md").read_text() == "owner's tdd\n"
    assert skills.unlinked(kit, dest) == ["tdd"]
    with pytest.raises(FileNotFoundError):
        skills.unlinked(tmp_path / "no kit", dest)
