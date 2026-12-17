"""Run with Python, miniwdl, Jinja2 and bash. No sequencing data required."""
import json
import subprocess
import tempfile
from itertools import product
from pathlib import Path

import WDL
from jinja2 import Template, StrictUndefined

root = Path(__file__).resolve().parents[1]
lib = WDL.StdLib.Base("draft-2")


def render(name, **values):
    return Template((root / name).read_text(), undefined=StrictUndefined).render(**values)


def check_inputs(workflow, normal, expected):
    values = json.loads((root / "defaults").read_text())
    values.update(project_name="test", tumor_sample_id="T", tumor_fastq1="t1", tumor_fastq2="t2")
    values.update(zip(("normal_fastq1", "normal_fastq2", "normal_sample_id"), normal))
    inputs = json.loads(render("inputs", **values))
    inputs = {k: v for k, v in inputs.items() if v is not None and v != "None"}
    # miniwdl does not accept the cloud backend directory mounts as File values.
    inputs = {k: v.rstrip("/") if isinstance(v, str) else v for k, v in inputs.items() if v != "" or ".normal_" in k}
    env = WDL.values_from_json(inputs, workflow.available_inputs, namespace="test")
    for decl in workflow.body:
        if isinstance(decl, WDL.Decl):
            if decl.expr:
                env = env.bind(decl.name, decl.expr.eval(env, lib))
            elif decl.name not in env:
                env = env.bind(decl.name, WDL.Value.Null())
        elif isinstance(decl, WDL.Conditional):
            assert decl.expr.eval(env, lib).value == (expected == "pair")
            assert len(decl.body) == 8
        elif decl.name == "fastp_tumor":
            assert decl.inputs["normal_inputs_valid"].eval(env, lib).value == (expected != "invalid")


def check_command(task, paired, work):
    # Execute the rendered shell up to the first GATK invocation with a recording stub.
    env = WDL.Env.Bindings()
    for decl in task.postinputs:
        if decl.name in ("raw_disk_gb", "disk_gb"):
            continue
        if decl.name.startswith("normal_") and not paired:
            val = WDL.Value.String("") if decl.name == "normal_sample_name" else WDL.Value.Null()
        elif isinstance(decl.type, WDL.Type.File):
            val = WDL.Value.Null() if decl.name == "intervals_bed" else WDL.Value.File(str(work / "stub"))
        elif isinstance(decl.type, WDL.Type.Int):
            val = WDL.Value.Int(1)
        elif decl.expr and decl.name != "normal_sample_name":
            val = decl.expr.eval(env, lib)
        else:
            val = WDL.Value.String(decl.name)
        env = env.bind(decl.name, val)
    cmd = task.command.eval(env, lib).value.replace("/tmp/", str(work) + "/")
    subprocess.run(["bash", "-n"], input=cmd, text=True, check=True)
    if task.name == "somatic_mutect2":
        cmd = cmd.split("idx=0")[0] + "\nrun_one_interval 1 test.interval_list\n"
        expected = "-I normal.bam -normal normal_sample_name"
    else:
        cmd = cmd.rsplit("cp -f", 1)[0]
        expected = "-matched normal.pileups.table"
    stub = 'cp() { :; }\nawk() { echo 8000000; }\ngatk() { echo "$*" > "$call_dir/args"; }\n'
    subprocess.run(["bash"], cwd=work, input=stub + cmd, text=True, check=True)
    args = (work / "args").read_text()
    assert "-I tumor." in args
    assert (expected in args) if paired else ("normal" not in args and "-matched" not in args)


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "workflow.wdl"
    path.write_text(render("workflow.wdl", project_name="test"))
    doc = WDL.load(str(path), path=[str(root)])
    for normal in product(["", "r1"], ["", "r2"], ["", "N"]):
        check_inputs(doc.workflow, normal, "pair" if all(normal) else "invalid" if any(normal) else "single")
    check_inputs(doc.workflow, (None, None, None), "single")
    check_inputs(doc.workflow, ("r1", "r2", "T"), "invalid")
    for name in ("somatic_mutect2", "calculate_contamination"):
        task = WDL.load(str(root / "tasks" / (name + ".wdl"))).tasks[0]
        for paired in (True, False):
            check_command(task, paired, Path(tmp))
print("Input modes and GATK arguments passed.")
