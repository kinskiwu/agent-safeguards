from pathlib import Path


def link_skills(kit: Path, dest: Path) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)

    kept = []
    for source in kit_skills(kit):
        link = dest / source.name
        if link.is_symlink():
            link.unlink()
        elif link.exists():
            kept.append(link)
            continue
        link.symlink_to(source)
    return kept


def unlinked(kit: Path, dest: Path) -> list[str]:
    return [
        source.name for source in kit_skills(kit) if not is_link_to(dest / source.name, source)
    ]


def kit_skills(kit: Path) -> list[Path]:
    folders = (kit.resolve() / "skills").iterdir()
    return sorted(folder for folder in folders if (folder / "SKILL.md").exists())


def is_link_to(link: Path, source: Path) -> bool:
    return link.is_symlink() and link.readlink() == source
