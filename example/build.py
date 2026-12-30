"""예시 화면 만들기: 지어낸 자료(example/자료)와 맵(map.json)을 실제 스크립트에 그대로 통과시켜 결과 폴더를 만듦.

사용: python3 example/build.py <결과 폴더>
- 변환 → 맵 검사 → 분석 문서 검사 → 화면 만들기. 하나라도 실패하면 종료 코드 1
- 결과 폴더에는 index.html(맵 화면)과 요약 · 질문지 · 분석 문서만 둠. 원문 조각(.wye)은 두지 않음
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "_core" / "scripts"


def run(script: str, *args: str) -> None:
    """스크립트 하나를 돌림. 실패하면 출력을 보이고 멈춤."""
    done = subprocess.run([sys.executable, str(SCRIPTS / script), *args], capture_output=True, text=True, encoding="utf-8")
    print(done.stdout + done.stderr, end="")
    if done.returncode:
        sys.exit(1)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    site = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "도서관 예약 개편"
        wye = work / ".wye"
        wye.mkdir(parents=True)
        run("profiles.py", str(wye), "--init", "general")
        run("convert.py", "--src", str(HERE / "자료"), "--work", str(work))
        shutil.copy(HERE / "map.json", wye / "map.json")
        shutil.copytree(HERE / "분석", work / "Wye" / "분석")
        run("check.py", str(wye))
        run("verify.py", str(wye))
        run("render.py", str(wye))
        shutil.copytree(work / "Wye", site, dirs_exist_ok=True)
    (site / "맵.html").replace(site / "index.html")


if __name__ == "__main__":
    main()
