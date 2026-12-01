"""Build the user ZIP and its fallback update metadata from the same Git revision."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sha = subprocess.check_output(["git", "rev-parse", "--verify", f"{args.revision}^{{commit}}"], cwd=root, text=True).strip()
    manifest = json.loads(subprocess.check_output(["git", "show", f"{sha}:plugin/plugin.json"], cwd=root))
    name, tag = manifest["name"], "v" + manifest["version"]
    args.destination.mkdir(parents=True, exist_ok=True)
    archive = (args.destination / f"{name}-{tag}.zip").resolve()
    subprocess.run(["git", "archive", "--format=zip", f"--prefix={name}-{tag}/", "-o", str(archive), sha,
                    "--", "plugin", "install.py", "requirements.txt", "INSTALL_SKILL.md", "README.md",
                    "README.en.md", "SECURITY.md", "LICENSE", "assets", "examples"], cwd=root, check=True)
    asset = {"name": archive.name, "state": "uploaded", "size": archive.stat().st_size,
             "browser_download_url": f"https://github.com/Lyl101010/{name}/releases/download/{tag}/{archive.name}",
             "digest": "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()}
    metadata = {"tag_name": tag, "draft": False, "prerelease": False, "assets": [asset]}
    (args.destination / "monitor-update.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
