import subprocess
import time

PYTHON = "/opt/venvs/appenv/bin/python"
SRC_ROOT = "/opt/airflow/src"


def task_runner(
    module_path: str,
    timeout: int = 60,
    **context
) -> None:
    ti = context["ti"]

    cmd = [PYTHON, "-m", module_path]

    ti.log.info("=== Subprocess Start ===")
    ti.log.info("Command: %s", " ".join(cmd))

    try:
        with subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=SRC_ROOT,
            bufsize=1,  # 行バッファ（重要）/　ログを1行単位でリアルタイムに出力するために設定
        ) as proc:

            start_time = time.time()

            # stdout / stderr を同時に読む
            while True:
                # stdout
                if proc.stdout:
                    line = proc.stdout.readline()
                    if line:
                        ti.log.info(line.rstrip())

                # stderr
                if proc.stderr:
                    line = proc.stderr.readline()
                    if line:
                        ti.log.warning(line.rstrip())

                # プロセス終了チェック
                if proc.poll() is not None:
                    break

                # timeoutチェック
                if timeout and (time.time() - start_time > timeout):
                    proc.kill()
                    raise subprocess.TimeoutExpired(cmd, timeout)

            # 残りのバッファを全部吐く
            if proc.stdout:
                for line in proc.stdout.readlines():
                    ti.log.info(line.rstrip())

            if proc.stderr:
                for line in proc.stderr.readlines():
                    ti.log.warning(line.rstrip())

            return_code = proc.returncode

            if return_code != 0:
                raise subprocess.CalledProcessError(
                    return_code,
                    cmd
                )

            ti.log.info("=== Subprocess Complete ===")

    except subprocess.TimeoutExpired as e:
        ti.log.error("=== Subprocess Timeout ===")
        ti.log.error("Command: %s", e.cmd)
        ti.log.error("Timeout: %s seconds", e.timeout)
        raise

    except subprocess.CalledProcessError as e:
        ti.log.error("=== Subprocess Failed ===")
        ti.log.error("Command: %s", e.cmd)
        ti.log.error("Return code: %s", e.returncode)
        raise