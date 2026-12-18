"""Create an isolated demo repository with all three kinds of local edits."""

from pathlib import Path
from shutil import copytree, ignore_patterns
from subprocess import run
from tempfile import mkdtemp


def create_demo() -> Path:
    source = Path(__file__).resolve().parents[1] / "demo-repository"
    root = Path(mkdtemp(prefix="dependency-doctor-"))
    copytree(
        source,
        root,
        dirs_exist_ok=True,
        ignore=ignore_patterns(".git", "node_modules", ".env*"),
    )

    def git(*args: str):
        run(["git", "-C", str(root), *args], check=True)

    git("init", "-q")
    git("add", "src", "tests", "package.json", "tsconfig.json", "README.md")
    git(
        "-c",
        "user.name=Demo",
        "-c",
        "user.email=demo@example.invalid",
        "commit",
        "-q",
        "--no-gpg-sign",
        "-m",
        "Demo baseline",
    )

    auth = root / "src/auth.ts"
    auth.write_text(
        auth.read_text().replace("email: normalized", "address: normalized")
    )
    git("add", "src/auth.ts")
    profile = root / "src/profile.ts"
    profile.write_text(profile.read_text().replace("user.email", "user.address"))
    (root / "src/contact.ts").write_text(
        'import { profile } from "./profile";\n\nexport const contact = profile;\n'
    )
    return root


if __name__ == "__main__":
    print(create_demo())
