import os
import subprocess
import sys
from uuid import uuid4


def main() -> None:
    identifier = uuid4().hex
    name = f"strawcas-test-{identifier}"
    database = f"pilot_{identifier}"
    password = uuid4().hex
    subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], check=True)
    launched = False
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "--detach",
                "--rm",
                "--name",
                name,
                "--publish",
                "127.0.0.1::5432",
                "-e",
                f"POSTGRES_PASSWORD={password}",
                "-e",
                f"POSTGRES_DB={database}",
                "--health-cmd",
                "pg_isready -U postgres",
                "--health-interval",
                "1s",
                "--health-retries",
                "45",
                "postgres:17",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        launched = True
        endpoint = subprocess.check_output(["docker", "port", name, "5432/tcp"], text=True).strip()
        env = {
            **os.environ,
            "PILOT_TEST_POSTGRES": f"postgresql+psycopg://postgres:{password}@{endpoint}/{database}",
        }
        subprocess.run([sys.executable, "-m", "pytest", "-m", "postgres"], check=True, env=env)
    finally:
        if launched:
            subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
