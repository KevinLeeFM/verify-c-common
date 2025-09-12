import os
from pathlib import Path
import subprocess
from typing import Set, Dict, Optional
import re
import networkx as nx
import functools
import html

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
        self,
        dot1: Path,
        dot2: Path,
        compare_node_labels=False,
        compare_edge_labels=False,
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
        self.compile_status: Dict[int, bool] = {}  # version -> True/False
        self.compile_logs: Dict[int, str] = {}  # version -> log text

    def compile_to_ll(
        self, clang_path: Path, clang_version: int, output_dir: Path
    ) -> bool:
        ll_suite_dir = output_dir / self.suite
        ll_suite_dir.mkdir(parents=True, exist_ok=True)
        ll_file = ll_suite_dir / f"{self.job}_{clang_version}.ll"
        try:
            result = subprocess.run(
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
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                self.ll_path[clang_version] = ll_file
                self.compile_status[clang_version] = True
                self.compile_logs[clang_version] = result.stdout + "\n" + result.stderr
                return True
            else:
                self.compile_status[clang_version] = False
                self.compile_logs[clang_version] = result.stdout + "\n" + result.stderr
                return False
        except Exception as e:
            self.compile_status[clang_version] = False
            self.compile_logs[clang_version] = str(e)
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
        Ensures that each function name maps to a single TestJobFunction object across all versions.
        """
        mem_dot_pattern = re.compile(r"^(?P<func>.+)\.mem\.dot$")
        # Use a global function map for this job
        global_functions: Dict[str, TestJobFunction] = {}
        for clang_version, dot_dir in self.dot_dir.items():
            if not dot_dir.exists():
                continue
            for dot_file in dot_dir.glob("*.mem.dot"):
                match = mem_dot_pattern.match(dot_file.name)
                if match:
                    func_name = match.group("func")
                    if func_name not in global_functions:
                        global_functions[func_name] = TestJobFunction(func_name, self)
                    global_functions[func_name].dot_files[clang_version] = dot_file
        # Now, for each version, set the set of functions present in that version
        for clang_version in self.dot_dir:
            funcs_in_version = set()
            for func in global_functions.values():
                if clang_version in func.dot_files:
                    funcs_in_version.add(func)
            self.functions[clang_version] = funcs_in_version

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


class HTMLReportGenerator:
    def __init__(self, output_dir: Path, report_dir_name: str = "__report__"):
        self.output_dir = output_dir
        self.report_dir = output_dir / report_dir_name
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def color_text(self, text, color):
        return f'<span style="color:{color}">{text}</span>'

    def link(self, text, href):
        return f'<a href="{href}">{text}</a>'

    def checkmark(self):
        return '<span style="color:green">&#10003;</span>'

    def cross(self):
        return '<span style="color:red">&#10007;</span>'

    def write_file(self, path: Path, content: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    def generate_index(self, jobs, compile_status, isomorphism_status, fail_logs):
        # jobs: list of TestJob
        # compile_status: dict of (job, version) -> (True/False, fail_log_path or None)
        # isomorphism_status: dict of job -> True/False/None
        # fail_logs: dict of (job, version) -> log text
        v1, v2 = LLVM_VERSION_PAIR
        html_rows = []
        for job in jobs:
            job_name = f"{job.suite}/{job.job}"
            job_dir = f"{job.suite}__{job.job}"
            job_link = self.link(job_name, f"{job_dir}/index.html")
            row = [job_link]
            for version in (v1, v2):
                status, fail_path = compile_status.get((job, version), (False, None))
                if status:
                    cell = self.color_text("Success", "green")
                else:
                    fail_link = self.link(
                        "Fail", f"{job_dir}/compile_fail_{version}.html"
                    )
                    cell = self.color_text(fail_link, "red")
                row.append(cell)
            iso = isomorphism_status.get(job, None)
            if iso is True:
                iso_cell = self.color_text("Yes", "green")
            elif iso is False:
                iso_cell = self.color_text("No", "red")
            else:
                iso_cell = "N/A"
            row.append(iso_cell)
            html_rows.append("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>")
        table = f"""
        <table border=1>
        <tr><th>Job</th><th>Compile {v1}</th><th>Compile {v2}</th><th>Isomorphic ({v1} vs {v2})</th></tr>
        {''.join(html_rows)}
        </table>
        """
        content = f"<html><head><title>SeaDSA Report</title></head><body><h1>SeaDSA Report</h1>{table}</body></html>"
        self.write_file(self.report_dir / "index.html", content)

    def generate_job_page(
        self, job, v1, v2, fail_logs, function_iso, dot_exists, svg_paths
    ):
        # job: TestJob
        # fail_logs: dict of version -> log text (if any)
        # function_iso: dict of func_name -> True/False/None
        # dot_exists: dict of (func_name, version) -> bool
        # svg_paths: dict of (func_name, version) -> svg path (relative)
        job_dir = self.report_dir / f"{job.suite}__{job.job}"
        job_dir.mkdir(parents=True, exist_ok=True)
        rows = []
        all_func_names = set()
        for funcs in job.functions.values():
            all_func_names.update(f.name for f in funcs)
        for func_name in sorted(all_func_names):
            row = [html.escape(func_name)]
            for version in (v1, v2):
                if dot_exists.get((func_name, version), False):
                    row.append(self.checkmark())
                else:
                    row.append("")
            iso = function_iso.get(func_name, None)
            if iso is True:
                cell = self.color_text("Yes", "green")
            elif iso is False:
                diff_link = self.link("No", f"{func_name}/diff.html")
                cell = self.color_text(diff_link, "red")
            else:
                cell = "N/A"
            row.append(cell)
            rows.append("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>")
        table = f"""
        <table border=1>
        <tr><th>Function</th><th>Dot {v1}</th><th>Dot {v2}</th><th>Isomorphic ({v1} vs {v2})</th></tr>
        {''.join(rows)}
        </table>
        """
        content = f"<html><head><title>{job.suite}/{job.job}</title></head><body><h1>{job.suite}/{job.job}</h1>{table}</body></html>"
        self.write_file(job_dir / "index.html", content)

    def generate_compile_fail_page(self, job, version, log):
        job_dir = self.report_dir / f"{job.suite}__{job.job}"
        content = f"<html><head><title>Compile Fail</title></head><body><h1>Compile Failure: {job.suite}/{job.job} (clang-{version})</h1><pre>{html.escape(log)}</pre></body></html>"
        self.write_file(job_dir / f"compile_fail_{version}.html", content)

    def generate_function_diff_page(self, job, func_name, svg1_rel, svg2_rel, v1, v2):
        func_dir = self.report_dir / f"{job.suite}__{job.job}" / func_name
        func_dir.mkdir(parents=True, exist_ok=True)
        content = f"<html><head><title>Diff {func_name}</title></head><body><h1>Function: {func_name}</h1><table><tr><th>{v1}</th><th>{v2}</th></tr><tr><td><img src='../../../{svg1_rel}'></td><td><img src='../../../{svg2_rel}'></td></tr></table></body></html>"
        self.write_file(func_dir / "diff.html", content)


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
    compile_logs = {}  # (job, version) -> log text
    compile_status = {}  # (job, version) -> (True/False, fail_path or None)
    for job in jobs:
        for clang_version, clang_path in CLANG_PATHS.items():
            success = job.compile_to_ll(clang_path, clang_version, OUTPUT_DIR)
            compile_status[(job, clang_version)] = (success, None)
            compile_logs[(job, clang_version)] = job.compile_logs.get(clang_version, "")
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
    isomorphism_status = {}
    function_iso_map = {}  # job -> func_name -> iso
    dot_exists_map = {}  # job -> (func_name, version) -> bool
    svg_paths_map = {}  # job -> (func_name, version) -> svg rel path
    for job in jobs:
        iso = job.are_functions_isomorphic(v1, v2, checker)
        isomorphism_status[job] = iso
        function_iso = {}
        dot_exists = {}
        svg_paths = {}
        all_func_names = set()
        for funcs in job.functions.values():
            all_func_names.update(f.name for f in funcs)
        for func_name in all_func_names:
            f1 = next(
                (f for f in job.functions.get(v1, set()) if f.name == func_name), None
            )
            f2 = next(
                (f for f in job.functions.get(v2, set()) if f.name == func_name), None
            )
            dot1 = f1.get_dot_file(v1) if f1 else None
            dot2 = f2.get_dot_file(v2) if f2 else None
            dot_exists[(func_name, v1)] = dot1 is not None and dot1.exists()
            dot_exists[(func_name, v2)] = dot2 is not None and dot2.exists()
            if dot_exists[(func_name, v1)] and dot_exists[(func_name, v2)]:
                iso_val = f1.is_isomorphic(v1, v2, checker) if f1 else None
            else:
                iso_val = None
            function_iso[func_name] = iso_val
            if f1 and f1.svg_files.get(v1):
                svg_paths[(func_name, v1)] = os.path.relpath(
                    f1.svg_files[v1], OUTPUT_DIR
                )
            if f2 and f2.svg_files.get(v2):
                svg_paths[(func_name, v2)] = os.path.relpath(
                    f2.svg_files[v2], OUTPUT_DIR
                )
        function_iso_map[job] = function_iso
        dot_exists_map[job] = dot_exists
        svg_paths_map[job] = svg_paths
    report = HTMLReportGenerator(OUTPUT_DIR)
    report.generate_index(jobs, compile_status, isomorphism_status, compile_logs)
    for job in jobs:
        report.generate_job_page(
            job,
            v1,
            v2,
            {k[1]: v for k, v in compile_logs.items() if k[0] == job},
            function_iso_map[job],
            dot_exists_map[job],
            svg_paths_map[job],
        )
        for func_name, iso in function_iso_map[job].items():
            if iso is False:
                svg1_rel = svg_paths_map[job].get((func_name, v1), "")
                svg2_rel = svg_paths_map[job].get((func_name, v2), "")
                report.generate_function_diff_page(
                    job, func_name, svg1_rel, svg2_rel, v1, v2
                )
        for version in (v1, v2):
            if not compile_status.get((job, version), (True,))[0]:
                log = compile_logs.get((job, version), "")
                report.generate_compile_fail_page(job, version, log)
