"""在同一个调试进程中执行单文件转换和版本校验。"""

import argparse
from contextlib import redirect_stdout
from io import StringIO

from eco_agri.cli import main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="原件目录中的文件名")
    args = parser.parse_args()

    # prepare 的 stdout 为版本 UUID，失败诊断仍直接写到终端。
    with redirect_stdout(StringIO()) as output:
        main(["prepare", "--", args.name])
    revision = output.getvalue().strip()
    print(revision, flush=True)
    main(["verify", revision])
