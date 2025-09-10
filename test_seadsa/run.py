import os
from pathlib import Path
import subprocess
from typing import Set, Dict

JOBS_DIR = Path(__file__).parent.parent / "seahorn" / "jobs"
OUTPUT_DIR = Path(__file__).parent / "output"

# These are hard-coded for now
SEAHORN_INCLUDE = Path("~/seahorn/include").expanduser()
SEAHORN_INCLUDE_2 = Path(__file__).parent.parent / "seahorn" / "include"
AWS_INCLUDE = Path(__file__).parent.parent / "aws-c-common" / "include"
AWS_COMMON_INCLUDE = (
    Path(__file__).parent.parent / "seahorn" / "include" / "aws" / "common"
)

CLANG_PATHS = {
    14: Path("/usr/bin/clang-14"),
    15: Path("/home/k323lee/llvm-project/build/bin/clang-15"),
}

SEADSA_PATHS = {
    14: Path("/home/k323lee/sea-dsa-14/build/run/bin/seadsa"),
    15: Path("/home/k323lee/sea-dsa/build/run/bin/seadsa"),
}


class TestJob:
    def __init__(self, suite: str, job: str, c_path: Path):
        self.suite = suite
        self.job = job
        self.c_path = c_path
        self.ll_path = {}
        self.dot_path: Dict[int, Path] = {}

    def compile_to_ll(
        self, clang_path: Path, clang_version: int, output_dir: Path
    ) -> bool:
        ll_suite_dir = output_dir / self.suite
        ll_suite_dir.mkdir(parents=True, exist_ok=True)
        ll_file = ll_suite_dir / f"{self.job}_{clang_version}.ll"
        try:
            subprocess.run(
                [
                    str(clang_path),
                    "-S",
                    "-fdeclspec",
                    "-emit-llvm",
                    str(self.c_path),
                    "-I",
                    str(SEAHORN_INCLUDE.resolve()),
                    "-I",
                    str(SEAHORN_INCLUDE_2.resolve()),
                    "-I",
                    str(AWS_INCLUDE.resolve()),
                    "-I",
                    str(AWS_COMMON_INCLUDE.resolve()),
                    "-o",
                    str(ll_file),
                ],
                check=True,
            )
            self.ll_path[clang_version] = ll_file
            return True
        except subprocess.CalledProcessError:
            return False

    def run_seadsa(
        self, seadsa_path: Path, clang_version: int, output_dir: Path
    ) -> bool:
        if clang_version not in self.ll_path:
            return False
        ll_file = self.ll_path[clang_version]
        dot_dir = output_dir / self.suite / "seadsa" / str(clang_version)
        dot_dir.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(
                [
                    str(seadsa_path),
                    "-sea-dsa=butd-cs",
                    "-sea-dsa-type-aware",
                    "-sea-dsa-dot",
                    str(ll_file),
                    f"--sea-dsa-dot-outdir={str(dot_dir)}",
                ],
                check=True,
            )
            dot_file = dot_dir / f"{ll_file.stem}.dsa.dot"
            self.dot_path[clang_version] = dot_file
            return True
        except subprocess.CalledProcessError:
            return False


def discover_jobs() -> Set[TestJob]:
    jobs: Set[TestJob] = set()
    for suite_dir in JOBS_DIR.iterdir():
        if not suite_dir.is_dir():
            continue
        c_files = list(suite_dir.glob("*.c"))
        if len(c_files) == 0:
            continue
        if len(c_files) > 1:
            print(f"Warning: Suite '{suite_dir.name}' contains more than one C file.")
        for c_file in c_files:
            suite_name = suite_dir.name
            job_name = c_file.stem
            job_obj = TestJob(suite=suite_name, job=job_name, c_path=c_file)
            jobs.add(job_obj)
    return jobs


if __name__ == "__main__":
    jobs = discover_jobs()
    failed_jobs = []
    seadsa_failed = []
    for job in jobs:
        for clang_version, clang_path in CLANG_PATHS.items():
            success = job.compile_to_ll(clang_path, clang_version, OUTPUT_DIR)
            if not success:
                failed_jobs.append(f"{job.suite}/{job.job} (clang-{clang_version})")
                continue
            seadsa_path = SEADSA_PATHS[clang_version]
            seadsa_success = job.run_seadsa(seadsa_path, clang_version, OUTPUT_DIR)
            if not seadsa_success:
                seadsa_failed.append(f"{job.suite}/{job.job} (seadsa-{clang_version})")
    if failed_jobs:
        print("\nCompilation failed for the following jobs:")
        for name in failed_jobs:
            print(f"  {name}")
    if seadsa_failed:
        print("\nSeaDSA analysis failed for the following jobs:")
        for name in seadsa_failed:
            print(f"  {name}")
