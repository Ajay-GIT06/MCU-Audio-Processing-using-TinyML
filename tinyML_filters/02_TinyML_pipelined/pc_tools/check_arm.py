"""Check compilation and linking in a temporary folder with Arm GNU 13.2.Rel1."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CPU = "-mcpu=cortex-m33 -mthumb -mfloat-abi=hard -mfpu=fpv5-sp-d16".split()
INCLUDES = (". ra_cfg/fsp_cfg/bsp src/02_firmware_core ra_gen ra_cfg/fsp_cfg src "
            "ra/fsp/inc ra/fsp/inc/api ra/fsp/inc/instances ra/arm/CMSIS_6/CMSIS/Core/Include").split()


def cross_build(project, compiler, work, env, image):
    sources = sorted(p.relative_to(project) for folder in ("src", "ra", "ra_gen")
                     for p in (project / folder).rglob("*.c"))
    flags = ("-O2 -fsigned-char -fno-strict-aliasing -ffunction-sections -fdata-sections "
             "-D_RENESAS_RA_ -D_RA_CORE=CM33 -D_RA_ORDINAL=1 -std=c99 --param=min-pagesize=0").split()

    def compile_source(item):
        idx, source = item
        obj = work / f"{idx}.o"
        subprocess.run([compiler, *CPU, *flags, "-I", ROOT / "verification/linker", *["-I" + path for path in INCLUDES],
                        "-c", source, "-o", obj], check=True, cwd=project, env=env)
        return obj

    with ThreadPoolExecutor(max_workers=4) as pool:
        objects = list(pool.map(compile_source, enumerate(sources)))
    subprocess.run([compiler, *CPU, "-L", ROOT / "verification/linker", "-T", "script/fsp.ld",
                    "-Wl,--gc-sections", "--specs=nano.specs", *objects, "-lm", "-o", image],
                   cwd=project, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm-gcc", default="arm-none-eabi-gcc")
    compiler = parser.parse_args().arm_gcc
    with tempfile.TemporaryDirectory(dir=ROOT) as directory:
        work = Path(directory)
        env = dict(os.environ, TMP=directory, TEMP=directory, TMPDIR=directory)
        cross_build(ROOT / "firmware", compiler, work, env, work / "check.elf")
    print("ARM sources linked successfully.")
