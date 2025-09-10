import os
from pathlib import Path
import subprocess
from typing import Set, Dict, Optional
import re
import networkx as nx
import functools

LLVM_VERSION_PAIR = (14, 15)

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


class DotGraphIsomorphismChecker:
    """
    Handles .dot file reading and isomorphism checking using networkx.
    """

    def __init__(self):
        self._dotfile_cache = {}

    def read_dot(self, dot_path: Path):
        if dot_path in self._dotfile_cache:
            return self._dotfile_cache[dot_path]
        g = nx.drawing.nx_agraph.read_dot(str(dot_path))
        self._dotfile_cache[dot_path] = g
        return g

    @functools.cache
    def isomorphic(
        self, dot1: Path, dot2: Path, compare_node_labels=True, compare_edge_labels=True
    ):
        def get_label(attrs):
            label = ""
            if "label" in attrs:
                label = attrs["label"]
            elif 0 in attrs and "label" in attrs[0]:
                label = attrs[0]["label"]
            return label

        def comp_labels(attr1, attr2):
            return get_label(attr1) == get_label(attr2)

        g1 = self.read_dot(dot1)
        g2 = self.read_dot(dot2)
        node_comp = comp_labels if compare_node_labels else None
        edge_comp = comp_labels if compare_edge_labels else None
        return nx.is_isomorphic(g1, g2, node_match=node_comp, edge_match=edge_comp)


class TestJobFunction:
    def __init__(self, name: str, parent_job: "TestJob"):
        self.name = name
        self.parent_job = parent_job
        self.dot_files: Dict[int, Path] = {}  # version -> dot file path
        self.svg_files: Dict[int, Path] = {}  # version -> svg file path

    def __hash__(self):
        return hash((self.name, id(self.parent_job)))

    def __eq__(self, other):
        return (
            isinstance(other, TestJobFunction)
            and self.name == other.name
            and self.parent_job is other.parent_job
        )

    def get_dot_file(self, version: int) -> Optional[Path]:
        return self.dot_files.get(version, None)

    @functools.cache
    def is_isomorphic(
        self, v1: int, v2: int, checker: DotGraphIsomorphismChecker
    ) -> Optional[bool]:
        dot1 = self.get_dot_file(v1)
        dot2 = self.get_dot_file(v2)
        if not dot1 or not dot2:
            return None
        return checker.isomorphic(dot1, dot2)

    def generate_svg(self, version: int, output_dir: Path):
        dot_file = self.get_dot_file(version)
        if not dot_file or not dot_file.exists():
            return None
        svg_dir = output_dir / self.parent_job.suite / "seadsa" / str(version) / "svg"
        svg_dir.mkdir(parents=True, exist_ok=True)
        svg_file = svg_dir / (dot_file.stem + ".svg")
        try:
            subprocess.run(
                ["dot", "-Tsvg", str(dot_file), "-o", str(svg_file)], check=True
            )
            self.svg_files[version] = svg_file
            return svg_file
        except subprocess.CalledProcessError:
            return None


class TestJob:
    def __init__(self, suite: str, job: str, c_path: Path):
        self.suite = suite
        self.job = job
        self.c_path = c_path
        self.ll_path = {}
        self.dot_dir: Dict[int, Path] = {}
        self.functions: Dict[int, Set[TestJobFunction]] = {}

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
        dot_dir = output_dir / self.suite / "seadsa" / str(clang_version) / "dot"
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
            self.dot_dir[clang_version] = dot_dir
            return True
        except subprocess.CalledProcessError:
            return False

    def discover_functions(self):
        """
        Populates self.functions with discovered TestJobFunction objects for each clang version.
        """
        mem_dot_pattern = re.compile(r"^(?P<func>.+)\.mem\.dot$")
        for clang_version, dot_dir in self.dot_dir.items():
            functions: Dict[str, TestJobFunction] = {}
            if not dot_dir.exists():
                continue
            for dot_file in dot_dir.glob("*.mem.dot"):
                match = mem_dot_pattern.match(dot_file.name)
                if match:
                    func_name = match.group("func")
                    if func_name not in functions:
                        functions[func_name] = TestJobFunction(func_name, self)
                    functions[func_name].dot_files[clang_version] = dot_file
            self.functions[clang_version] = set(functions.values())

    def generate_svgs_for_functions(self, output_dir: Path):
        for version, funcs in self.functions.items():
            for func in funcs:
                func.generate_svg(version, output_dir)

    @functools.cache
    def are_functions_isomorphic(
        self, v1: int, v2: int, checker: DotGraphIsomorphismChecker
    ) -> Optional[bool]:
        # Find all function names present in both versions
        funcs_v1 = {f.name: f for f in self.functions.get(v1, set())}
        funcs_v2 = {f.name: f for f in self.functions.get(v2, set())}
        common_names = set(funcs_v1.keys()) & set(funcs_v2.keys())
        if not common_names:
            return None
        for name in common_names:
            f1 = funcs_v1[name]
            iso = f1.is_isomorphic(v1, v2, checker)
            if iso is False:
                return False
            if iso is None:
                return None
        return True


def discover_jobs() -> Set["TestJob"]:
    jobs: Set["TestJob"] = set()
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
    for job in jobs:
        job.discover_functions()
        job.generate_svgs_for_functions(OUTPUT_DIR)
    checker = DotGraphIsomorphismChecker()
    v1, v2 = LLVM_VERSION_PAIR
    print(f"\nChecking isomorphism for all jobs between LLVM {v1} and {v2}...")
    for job in jobs:
        result = job.are_functions_isomorphic(v1, v2, checker)
        if result is True:
            print(f"{job.suite}/{job.job}: OK")
        elif result is False:
            print(f"{job.suite}/{job.job}: KO")
        else:
            print(
                f"{job.suite}/{job.job}: N/A (no common functions or missing dot files)"
            )
    if failed_jobs:
        print("\nCompilation failed for the following jobs:")
        for name in failed_jobs:
            print(f"  {name}")
    if seadsa_failed:
        print("\nSeaDSA analysis failed for the following jobs:")
        for name in seadsa_failed:
            print(f"  {name}")
